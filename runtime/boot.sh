#!/system/bin/sh
# Executed as root by init.rc on every boot (/data/kiosked/boot.sh)

BASE=/data/kiosked
ROOT=$BASE/rootfs
export BB="$ROOT/lib/ld-musl-armhf.so.1 $ROOT/bin/busybox"

exec >$BASE/boot.log 2>&1
echo "[kiosked] starting boot.sh"

if [ ! -f "$ROOT/bin/busybox" ]; then
    echo "[kiosked] rootfs missing at $ROOT"
    exit 0
fi

[ -f "$BASE/device.conf" ] && . "$BASE/device.conf"
[ -f "$BASE/wifi.sh" ] && /system/bin/sh "$BASE/wifi.sh"

$BB mkdir -p "$ROOT/proc" "$ROOT/sys" "$ROOT/dev" "$ROOT/dev/pts" "$ROOT/dev/shm" "$ROOT/run" "$ROOT/system"
$BB mountpoint -q "$ROOT/proc"    || $BB mount -t proc proc "$ROOT/proc"
$BB mountpoint -q "$ROOT/sys"     || $BB mount -t sysfs sys "$ROOT/sys"
$BB mountpoint -q "$ROOT/dev"     || $BB mount -o bind /dev "$ROOT/dev"
$BB mountpoint -q "$ROOT/dev/pts" || $BB mount -t devpts devpts "$ROOT/dev/pts"
$BB mountpoint -q "$ROOT/dev/shm" || $BB mount -t tmpfs tmpfs "$ROOT/dev/shm"
# Expose /system read-only inside chroot so stock wpa_supplicant works on first boot before apk add
$BB mountpoint -q "$ROOT/system"  || $BB mount -o bind /system "$ROOT/system"

if [ -c "$ROOT/dev/graphics/fb0" ] && [ ! -e "$ROOT/dev/fb0" ]; then
    $BB ln -s /dev/graphics/fb0 "$ROOT/dev/fb0"
fi

[ -f "$BASE/guardian.sh" ] && /system/bin/sh "$BASE/guardian.sh" &

exec $BB chroot "$ROOT" /bin/sh /etc/kiosked/init-alpine.sh
