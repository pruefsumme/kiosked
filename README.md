# kiosked

Turn old drawer tablets into barebones linux wall panels without fighting mainline kernels or bloated webviews.

Most 2012-2017 android tablets have ~512mb ram, ancient webviews with broken tls, and zero mainline linux wifi support. `kiosked` takes a lazy, pragmatic shortcut: keep the tablet's factory kernel (`boot.img`) and wifi blobs so hardware just works, disable the entire android userspace (`zygote`, `surfaceflinger`, `mediaserver`) in `init.rc`, and boot straight into a ~30mb alpine linux rootfs running `sshd` + a lightweight `/dev/fb0` qml shell.

No node bundlers or cross-compilers needed to make panels. ssh into the tablet, edit `.qml` files in `/etc/kiosked/modules/`, hit save, and `inotify` reloads the screen in place.

## layout

```
kiosked/       zero-dep python cli for unpacking & patching boot.img
runtime/       alpine boot glue, linux <3.17 syscall shim, battery cap, qml fb0 host
devices/       per-device quirks (offsets, sysfs paths, wifi bringup)
modules/       plain-text qml modules hot-loaded from /etc/kiosked/modules
```

## how bringup works

USE AT OWN RISK!!!!!!!!!! 

1. Dump your tablet's `boot.img` (via `mtkclient`, `heimdall`, `fastboot`, etc.)
2. Patch the ramdisk so android stays off and the `kiosked` hook runs on boot:
   ```sh
   python -m kiosked inspect boot.img
   python -m kiosked patch-boot boot.img -o boot-kiosked.img
   ```
3. Flash `boot-kiosked.img` back to `boot` (keep your stock backup). on boot, android uses ~5mb ram total and listens on `adb`.
4. Push `alpine-minirootfs` + your device profile (`devices/<model>/`) via `runtime/install-adb.sh` and trigger `adb shell setprop debug.kiosked.install 1`.
5. `ssh root@<tablet-ip>` and edit anything under `/etc/kiosked/modules/`.

## adding a device

Drop a folder in `devices/<vendor-model>/` with a `device.conf` and an optional `wifi.sh` that spawns `wlan0` (usually 3-5 lines copied from the stock `init.<board>.rc`). see `devices/alcatel-i213/` for a working mediatek mt8127 example.

## license

[MIT :P](LICENSE)
