# PocketJS framebuffer runtime

`kiosked` uses [PocketJS](https://pocketjs.dev/) (`pocket-linux-kms`) as its Layer 3 UI runtime: a single ~2.1 MB static binary bundling QuickJS, Taffy flexbox, native spring/tween animations, and a damage-limited software rasterizer writing straight to `/dev/fb0` with `/dev/input/event*` touch.

## Why there are patches

`patches/linux-fbdev-evdev.patch` makes three minimal changes on top of the pinned upstream commit (`VERSION`):

1. **musl `ioctl` compatibility (`platforms/linux/evdev/src/native.rs`)** — uses `libc::Ioctl` instead of `libc::c_ulong` so `armv7-unknown-linux-musleabihf` compiles cleanly.
2. **Legacy Type-A touchscreens (`platforms/linux/evdev/src/lib.rs`)** — maps `ABS_MT_POSITION_X`/`Y` when `ABS_MT_SLOT` is absent (common on 2012–2015 Android kernels such as MediaTek `mtk-tpd`).
3. **Double-buffer panning + partial refresh (`platforms/linux/fbdev/`)** — writes damaged rects to both front/back buffers and alternates `FBIOPAN_DISPLAY` so MediaTek `mtkfb` scans out every frame smoothly.

`patches/linux-letterbox.patch` lets one build serve every tablet: on a framebuffer larger than the layout in `pocket.host.json` (960×540), the picture is centred with a black border and touches are shifted to match. PocketJS limits a touch layout to 1024 pixels a side, so the layout cannot simply grow with the screen.

`patches/kiosked-bridge.patch` adds the file bridge between the UI and `runtime/kioskd.sh`.

## Building

```sh
python runtime/pocketjs/build.py
```

This writes a static ARMv7 binary to `dist/kiosked-ui`.
