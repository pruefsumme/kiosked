# kiosked

turn old drawer tablets into barebones linux wall panels without fighting mainline kernels or bloated webviews.

most 2012-2017 android tablets have ~512mb ram, ancient webviews with broken tls, and zero mainline linux wifi support. `kiosked` takes a lazy, pragmatic shortcut: keep the tablet's factory kernel (`boot.img`) and wifi blobs so hardware just works, disable the entire android userspace (`zygote`, `surfaceflinger`, `mediaserver`) in `init.rc`, and boot straight into a ~30mb alpine linux rootfs running `sshd` + a lightweight `/dev/fb0` qml shell.

no node bundlers or cross-compilers needed to make panels. ssh into the tablet, edit `.qml` files in `/etc/kiosked/modules/`, hit save, and `inotify` reloads the screen in place.

## layout

```
kiosked/       zero-dep python cli (inspect, patch-boot, deploy)
runtime/       init.kiosked.rc, install/boot scripts, linux <3.17 shim, qml fb0 host
devices/       per-device quirks (offsets, sysfs paths, wifi bringup)
modules/       plain-text qml modules hot-loaded from /etc/kiosked/modules
```

## bringup

1. dump your tablet's `boot.img` (via `mtkclient`, `heimdall`, `fastboot`, etc.)
2. patch the ramdisk so android stays off and `init.kiosked.rc` runs on boot:
   ```sh
   python -m kiosked inspect boot.img
   python -m kiosked patch-boot boot.img -d devices/alcatel-i213 -o boot-kiosked.img
   ```
3. flash `boot-kiosked.img` back to `boot` (keep your stock backup). on boot, the kernel idles at ~5mb ram and listens on `adb`.
4. push `alpine-minirootfs` + your device profile over `adb`:
   ```sh
   python -m kiosked deploy --rootfs alpine-minirootfs-armv7.tar.gz --device devices/alcatel-i213 --wpa-conf wpa_supplicant.conf
   ```
5. `ssh root@<tablet-ip>` and edit anything under `/etc/kiosked/modules/`.

## adding a device

drop a folder in `devices/<vendor-model>/` with a `device.conf` and an optional `wifi.sh` that spawns `wlan0` (usually 3-5 lines copied from the stock `init.<board>.rc`). see `devices/alcatel-i213/` for a working mediatek mt8127 example.

## license

mit
