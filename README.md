# kiosked

Turn old drawer tablets into lightweight Linux wall panels without fighting mainline kernels or bloated browsers.

Most 2012–2017 Android tablets have ~512 MB RAM, ancient WebViews with broken TLS, and zero mainline Wi-Fi support. `kiosked` takes a pragmatic shortcut: keep the tablet's factory kernel (`boot.img`) and Wi-Fi blobs so hardware works, disable the Android userspace (`zygote`, `surfaceflinger`, `mediaserver`), and boot into a ~30 MB Alpine Linux chroot running `sshd`, a battery cap daemon, and a **~2.1 MB static [PocketJS](https://pocketjs.dev/) framebuffer UI** (`QuickJS` + `Taffy` flexbox + damage-limited software rasterizer straight to `/dev/fb0`).

Write views in **SolidJS + Tailwind (`.tsx`)** on your computer and push them live to the tablet in ~1 second — no browser engine or bundler melting your 2013 tablet on the wall.

## architecture

```
Layer 3: views/             SolidJS + Tailwind (.tsx) panels compiled to .pkb bundles
Layer 2: runtime/           Alpine chroot (Wi-Fi, sshd, battery cap) + static PocketJS fb0 host
Layer 1: kiosked/ + devices/ boot.img patcher, adb probe tool, and per-tablet hardware quirks
```

## layout

```
kiosked/           zero-dep Python CLI (probe, inspect, patch-boot, deploy, dev)
runtime/           Alpine boot glue, kernel <3.17 syscall shim, battery guardian, PocketJS ARMv7 build
devices/           per-device configs (fb0, touch evdev, Wi-Fi bringup, pocket.host.json)
views/             starter SolidJS + Tailwind kiosk panels
```

## quickstart

> **Use at your own risk.** Always keep a backup of your stock `boot.img`.

1. **Probe your tablet over ADB** (on stock Android, before flashing anything):
   ```sh
   python -m kiosked probe -o devices/my-tablet
   ```
   This detects the SoC, architecture, framebuffer resolution, touchscreen `/dev/input/event*`, backlight, and battery sysfs paths and writes a draft `device.conf` + `pocket.host.json`.

2. **Patch and flash `boot.img`**:
   Dump your stock `boot.img` (`mtkclient`, `fastboot`, `heimdall`, etc.), patch the ramdisk, and flash it back:
   ```sh
   python -m kiosked inspect boot.img
   python -m kiosked patch-boot boot.img -d devices/alcatel-i213 -o boot-kiosked.img
   ```

3. **Build the static PocketJS UI binary** (uses Docker `messense/cargo-zigbuild` + Bun):
   ```sh
   python runtime/pocketjs/build.py --device devices/alcatel-i213
   ```

4. **Deploy Alpine + your device profile**:
   ```sh
   python -m kiosked deploy \
     --rootfs alpine-minirootfs-3.21.3-armv7.tar.gz \
     --device devices/alcatel-i213 \
     --ui-bin dist/kiosked-ui-alcatel-i213
   ```

5. **Iterate on views live**:
   Edit `views/demo/app.tsx`, then compile and push it straight to the tablet (over ADB or Wi-Fi SSH):
   ```sh
   python -m kiosked dev views/demo -d devices/alcatel-i213
   # or over Wi-Fi once sshd is running:
   python -m kiosked dev views/demo -d devices/alcatel-i213 --ssh root@<tablet-ip>
   ```

## adding a device

Run `python -m kiosked probe -o devices/<vendor-model>` to generate `device.conf` and `pocket.host.json`, then add an optional `wifi.sh` if your SoC needs vendor blobs to spawn `wlan0`. See [devices/alcatel-i213/](devices/alcatel-i213/) for a working MediaTek MT8127 example.

## license

[MIT](LICENSE)
