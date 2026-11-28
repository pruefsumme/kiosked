/*
 * kiosked fb clock - draws the flip-clock kiosk UI straight to /dev/graphics/fb0.
 *
 * No Qt, no X, no SurfaceFlinger. Static ARMv7 musl build:
 *   zig cc -target arm-linux-musleabihf -static -Os -o fbclock fbclock.c
 *
 * Layout targets a 1024x600 logical canvas; FB_ROTATE (90 on the Pixi 7)
 * maps that onto the panel's native geometry.
 */

#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/klog.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>

#define BOOT_SCREEN_SECONDS 8
#define KMSG_ROWS 22
#define KMSG_COLS 78

/* ------------------------------------------------------------------ fb ABI */
struct fb_bitfield {
    unsigned int offset;
    unsigned int length;
    unsigned int msb_right;
};

struct fb_var_screeninfo {
    unsigned int xres, yres, xres_virtual, yres_virtual;
    unsigned int xoffset, yoffset;
    unsigned int bits_per_pixel, grayscale;
    struct fb_bitfield red, green, blue, transp;
    unsigned int nonstd, activate;
    unsigned int height, width;
    unsigned int accel_flags;
    unsigned int pixclock, left_margin, right_margin;
    unsigned int upper_margin, lower_margin;
    unsigned int hsync_len, vsync_len, sync, vmode;
    unsigned int rotate, colorspace;
    unsigned int reserved[4];
};

struct fb_fix_screeninfo {
    char id[16];
    unsigned long smem_start;
    unsigned int smem_len;
    unsigned int type, type_aux, visual;
    unsigned short xpanstep, ypanstep, ywrapstep;
    unsigned int line_length;
    unsigned long mmio_start;
    unsigned int mmio_len, accel;
    unsigned short capabilities;
    unsigned short reserved[2];
};

#define FBIOGET_VSCREENINFO 0x4600
#define FBIOPUT_VSCREENINFO 0x4601
#define FBIOGET_FSCREENINFO 0x4602
#define FBIOPAN_DISPLAY     0x4606 /* NOT 0x4605 - that's FBIOPUTCMAP */
#define FBIOBLANK           0x4611
#define FB_BLANK_UNBLANK    0
#define FB_ACTIVATE_NOW     0
#define FB_ACTIVATE_FORCE   0x4

/* ------------------------------------------------------------- geometry */
#define LOGW 960 /* landscape canvas: panel is 540x960, rotated by 90 */
#define LOGH 540
static int g_rot = 90; /* FB_ROTATE from devices/alcatel-i213/device.conf */

static int fb_w, fb_h, fb_bpp, fb_stride;
static int fb_nbuf = 1;
static int fb_fd = -1;
static unsigned char *fb_map;
static size_t fb_len;
static struct fb_var_screeninfo vi;

/* Logical canvas in 0x00RRGGBB. */
static unsigned int bg[LOGW * LOGH];
static unsigned int cv[LOGW * LOGH];

/* --------------------------------------------------------------- colors */
#define RGB(r, g, b) (((r) << 16) | ((g) << 8) | (b))

static unsigned int mix(unsigned int a, unsigned int b, int t, int n) {
    int ar = (a >> 16) & 255, ag = (a >> 8) & 255, ab = a & 255;
    int br = (b >> 16) & 255, bgc = (b >> 8) & 255, bb = b & 255;
    int r = ar + (br - ar) * t / n;
    int g = ag + (bgc - ag) * t / n;
    int bl = ab + (bb - ab) * t / n;
    return RGB(r, g, bl);
}

/* ---------------------------------------------------------------- font */
typedef struct {
    char c;
    unsigned char col[5];
} Glyph;

static const Glyph FONT[] = {
    {' ', {0x00, 0x00, 0x00, 0x00, 0x00}},
    {'0', {0x3E, 0x51, 0x49, 0x45, 0x3E}},
    {'1', {0x00, 0x42, 0x7F, 0x40, 0x00}},
    {'2', {0x42, 0x61, 0x51, 0x49, 0x46}},
    {'3', {0x21, 0x41, 0x45, 0x4B, 0x31}},
    {'4', {0x18, 0x14, 0x12, 0x7F, 0x10}},
    {'5', {0x27, 0x45, 0x45, 0x45, 0x39}},
    {'6', {0x3C, 0x4A, 0x49, 0x49, 0x30}},
    {'7', {0x01, 0x71, 0x09, 0x05, 0x03}},
    {'8', {0x36, 0x49, 0x49, 0x49, 0x36}},
    {'9', {0x06, 0x49, 0x49, 0x29, 0x1E}},
    {'A', {0x7E, 0x11, 0x11, 0x11, 0x7E}},
    {'B', {0x7F, 0x49, 0x49, 0x49, 0x36}},
    {'C', {0x3E, 0x41, 0x41, 0x41, 0x22}},
    {'D', {0x7F, 0x41, 0x41, 0x22, 0x1C}},
    {'E', {0x7F, 0x49, 0x49, 0x49, 0x41}},
    {'F', {0x7F, 0x09, 0x09, 0x09, 0x01}},
    {'G', {0x3E, 0x41, 0x49, 0x49, 0x7A}},
    {'H', {0x7F, 0x08, 0x08, 0x08, 0x7F}},
    {'I', {0x00, 0x41, 0x7F, 0x41, 0x00}},
    {'J', {0x20, 0x40, 0x41, 0x3F, 0x01}},
    {'K', {0x7F, 0x08, 0x14, 0x22, 0x41}},
    {'L', {0x7F, 0x40, 0x40, 0x40, 0x40}},
    {'M', {0x7F, 0x02, 0x0C, 0x02, 0x7F}},
    {'N', {0x7F, 0x04, 0x08, 0x10, 0x7F}},
    {'O', {0x3E, 0x41, 0x41, 0x41, 0x3E}},
    {'P', {0x7F, 0x09, 0x09, 0x09, 0x06}},
    {'Q', {0x3E, 0x41, 0x51, 0x21, 0x5E}},
    {'R', {0x7F, 0x09, 0x19, 0x29, 0x46}},
    {'S', {0x46, 0x49, 0x49, 0x49, 0x31}},
    {'T', {0x01, 0x01, 0x7F, 0x01, 0x01}},
    {'U', {0x3F, 0x40, 0x40, 0x40, 0x3F}},
    {'V', {0x1F, 0x20, 0x40, 0x20, 0x1F}},
    {'W', {0x3F, 0x40, 0x38, 0x40, 0x3F}},
    {'X', {0x63, 0x14, 0x08, 0x14, 0x63}},
    {'Y', {0x07, 0x08, 0x70, 0x08, 0x07}},
    {'Z', {0x61, 0x51, 0x49, 0x45, 0x43}},
    {':', {0x00, 0x36, 0x36, 0x00, 0x00}},
    {'.', {0x00, 0x60, 0x60, 0x00, 0x00}},
    {',', {0x00, 0x50, 0x30, 0x00, 0x00}},
    {'-', {0x08, 0x08, 0x08, 0x08, 0x08}},
    {'/', {0x20, 0x10, 0x08, 0x04, 0x02}},
    {'%', {0x23, 0x13, 0x08, 0x64, 0x62}},
    {'+', {0x08, 0x08, 0x3E, 0x08, 0x08}},
};

static const unsigned char BLANK[5] = {0, 0, 0, 0, 0};

static const unsigned char *glyph(char c) {
    if (c >= 'a' && c <= 'z')
        c = (char)(c - 32);
    for (unsigned i = 0; i < sizeof(FONT) / sizeof(FONT[0]); i++)
        if (FONT[i].c == c)
            return FONT[i].col;
    return BLANK;
}

/* ------------------------------------------------------------ primitives */
static void put(int x, int y, unsigned int color) {
    if (x < 0 || y < 0 || x >= LOGW || y >= LOGH)
        return;
    cv[y * LOGW + x] = color;
}

static void rect(int x, int y, int w, int h, unsigned int color) {
    for (int j = y; j < y + h; j++)
        for (int i = x; i < x + w; i++)
            put(i, j, color);
}

static void text(int x, int y, const char *s, int scale, unsigned int color) {
    int cx = x;
    for (; *s; s++) {
        const unsigned char *g = glyph(*s);
        for (int col = 0; col < 5; col++)
            for (int row = 0; row < 7; row++)
                if (g[col] & (1u << row))
                    rect(cx + col * scale, y + row * scale, scale, scale, color);
        cx += 6 * scale;
    }
}

static int text_width(const char *s, int scale) {
    int n = 0;
    for (; *s; s++)
        n++;
    return n > 0 ? (n * 6 - 1) * scale : 0;
}

/* ---------------------------------------------------------- boot screen */
static void blit(void);
static void pan(int buf);

static char kmsg_lines[KMSG_ROWS][KMSG_COLS + 1];
static int kmsg_count;
static int log_unavailable;

#define LOGBUF_SIZE (160 * 1024)
static char logbuf[LOGBUF_SIZE];

/* strip a printk line down to what our glyphs can render */
static void sanitize_line(char *dst, const char *src, int cap) {
    int o = 0;
    for (; *src && o < cap; src++) {
        char c = *src;
        if (c == '\n' || c == '\r')
            break;
        if (c >= 'a' && c <= 'z')
            c = (char)(c - 32);
        int ok = (c >= '0' && c <= '9') || (c >= 'A' && c <= 'Z') ||
                 c == ' ' || c == '.' || c == ',' || c == '-' || c == '/' ||
                 c == '%' || c == '+' || c == ':' || c == '(' || c == ')';
        dst[o++] = ok ? c : ' ';
    }
    while (o > 0 && dst[o - 1] == ' ')
        o--;
    dst[o] = 0;
}

/* skip the "<7>" priority prefix of a syslog record */
static const char *strip_pri(const char *s) {
    if (*s == 1) /* SOH */
        s++;
    if (*s == '<') {
        const char *e = strchr(s, '>');
        if (e && e - s < 5)
            s = e + 1;
    }
    return s;
}

static void kmsg_push_range(const char *from, const char *to) {
    char tmp[KMSG_COLS + 1];
    size_t len = (size_t)(to - from);
    if (len >= sizeof tmp)
        len = sizeof tmp - 1;
    memcpy(tmp, from, len);
    tmp[len] = 0;
    sanitize_line(tmp, tmp, KMSG_COLS);
    if (!tmp[0])
        return;
    if (kmsg_count < KMSG_ROWS) {
        strncpy(kmsg_lines[kmsg_count++], tmp, KMSG_COLS + 1);
    } else {
        memmove(kmsg_lines, kmsg_lines + 1,
                (KMSG_ROWS - 1) * sizeof(kmsg_lines[0]));
        strncpy(kmsg_lines[KMSG_ROWS - 1], tmp, KMSG_COLS + 1);
    }
}

/* Read the kernel ring with SYSLOG_ACTION_READ_ALL (needs root on 3.4). */
static void kmsg_refresh(void) {
    long n = klogctl(3, logbuf, LOGBUF_SIZE - 1); /* non-destructive read-all */
    if (n <= 0) {
        log_unavailable = 1;
        return;
    }
    log_unavailable = 0;
    logbuf[n] = 0;

    /* count lines, then parse only the newest KMSG_ROWS ones */
    int total = 0;
    for (const char *p = logbuf; *p; p++)
        if (*p == '\n')
            total++;
    int skip = total > KMSG_ROWS ? total - KMSG_ROWS : 0;

    kmsg_count = 0;
    const char *start = logbuf;
    int idx = 0;
    for (char *p = logbuf;; p++) {
        if (*p == '\n' || !*p) {
            int done = (*p == 0);
            *p = 0;
            if (idx >= skip && start < p)
                kmsg_push_range(strip_pri(start), p);
            idx++;
            if (done)
                break;
            start = p + 1;
        }
    }
}

static double uptime_seconds(void) {
    FILE *f = fopen("/proc/uptime", "r");
    double up = 0.0;
    if (f) {
        (void)!fscanf(f, "%lf", &up);
        fclose(f);
    }
    return up;
}

static void draw_boot_screen(double t0, double end_uptime) {
    /* clean gradient, no clock cards */
    {
        unsigned int top = RGB(0x19, 0x1C, 0x22);
        unsigned int bot = RGB(0x0B, 0x0D, 0x10);
        for (int y = 0; y < LOGH; y++) {
            unsigned int c = mix(top, bot, y, LOGH);
            for (int x = 0; x < LOGW; x++)
                cv[y * LOGW + x] = c;
        }
    }

    /* header */
    text(16, 10, "KIOSKED", 5, RGB(0xE6, 0xED, 0xF3));
    char ub[24];
    snprintf(ub, sizeof ub, "BOOT %dS", (int)(end_uptime - t0));
    text(LOGW - 16 - text_width(ub, 2), 22, ub, 2, RGB(0x8B, 0x94, 0x9E));
    for (int x = 16; x < LOGW - 16; x++)
        put(x, 66, RGB(0x30, 0x36, 0x40));

    /* kernel log tail */
    if (log_unavailable && kmsg_count == 0) {
        text(16, 84, "KERNEL LOG UNAVAILABLE IN PREVIEW -", 2,
             RGB(0x8B, 0x94, 0x9E));
        text(16, 100, "RUNS AS ROOT ON REAL BOOT", 2, RGB(0x8B, 0x94, 0x9E));
    } else {
        int y = 84;
        for (int i = 0; i < kmsg_count; i++, y += 16)
            text(16, y, kmsg_lines[i], 2, RGB(0x9A, 0xA6, 0xB2));
    }

    /* progress bar */
    double up = uptime_seconds();
    double frac = (up - t0) / (end_uptime - t0);
    if (frac < 0)
        frac = 0;
    if (frac > 1)
        frac = 1;
    int bw = LOGW - 32;
    for (int x = 16; x < LOGW - 16; x++)
        for (int j = 0; j < 8; j++)
            put(x, LOGH - 28 + j, RGB(0x24, 0x2A, 0x33));
    for (int x = 16; x < 16 + (int)(bw * frac); x++)
        for (int j = 0; j < 8; j++)
            put(x, LOGH - 28 + j, RGB(0x3F, 0x7E, 0xC1));
}

static void run_boot_screen(double end_uptime) {
    double t0 = uptime_seconds();
    kmsg_refresh();
    for (;;) {
        double now = uptime_seconds();
        if (now >= end_uptime)
            break;
        kmsg_refresh();
        draw_boot_screen(t0, end_uptime);
        blit();
        pan(0);
        pan(1);
        struct timespec ts = {0, 120 * 1000 * 1000};
        nanosleep(&ts, NULL);
    }
}

/* Card with vertical gradient, rounded corners, hairline border and hinge. */
static void card(int x0, int y0, int w, int h, int r) {
    unsigned int top = RGB(0xF6, 0xF7, 0xF9);
    unsigned int up = RGB(0xDC, 0xDF, 0xE4);
    unsigned int lo = RGB(0xC8, 0xCC, 0xD2);
    unsigned int bot = RGB(0xEF, 0xF1, 0xF4);

    for (int j = 0; j < h; j++) {
        unsigned int c;
        if (j < h / 2)
            c = mix(top, up, j, h / 2);
        else
            c = mix(lo, bot, j - h / 2, h - h / 2);
        for (int i = 0; i < w; i++) {
            /* rounded corner test */
            int dx = 0, dy = 0, inside = 1;
            if (i < r && j < r) {
                dx = r - i;
                dy = r - j;
            } else if (i >= w - r && j < r) {
                dx = i - (w - r - 1);
                dy = r - j;
            } else if (i < r && j >= h - r) {
                dx = r - i;
                dy = j - (h - r - 1);
            } else if (i >= w - r && j >= h - r) {
                dx = i - (w - r - 1);
                dy = j - (h - r - 1);
            }
            if (dx || dy) {
                int rr = r * r;
                if (dx * dx + dy * dy > rr)
                    inside = 0;
            }
            if (inside)
                bg[(y0 + j) * LOGW + x0 + i] = c;
        }
    }

    /* hairline border */
    for (int i = 0; i < w; i++) {
        bg[y0 * LOGW + x0 + i] = RGB(0xFF, 0xFF, 0xFF);
        bg[(y0 + h - 1) * LOGW + x0 + i] = RGB(0xFF, 0xFF, 0xFF);
    }
    for (int j = 0; j < h; j++) {
        bg[(y0 + j) * LOGW + x0] = RGB(0xFF, 0xFF, 0xFF);
        bg[(y0 + j) * LOGW + x0 + w - 1] = RGB(0xFF, 0xFF, 0xFF);
    }

    /* split-flap hinge seam */
    for (int i = 2; i < w - 2; i++) {
        bg[(y0 + h / 2) * LOGW + x0 + i] = RGB(0x9E, 0xA3, 0xAA);
        bg[(y0 + h / 2 + 1) * LOGW + x0 + i] = RGB(0xD8, 0xDC, 0xE1);
    }
}

/* ------------------------------------------------------------ fb plumbing */
static int fb_open(void) {
    const char *paths[] = {"/dev/graphics/fb0", "/dev/fb0", "/dev/fb/0"};
    int fd = -1;
    for (unsigned i = 0; i < sizeof(paths) / sizeof(paths[0]); i++) {
        fd = open(paths[i], O_RDWR);
        if (fd >= 0)
            break;
    }
    if (fd < 0)
        return -1;

    struct fb_fix_screeninfo fi;
    if (ioctl(fd, FBIOGET_VSCREENINFO, &vi) < 0 ||
        ioctl(fd, FBIOGET_FSCREENINFO, &fi) < 0) {
        close(fd);
        return -1;
    }

    fb_w = (int)vi.xres;
    fb_h = (int)vi.yres;
    fb_bpp = (int)vi.bits_per_pixel;
    fb_stride = (int)fi.line_length;
    /* triple buffering shows up as yres_virtual = n * yres */
    fb_nbuf = fb_h > 0 ? (int)(vi.yres_virtual / vi.yres) : 1;
    if (fb_nbuf < 1)
        fb_nbuf = 1;
    if (fb_nbuf > 3)
        fb_nbuf = 3;

    /* Some MTK fb drivers leave the bitfields zeroed; assume the usual layouts. */
    if (vi.red.length == 0 || vi.green.length == 0 || vi.blue.length == 0) {
        if (fb_bpp == 16) {
            vi.red.offset = 11; vi.red.length = 5;
            vi.green.offset = 5; vi.green.length = 6;
            vi.blue.offset = 0; vi.blue.length = 5;
        } else if (fb_bpp == 32) {
            vi.red.offset = 16; vi.red.length = 8;
            vi.green.offset = 8; vi.green.length = 8;
            vi.blue.offset = 0; vi.blue.length = 8;
        } else if (fb_bpp == 24) {
            vi.red.offset = 16; vi.red.length = 8;
            vi.green.offset = 8; vi.green.length = 8;
            vi.blue.offset = 0; vi.blue.length = 8;
        }
    }
    fb_len = (size_t)fi.line_length * (size_t)vi.yres_virtual;

    fb_map = mmap(NULL, fb_len, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (fb_map == MAP_FAILED) {
        close(fd);
        fb_map = NULL;
        return -1;
    }
    fb_fd = fd;

    /* Never let the panel blank under us. */
    int b = open("/sys/class/graphics/fb0/blank", O_WRONLY);
    if (b >= 0) {
        (void)!write(b, "0", 1);
        close(b);
    }
    return 0;
}

static inline unsigned int pack(unsigned int c) {
    unsigned int r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255;
    unsigned int v = 0;
    v |= ((r >> (8 - vi.red.length)) & ((1u << vi.red.length) - 1)) << vi.red.offset;
    v |= ((g >> (8 - vi.green.length)) & ((1u << vi.green.length) - 1)) << vi.green.offset;
    v |= ((b >> (8 - vi.blue.length)) & ((1u << vi.blue.length) - 1)) << vi.blue.offset;
    return v;
}

static void blit(void) {
    for (int b = 0; b < fb_nbuf; b++) {
        unsigned char *base =
            fb_map + (size_t)b * (size_t)fb_stride * (size_t)fb_h;
        for (int y = 0; y < LOGH; y++) {
            for (int x = 0; x < LOGW; x++) {
                int fx, fy;
                switch (g_rot) {
                case 90:
                    fx = LOGH - 1 - y;
                    fy = x;
                    break;
                case 180:
                    fx = LOGW - 1 - x;
                    fy = LOGH - 1 - y;
                    break;
                case 270:
                    fx = y;
                    fy = LOGW - 1 - x;
                    break;
                default:
                    fx = x;
                    fy = y;
                    break;
                }
                if (fx < 0 || fy < 0 || fx >= fb_w || fy >= fb_h)
                    continue;
                unsigned int c = pack(cv[y * LOGW + x]);
                unsigned char *p =
                    base + (size_t)fy * fb_stride + (size_t)fx * (fb_bpp / 8);
                if (fb_bpp == 32) {
                    *(unsigned int *)p = c | 0xFF000000u;
                } else if (fb_bpp == 16) {
                    *(unsigned short *)p = (unsigned short)c;
                } else if (fb_bpp == 24) {
                    p[0] = (unsigned char)(c & 255);
                    p[1] = (unsigned char)((c >> 8) & 255);
                    p[2] = (unsigned char)((c >> 16) & 255);
                }
            }
        }
    }
}

/* Push the fb memory into the display controller. On MTK the panel keeps
 * showing the LK boot-logo buffer until the first pan/composition. A pan to
 * the current offsets may be short-circuited, so alternate between buffers. */
static void pan(int buf) {
    if (fb_fd < 0)
        return;
    vi.xoffset = 0;
    vi.yoffset = (unsigned)(buf * fb_h);
    vi.activate = FB_ACTIVATE_NOW;
    ioctl(fb_fd, FBIOPAN_DISPLAY, &vi);
}

/* Blank/unblank cycles some MTK disp drivers into re-scanning the fb. */
static void kick_blank(void) {
    if (fb_fd < 0)
        return;
    ioctl(fb_fd, FBIOBLANK, 1); /* FB_BLANK_VESA_SUSPEND */
    ioctl(fb_fd, FBIOBLANK, FB_BLANK_UNBLANK);
    pan(0);
}

/* minui-style: re-put var info once so the driver wires up the fb path. */
static void activate_var(void) {
    if (fb_fd < 0)
        return;
    vi.yoffset = 0;
    vi.activate = FB_ACTIVATE_NOW;
    ioctl(fb_fd, FBIOPUT_VSCREENINFO, &vi);
}
#define CARD_W 340
#define CARD_H 280
#define CARD_GAP 28
#define CARD_TOP 132

static void build_bg(void) {
    unsigned int top = RGB(0x19, 0x1C, 0x22);
    unsigned int bot = RGB(0x0B, 0x0D, 0x10);
    for (int y = 0; y < LOGH; y++) {
        unsigned int c = mix(top, bot, y, LOGH);
        for (int x = 0; x < LOGW; x++)
            bg[y * LOGW + x] = c;
    }
    int total = CARD_W * 2 + CARD_GAP;
    int x0 = (LOGW - total) / 2;
    card(x0, CARD_TOP, CARD_W, CARD_H, 22);
    card(x0 + CARD_W + CARD_GAP, CARD_TOP, CARD_W, CARD_H, 22);
}

static void draw_frame(void) {
    memcpy(cv, bg, sizeof(cv));

    time_t t = time(NULL);
    struct tm tm;
    localtime_r(&t, &tm);

    char hh[3], mm[3];
    snprintf(hh, sizeof hh, "%02d", tm.tm_hour);
    snprintf(mm, sizeof mm, "%02d", tm.tm_min);

    const int scale = 28;
    const int gw = 5 * scale;
    const int gh = 7 * scale;
    const unsigned int ink = RGB(0x15, 0x17, 0x1A);

    int total = CARD_W * 2 + CARD_GAP;
    int x0 = (LOGW - total) / 2;

    /* two digits per card, centred */
    const char *parts[2] = {hh, mm};
    for (int c = 0; c < 2; c++) {
        int cardx = x0 + c * (CARD_W + CARD_GAP);
        int tw = 6 * scale * 2 - scale; /* two glyphs + 1 gap */
        int tx = cardx + (CARD_W - tw) / 2;
        int ty = CARD_TOP + (CARD_H - gh) / 2;
        text(tx, ty, parts[c], scale, ink);
    }

    /* date + uptime line */
    static const char *const DOW[] = {"SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"};
    static const char *const MON[] = {"JAN", "FEB", "MAR", "APR", "MAY", "JUN",
                                      "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"};
    char line[64];
    snprintf(line, sizeof line, "%s %d %s %d", DOW[tm.tm_wday % 7], tm.tm_mday,
             MON[tm.tm_mon % 12], tm.tm_year + 1900);

    double up = 0.0;
    FILE *f = fopen("/proc/uptime", "r");
    if (f) {
        (void)!fscanf(f, "%lf", &up);
        fclose(f);
    }
    char upbuf[32];
    snprintf(upbuf, sizeof upbuf, "UP %dM", (int)(up / 60.0));

    int ds = 4;
    int dw = text_width(line, ds);
    int uw = text_width(upbuf, ds);
    int y = CARD_TOP + CARD_H + 28;
    int gap = 60;
    int startx = (LOGW - (dw + gap + uw)) / 2;
    text(startx, y, line, ds, RGB(0xE6, 0xED, 0xF3));
    text(startx + dw + gap, y, upbuf, ds, RGB(0x8B, 0x94, 0x96));
}

/* ------------------------------------------------------------------- main */
int main(int argc, char **argv) {
    signal(SIGPIPE, SIG_IGN);

    /* optional rotation override: fbclock [0|90|180|270] */
    if (argc > 1)
        g_rot = atoi(argv[1]);
    if (g_rot != 0 && g_rot != 90 && g_rot != 180 && g_rot != 270)
        g_rot = 90;

    if (fb_open() < 0) {
        int e = open("/data/kiosked/fbclock.err", O_WRONLY | O_CREAT | O_TRUNC, 0644);
        if (e >= 0) {
            (void)!write(e, "cannot open framebuffer\n", 24);
            close(e);
        }
        return 1;
    }

    build_bg();

    /* Verbose boot phase: show the kernel log tail while the system comes
     * up, then hand over to the clock. */
    {
        int force_boot = (argc > 2 && strcmp(argv[2], "boot") == 0);
        double up = uptime_seconds();
        if (force_boot || up < 30.0) {
            draw_frame(); /* paint something sane in case boot screen skips */
            blit();
            activate_var();
            pan(0);
            kick_blank();
            run_boot_screen(up + BOOT_SCREEN_SECONDS);
        }
    }

    /* First frame + every trick to keep the panel. */
    draw_frame();
    blit();
    activate_var();
    pan(0);
    kick_blank();

    int flip = 0;
    for (;;) {
        time_t t = time(NULL);
        struct tm tm;
        localtime_r(&t, &tm);
        /* redraw every second; alternate pan target so every pan is real */
        draw_frame();
        blit();
        pan(flip);
        flip ^= 1;
        sleep(1);
    }
}
