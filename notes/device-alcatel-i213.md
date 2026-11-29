# Alcatel OneTouch Pixi 7 (I213) — hardware & boot findings

Device: MT8127 (AC8227L), Android 4.4.2, kernel 3.4.67 armv7l, serial L7B6NBMR8SW8GMTC.
adb: `C:\Users\Bastian\Desktop\platform-tools\adb.exe` (not on PATH). `adb root` refuses; shell stays uid 2000.

## Partitions / flashing

- eMMC uses the MTK low-region layout, **no GPT**: `mtkclient w boot` fails with "Couldn't detect partition: boot". Use raw offsets (`printgpt` only shows MBR entries).
- `bootimg` @ `0x1d80000` (16 MiB), `logo` @ `0x04400000` (3 MiB), `data` @ `0x60f80000`. Offsets verified against `/proc/dumchar_info` and raw reads (`ANDROID!` magic at bootimg).
- mtkclient flow: catch device in preloader mode (hold Power ~10 s, release), legacy DA uploads, then `mtk.py multi "wo <off> <len> <file>;ro <off> <len> <readback>;reset"`. Always read back and diff. One session can write AND read.
- After an mtkclient session the device sits in preloader (`VID_0E8D&PID_2000`): it will NOT boot while the cable stays plugged. Unplug → press Power → wait → replug.
- Boot image = ANDROID! header + kernel + ramdisk, both kernel and ramdisk carry a 512-byte MTK mkimage header (`0x58881688`, tag ROOTFS, size BE at offset 4). Repack with `tools/bootimg_tool.py` (recomputes header SHA-1 id); `kiosked/bootimg.py` produces subtly different-but-valid output, prefer the original tool.
- `logo.bin` format: mkimage wrapper (magic `0x58881688`, dsize LE@4, name "LOGO"@8, 0xFF pad to 0x200), then at 0x200: `count`, `total`, `count×offsets` (offsets relative to 0x200 **including** the table; first picture at `8+4*count`). Pictures = raw RGB565 little-endian, zlib-compressed (wbits=15). 40 pictures: pic0 = power-on splash (also duplicated as pic38), rest are battery/charge frames. Replacing pic0 only needs an offset-table rebuild — see `tools/make_logo.py`.

## Boot hang / eternal logo root causes

1. **init.rc service ordering bug (stock!)**: `class_start core|main` sit at ~line 1017, but `servicemanager`, `zygote`, `surfaceflinger`, `bootanim` are defined at 1142+ — init only starts services defined *before* the class_start. Result: the display stack can never start; the panel shows the LK logo forever. This is original, not our fault. Workaround: `ctl.start servicemanager` etc. from root.
2. **mtkfb wakes up frozen**: the display engine keeps scanning out the LK logo buffer. `FBIOPAN_DISPLAY` returns 0 and even records `yoffset` in the kernel, but the scanout never moves. `FBIOBLANK` = EINVAL. No MTKFB_* ioctls on magic m/M/d/D/f/F. **Fix:** `echo resume > /sys/kernel/debug/mtkfb` and `echo lcm:on > /sys/kernel/debug/mtkfb` (debugfs) — this actually reprograms the engine. Both kicks are in `kiosk-fb.sh` on every boot.
3. **Warm reboot (`adb reboot`) hangs**: device reboots, shows logo, USB never enumerates again. Power-cycle is the only reliable reset. Never use `adb reboot` on this device.
4. **Do not patch init.usb.rc**: forcing `sys.usb.config mtp,adb` inside init.usb.rc fired the trigger before the gadget was ready; property triggers never re-fire → USB dead on cold boot. Stock rule + explicit `setprop sys.usb.config mtp,adb` on `on boot` (in init.kiosked.rc) is correct.
5. Earlier crash chain: 0-byte adb pushes → empty busybox → `$BB pidof` fail-open in wifi.sh → WMT reload while 6620_launcher alive → watchdog reset. Deploys must verify each pushed file is non-empty (`kiosked/cli.py` does).

## Display facts

- Panel 540×960 portrait, 32 bpp, stride 2176 = 544 px, `yres_virtual` 2880 = **3 buffers**. Android landscape = 90° rotation; UI draws 960×540 and rotates in software.
- Write **all** buffers every frame, then alternate `FBIOPAN_DISPLAY` yoffset 0↔960 — a pan to the current offset is short-circuited. Backlight: `/sys/class/leds/lcd-backlight/brightness`.
- adb shell is uid 2000 but **in group graphics** → can open/write `/dev/graphics/fb0` without root (handy for previews).
- `/dev/kmsg` does not exist on 3.4 — read the ring with `klogctl(3)` (SYSLOG_ACTION_READ_ALL), root only.
- `/proc/kallsyms`, dmesg readable as root via chroot.

## Root paths on this device

- Root exec = init services. **class core demonstrably starts; class late_start may never fire** (no framework → no `trigger_restart_framework`). Auto-start services must be `class core`.
- Services without `oneshot` are auto-restarted by init when killed (good for the renderer; also means killing one needs `ctl.stop` from root, not a kill).
- chroot root shell: `setprop debug.kiosked.start 1` → boot.sh → Alpine chroot → `nc -lk -p 2323 -e /bin/sh` → `adb forward tcp:2323 tcp:2323` + `Temp\opencode\kiosk-shell.py`.
- The chroot does not mount /data; to reach Android files from the root shell: `mount -t ext4 /dev/block/mmcblk0p9 /data` (usrdata).
- Stale uid-2000 processes (e.g. shell-run preview instances) can only be killed by root — or a power cycle.

## Final boot architecture (flashed 2026-11-29)

- boot image: stock kernel + ramdisk with replaced `init.kiosked.rc` (kiosk_fb class core, auto-start disarmed, usb props forced on boot) + `/sbin/fbclock` + `/sbin/kiosk-fb.sh` (debugfs kicks, backlight, `exec /sbin/fbclock 90` with `/data/local/tmp/fbclock` override → renderer iteration is adb-push only).
- logo partition: kiosked splash (dark gradient, flip-card motif, KIOSKED) as pic0.
- renderer: `runtime/fbui/fbclock.c`, static ARMv7 musl via `zig cc -target arm-linux-musleabihf -static`. Boot phase (uptime<30s or `argv[2]=boot`): 8 s kernel-log tail + progress bar, then flip-clock.
- Toolchain: zig 0.17.1 windows x86_64 works fine as a cross-compiler for this.
- fbclock instances started from adb shell die with the session; only init services survive.
- Render pipeline costs: full 960×540 rotate+pack blit every second is fine on the 1 GHz A7.

## PocketJS + Touch + Wi-Fi validation (2026-11-29)

- **Touchscreen:** `/dev/input/event4` (`mtk-tpd`, `INPUT_PROP_DIRECT`, native 540×960). Uses **Linux 3.4 Type-A multitouch** (`BTN_TOUCH` 0x14a + `ABS_MT_POSITION_X`/`Y` 0x35/0x36 without `ABS_MT_SLOT`). Patched `pocket-linux-evdev` to map Type-A `ABS_MT_POSITION_X`/`Y` when `ABS_MT_SLOT` is absent — touch taps work cleanly.
- **Wi-Fi:** `6620_launcher` runs on boot; `boot.sh` / `wifi.sh` brings `wlan0` (`74:5c:9f:d7:51:6e`) up cleanly inside Alpine 3.21.3 without tripping the WMT watchdog. Needs `/etc/wpa_supplicant/wpa_supplicant.conf` for LAN DHCP + `apk add openssh`.
- **PocketJS runtime (`pocket-linux-kms`):** Cross-compiled as a **2.1 MB** static `armv7-unknown-linux-musleabihf` binary via Docker (`messense/cargo-zigbuild`) with `rquickjs` `bindgen`, `mtkfb` double-buffer `FBIOPAN_DISPLAY`, and partial dirty-rect refresh. Verified live on `/dev/graphics/fb0` + `/dev/input/event4` with `views/demo` (567 KB `.pkb`).
