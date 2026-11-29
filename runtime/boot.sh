#!/system/bin/sh
# Executed as root by init.rc on every boot (/data/kiosked/boot.sh)

[ -e /data/local/tmp/kiosked-safe ] && exit 0

BASE=/data/kiosked
ROOT=$BASE/rootfs
export BB="$ROOT/lib/ld-musl-armhf.so.1 $ROOT/bin/busybox"

exec >$BASE/boot.log 2>&1
chmod 644 "$BASE/boot.log" 2>/dev/null
echo "[kiosked] starting boot.sh"

# Give adbd a few seconds up front so USB recovery is always reachable
sleep 3
[ -e /data/local/tmp/kiosked-safe ] && exit 0

# Never hand control to a half-installed rootfs: an empty busybox/loader would
# make the wifi guard fail open and reload WMT firmware into a live launcher.
if [ ! -s "$ROOT/bin/busybox" ] || [ ! -x "$ROOT/bin/busybox" ] || [ ! -s "$ROOT/lib/ld-musl-armhf.so.1" ]; then
    echo "[kiosked] rootfs incomplete at $ROOT; staying in adb-safe mode"
    exit 0
fi

if ! $BB true >/dev/null 2>&1; then
    echo "[kiosked] busybox is not runnable; staying in adb-safe mode"
    exit 0
fi

# Boot-loop guard: after 3 starts in a row that did not last 2 minutes, sit one
# out so adb stays usable. The start after that tries again.
n=$($BB cat "$BASE/boot-attempts" 2>/dev/null)
if [ "${n:-0}" -ge 3 ]; then
    echo 0 > "$BASE/boot-attempts"
    echo "[kiosked] 3 starts in a row failed; staying in adb-safe mode"
    exit 0
fi
echo $((${n:-0} + 1)) > "$BASE/boot-attempts"
$BB sync
(sleep 120 && echo 0 > "$BASE/boot-attempts") &

# Per-device panel wake-up, before anything draws
[ -f "$BASE/display.sh" ] && /system/bin/sh "$BASE/display.sh"

[ -f "$BASE/device.conf" ] && . "$BASE/device.conf"
if [ -e /data/local/tmp/kiosked-nowifi ]; then
    echo "[kiosked] wifi skipped (kiosked-nowifi)"
elif [ -f "$BASE/wifi.sh" ]; then
    /system/bin/sh "$BASE/wifi.sh"
fi

$BB mkdir -p "$ROOT/proc" "$ROOT/sys" "$ROOT/dev" "$ROOT/run" "$ROOT/system"
$BB mountpoint -q "$ROOT/proc"    || $BB mount -t proc proc "$ROOT/proc"
$BB mountpoint -q "$ROOT/sys"     || $BB mount -t sysfs sys "$ROOT/sys"
$BB mountpoint -q "$ROOT/dev"     || $BB mount -o bind /dev "$ROOT/dev"
# /dev is now Android's devtmpfs, which has no shm/pts dirs; create them after the bind
$BB mkdir -p "$ROOT/dev/pts" "$ROOT/dev/shm"
$BB mountpoint -q "$ROOT/dev/pts" || $BB mount -t devpts devpts "$ROOT/dev/pts"
$BB mountpoint -q "$ROOT/dev/shm" || $BB mount -t tmpfs tmpfs "$ROOT/dev/shm"
# Expose /system read-only inside chroot so stock wpa_supplicant works on first boot before apk add
$BB mountpoint -q "$ROOT/system"  || $BB mount -o bind /system "$ROOT/system"

if [ -c "$ROOT/dev/graphics/fb0" ] && [ ! -e "$ROOT/dev/fb0" ]; then
    $BB ln -s /dev/graphics/fb0 "$ROOT/dev/fb0"
fi

[ -f "$BASE/guardian.sh" ] && /system/bin/sh "$BASE/guardian.sh" &

exec $BB chroot "$ROOT" /bin/sh /etc/kiosked/init-alpine.sh
