/* fbprobe - determine which framebuffer ioctls this MTK kernel actually accepts.
 * Build: zig cc -target arm-linux-musleabihf -static -Os -o fbprobe fbprobe.c
 */
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

struct fb_bitfield { unsigned int offset, length, msb_right; };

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
#define FBIOPAN_DISPLAY     0x4606
#define FBIOBLANK           0x4611

static int fd;
static struct fb_var_screeninfo vi;

static void tryio(const char *name, unsigned long cmd, long arg) {
    errno = 0;
    long r = ioctl(fd, cmd, arg);
    printf("%-28s cmd=%#08lx arg=%ld ret=%ld errno=%d (%s)\n",
           name, cmd, arg, r, errno, errno ? strerror(errno) : "ok");
}

int main(void) {
    fd = open("/dev/graphics/fb0", O_RDWR);
    if (fd < 0) { perror("open fb0"); return 1; }

    if (ioctl(fd, FBIOGET_VSCREENINFO, &vi) == 0) {
        printf("vsyncinfo: %ux%u virt %ux%u bpp=%u yoffset=%u activate=%u\n",
               vi.xres, vi.yres, vi.xres_virtual, vi.yres_virtual,
               vi.bits_per_pixel, vi.yoffset, vi.activate);
    } else {
        printf("FBIOGET_VSCREENINFO failed: %s\n", strerror(errno));
    }

    struct fb_fix_screeninfo fi;
    if (ioctl(fd, FBIOGET_FSCREENINFO, &fi) == 0) {
        printf("fsyncinfo: smem_len=%u line_length=%u id=%.16s\n",
               fi.smem_len, fi.line_length, fi.id);
    }

    printf("--- blank sweep ---\n");
    tryio("FBIOBLANK 4 (ON)",     FBIOBLANK, 4);
    tryio("FBIOBLANK 0 (UNBLANK)", FBIOBLANK, 0);

    printf("--- var/pan ---\n");
    vi.activate = 0;   /* FB_ACTIVATE_NOW */
    tryio("FBIOPUT var now", FBIOPUT_VSCREENINFO, (long)&vi);
    vi.activate = 4;   /* FB_ACTIVATE_FORCE */
    tryio("FBIOPUT var force", FBIOPUT_VSCREENINFO, (long)&vi);
    vi.yoffset = 0;
    tryio("FBIOPAN yoffset=0", FBIOPAN_DISPLAY, (long)&vi);
    vi.yoffset = vi.yres;
    tryio("FBIOPAN yoffset=yres", FBIOPAN_DISPLAY, (long)&vi);
    vi.yoffset = 0;

    /* MTK-specific ioctl sweep: find the magic that is known to the driver */
    printf("--- MTK ioctl sweep (known = ret>=0 or EINVAL) ---\n");
    const char magics[] = {'m', 'M', 'd', 'D', 'f', 'F'};
    for (unsigned mi = 0; mi < sizeof(magics); mi++) {
        for (unsigned nr = 0; nr < 24; nr++) {
            unsigned long cmd = _IOWR(magics[mi], nr, unsigned long);
            errno = 0;
            long r = ioctl(fd, cmd, 0);
            /* ENOTTY/EINVAL means "unknown ioctl" on most drivers */
            if (r != -1 || (errno != ENOTTY && errno != EINVAL)) {
                printf("  magic='%c' nr=%2u cmd=%#08lx ret=%ld errno=%d (%s)\n",
                       magics[mi], nr, cmd, r, errno,
                       errno ? strerror(errno) : "ok");
            }
        }
    }

    /* final var info: did anything change? */
    struct fb_var_screeninfo v2;
    if (ioctl(fd, FBIOGET_VSCREENINFO, &v2) == 0)
        printf("after: yoffset=%u activate=%u state-file may show change\n", v2.yoffset, v2.activate);
    return 0;
}
