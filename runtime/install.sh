#!/system/bin/sh
# Unpacks staged Alpine rootfs + runtime files into /data/kiosked as root.
# Run by init when `kiosked deploy` sets debug.kiosked.install=1.

STAGE=/data/local/tmp/kiosked-stage
DEST=/data/kiosked
LOG=/data/local/tmp/kiosked-install.log

umask 022
exec >"$LOG" 2>&1  # deploy reads this to learn how it went
echo "[install] start"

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

# Stop a running kiosked, then detach every mount under the old tree. rm -rf
# walks into mounts, and `kiosked dev` mounts all of userdata at rootfs/data.
setprop ctl.stop kiosked_boot
for p in /proc/[0-9]*; do
    [ "$($BB readlink "$p/root" 2>/dev/null)" = "$DEST/rootfs" ] && kill -9 "${p#/proc/}" 2>/dev/null
done
mounts() { $BB awk -v r="$DEST/rootfs" '$2 == r || index($2, r "/") == 1 { print $2 }' /proc/mounts; }
for m in $(mounts | $BB sort -r); do
    $BB umount "$m" 2>/dev/null || $BB umount -l "$m"
done
if ! left=$(mounts) || [ -n "$left" ]; then
    echo "[install] cannot clear mounts under $DEST/rootfs; aborting" >&2
    exit 1
fi

# What belongs to the user survives a re-install. keep.tar exists only while it
# may be the sole copy, so an interrupted install never overwrites it.
KEEP="etc/wpa_supplicant/wpa_supplicant.conf etc/ssh root etc/kiosked/data"
if [ ! -f "$DEST/keep.tar" ]; then
    have=
    for f in $KEEP; do [ -e "$DEST/rootfs/$f" ] && have="$have $f"; done
    if [ -n "$have" ]; then
        if ! { $BB tar -cf "$DEST/keep.tmp" -C "$DEST/rootfs" $have && $BB mv "$DEST/keep.tmp" "$DEST/keep.tar"; }; then
            echo "[install] cannot save user data (disk full?); aborting" >&2
            exit 1
        fi
        $BB sync
    fi
fi

# Wipe the previous tree first: a half-finished install can leave 0-byte files
# that the new tarball does not overwrite.
$BB rm -rf "$DEST/rootfs"
$BB mkdir -p "$DEST/rootfs"
$BB tar -xzf "$STAGE/rootfs.tar.gz" -C "$DEST/rootfs"

if [ ! -s "$DEST/rootfs/bin/busybox" ]; then
    echo "[install] extraction failed: rootfs/bin/busybox is empty; aborting" >&2
    exit 1
fi

if [ -f "$DEST/keep.tar" ]; then
    if ! $BB tar -xf "$DEST/keep.tar" -C "$DEST/rootfs"; then
        echo "[install] cannot restore user data from $DEST/keep.tar; aborting" >&2
        exit 1
    fi
    $BB rm -f "$DEST/keep.tar"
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

for f in device.conf wifi.sh display.sh; do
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

$BB cp "$STAGE/runtime/kioskd.sh" "$DEST/rootfs/etc/kiosked/kioskd.sh"
$BB sed -i 's/\r$//' "$DEST/rootfs/etc/kiosked/kioskd.sh"
$BB chmod 755 "$DEST/rootfs/etc/kiosked/kioskd.sh"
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
    $BB chmod 600 "$DEST/rootfs/etc/wpa_supplicant/wpa_supplicant.conf"
fi

# Add the pushed key to any already there. sshd ignores keys others can write.
if [ -f "$STAGE/authorized_keys" ]; then
    ssh="$DEST/rootfs/root/.ssh"
    $BB mkdir -p "$ssh"
    $BB touch "$ssh/authorized_keys"
    $BB awk '{ sub(/\r$/, "") } NF && !seen[$0]++' "$ssh/authorized_keys" "$STAGE/authorized_keys" > "$ssh/keys.new"
    $BB mv "$ssh/keys.new" "$ssh/authorized_keys"
    $BB chown -R 0:0 "$ssh"
    $BB chmod 700 "$ssh"
    $BB chmod 600 "$ssh/authorized_keys"
fi

echo "nameserver 1.1.1.1" > "$DEST/rootfs/etc/resolv.conf"

$BB rm -f "$DEST/boot-attempts"
echo "[install] done"

# Start now; init also starts it on every boot
setprop debug.kiosked.start 1
