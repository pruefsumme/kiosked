#!/system/bin/sh
# Unpacks staged Alpine rootfs + runtime files into /data/kiosked as root.
# Triggered via: setprop debug.kiosked.install 1

STAGE=/data/local/tmp/kiosked-stage
DEST=/data/kiosked

chmod 755 "$STAGE/ld-musl.so" "$STAGE/busybox"
BB="$STAGE/ld-musl.so $STAGE/busybox"

$BB mkdir -p "$DEST/rootfs"
$BB tar -xzf "$STAGE/rootfs.tar.gz" -C "$DEST/rootfs"

$BB mkdir -p "$DEST/rootfs/etc/kiosked/modules" "$DEST/rootfs/etc/wpa_supplicant"

for f in boot.sh guardian.sh; do
    $BB cp "$STAGE/runtime/$f" "$DEST/$f"
    $BB sed -i 's/\r$//' "$DEST/$f"
    $BB chmod 755 "$DEST/$f"
done

for f in device.conf wifi.sh; do
    if [ -f "$STAGE/device/$f" ]; then
        $BB cp "$STAGE/device/$f" "$DEST/$f"
        $BB sed -i 's/\r$//' "$DEST/$f"
        $BB chmod 755 "$DEST/$f"
    fi
done

$BB cp "$STAGE/runtime/init-alpine.sh" "$DEST/rootfs/etc/kiosked/init-alpine.sh"
$BB sed -i 's/\r$//' "$DEST/rootfs/etc/kiosked/init-alpine.sh"
$BB chmod 755 "$DEST/rootfs/etc/kiosked/init-alpine.sh"

$BB cp "$STAGE/runtime/k34shim.c" "$DEST/rootfs/etc/kiosked/k34shim.c"
$BB cp "$STAGE/runtime/shell/Shell.qml" "$DEST/rootfs/etc/kiosked/Shell.qml"
$BB cp -r "$STAGE/modules/"* "$DEST/rootfs/etc/kiosked/modules/"

if [ -f "$STAGE/wpa_supplicant.conf" ]; then
    $BB cp "$STAGE/wpa_supplicant.conf" "$DEST/rootfs/etc/wpa_supplicant/wpa_supplicant.conf"
fi

echo "nameserver 1.1.1.1" > "$DEST/rootfs/etc/resolv.conf"

start kiosked_boot
