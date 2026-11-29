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
devices/           per-device configs (fb0, touch evdev, Wi-Fi and display bringup, pocket.host.json)
views/             the shell (clock, apps, settings, themes) and a demo panel
tests/             python -m unittest discover tests
```

## quickstart

> **Use at your own risk.** Always keep a backup of your stock `boot.img`.

You need Python 3.10+, git, adb, [Bun](https://bun.sh/), Docker, a tool to dump and flash `boot.img`, and the [Alpine armv7 mini root filesystem](https://dl-cdn.alpinelinux.org/alpine/v3.21/releases/armv7/alpine-minirootfs-3.21.3-armv7.tar.gz). Run the commands from a clone of this repository (`pip install -e .` adds a `kiosked` command).

The shell is laid out for 960×540, the Alcatel I213's screen. Other screen sizes are not supported yet.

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
   The patched image starts kiosked on every boot and lets anyone with the USB cable get root.

3. **Build the static PocketJS UI binary** (uses Docker `messense/cargo-zigbuild` + Bun):
   ```sh
   python runtime/pocketjs/build.py --device devices/alcatel-i213
   ```

4. **Deploy**:
   ```sh
   python -m kiosked deploy \
     --rootfs alpine-minirootfs-3.21.3-armv7.tar.gz \
     --device devices/alcatel-i213 \
     --ssh-key ~/.ssh/id_ed25519.pub
   ```
   This adds Wi-Fi and SSH to Alpine, builds the shell, and installs both with the binary from step 3 (`--bundle` installs another view instead). Then join your network under **Settings → Wi-Fi**.

   `--wpa-conf <file>` preconfigures Wi-Fi instead. The file needs `ctrl_interface=/var/run/wpa_supplicant` and `update_config=1` for the Wi-Fi screen to work with it.

   Deploying again keeps saved Wi-Fi networks, SSH keys and settings, and the shell's settings. Everything else in the Linux system is replaced, including packages you added.

5. **Iterate on the shell live**:
   Edit `views/shell/`, then compile and push it straight to the tablet (over ADB or Wi-Fi SSH). A push over ADB lasts until the next reboot.
   ```sh
   python -m kiosked dev views/shell -d devices/alcatel-i213
   python -m kiosked dev views/shell -d devices/alcatel-i213 --ssh root@<tablet-ip>
   ```

## themes

**Daylight** is built in. Pick themes under **Settings → Theme**.

**Flip clock** is an optional add-on, an HTC Sense-style clock in its own repository, [htc-kiosked](https://github.com/pruefsumme/htc-kiosked):

```sh
git clone https://github.com/pruefsumme/htc-kiosked views/shell/themes/htc
```

Run `deploy` or `dev` again to include it. It is AGPL-3.0-or-later, so a shell bundle that contains it is covered by the AGPL.

To write your own, add a folder under `views/shell/themes/`; the contract is in [themes/api.ts](views/shell/themes/api.ts).

## adding a device

Run `python -m kiosked probe -o devices/<vendor-model>` to generate `device.conf` and `pocket.host.json`, then add an optional `wifi.sh` if your SoC needs vendor blobs to spawn `wlan0`, and an optional `display.sh` if the panel stays on the boot logo. See [devices/alcatel-i213/](devices/alcatel-i213/) for a working MediaTek MT8127 example.

## recovery

- **Stop kiosked from starting:** `adb shell touch /data/local/tmp/kiosked-safe`, then power-cycle. Delete the file to turn it back on.
- **Boot loop:** after 3 starts in a row that last under 2 minutes, kiosked skips one start.
- **Logs:** `/data/kiosked/boot.log` (startup) and `/data/local/tmp/kiosked-install.log` (last deploy).

## license

[MIT](LICENSE). The bundled fonts are under the SIL Open Font License.
