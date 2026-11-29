#!/system/bin/sh
# Unpacks staged Alpine rootfs + runtime files into /data/kiosked as root.
# Triggered via: setprop debug.kiosked.install 1

STAGE=/data/local/tmp/kiosked-stage
DEST=/data/kiosked

# Refuse to install from an empty stage: a 0-byte busybox/rootfs used to produce
# a half-populated rootfs that later failed open into a WMT watchdog reset.
if [ ! -s "$STAGE/ld-musl.so" ] || [ ! -s "$STAGE/busybox" ]; then
    echo "[install] staged loader/busybox missing or empty; aborting" >&2
    exit 1
fi
if [ ! -s "$STAGE/rootfs.tar.gz" ]; then
    echo "[install] staged rootfs.tar.gz missing or empty; aborting" >&2
    exit 1
fi

chmod 755 "$STAGE/ld-musl.so" "$STAGE/busybox"
BB="$STAGE/ld-musl.so $STAGE/busybox"

# Drop mounts left by a previous chroot before replacing the tree
for m in system dev/shm dev/pts dev sys proc; do
    $BB umount "$DEST/rootfs/$m" 2>/dev/null
done

$BB mkdir -p "$DEST/rootfs"
# Wipe the previous tree first: a half-finished install can leave 0-byte files
# that the new tarball does not overwrite.
$BB rm -rf "$DEST/rootfs"
$BB mkdir -p "$DEST/rootfs"
$BB tar -xzf "$STAGE/rootfs.tar.gz" -C "$DEST/rootfs"

if [ ! -s "$DEST/rootfs/bin/busybox" ]; then
    echo "[install] extraction failed: rootfs/bin/busybox is empty; aborting" >&2
    exit 1
fi

$BB mkdir -p "$DEST/rootfs/etc/kiosked" "$DEST/rootfs/etc/wpa_supplicant"

for f in boot.sh guardian.sh; do
    $BB cp "$STAGE/runtime/$f" "$DEST/$f"
    $BB sed -i 's/\r$//' "$DEST/$f"
    $BB chmod 755 "$DEST/$f"
    if [ ! -s "$DEST/$f" ]; then
        echo "[install] copied $f is empty; aborting" >&2
        exit 1
    fi
done

for f in device.conf wifi.sh; do
    if [ -f "$STAGE/device/$f" ]; then
        $BB cp "$STAGE/device/$f" "$DEST/$f"
        $BB sed -i 's/\r$//' "$DEST/$f"
        $BB chmod 755 "$DEST/$f"
        if [ ! -s "$DEST/$f" ]; then
            echo "[install] copied $f is empty; aborting" >&2
            exit 1
        fi
    fi
done

[ -f "$DEST/device.conf" ] && $BB cp "$DEST/device.conf" "$DEST/rootfs/etc/kiosked/device.conf"

$BB cp "$STAGE/runtime/init-alpine.sh" "$DEST/rootfs/etc/kiosked/init-alpine.sh"
$BB sed -i 's/\r$//' "$DEST/rootfs/etc/kiosked/init-alpine.sh"
$BB chmod 755 "$DEST/rootfs/etc/kiosked/init-alpine.sh"

$BB cp "$STAGE/runtime/k34shim.c" "$DEST/rootfs/etc/kiosked/k34shim.c"

if [ -f "$STAGE/kiosked-ui" ]; then
    $BB mkdir -p "$DEST/rootfs/usr/local/bin"
    $BB cp "$STAGE/kiosked-ui" "$DEST/rootfs/usr/local/bin/kiosked-ui"
    $BB chmod 755 "$DEST/rootfs/usr/local/bin/kiosked-ui"
fi

if [ -f "$STAGE/app.pkb" ]; then
    $BB cp "$STAGE/app.pkb" "$DEST/rootfs/etc/kiosked/app.pkb"
fi

if [ -f "$STAGE/wpa_supplicant.conf" ]; then
    $BB cp "$STAGE/wpa_supplicant.conf" "$DEST/rootfs/etc/wpa_supplicant/wpa_supplicant.conf"
fi

echo "nameserver 1.1.1.1" > "$DEST/rootfs/etc/resolv.conf"

# Ask init to start the boot service (also works from an adb shell)
setprop debug.kiosked.start 1
# And keep it enabled across reboots
setprop persist.kiosked.enabled 1
