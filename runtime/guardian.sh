#!/system/bin/sh
# Keeps wall-mounted tablet batteries around 45-55% so old Li-Pos don't swell.

BASE=/data/kiosked
[ -f "$BASE/device.conf" ] && . "$BASE/device.conf"

[ -n "$BAT_CAPACITY" ] && [ -n "$BAT_CHARGE_PAUSE" ] || exit 0
[ -f "$BAT_CAPACITY" ] && [ -w "$BAT_CHARGE_PAUSE" ] || exit 0

while true; do
    cap=$(cat "$BAT_CAPACITY" 2>/dev/null)
    if [ -n "$cap" ]; then
        if [ "$cap" -ge 55 ]; then
            echo 1 > "$BAT_CHARGE_PAUSE"
        elif [ "$cap" -le 45 ]; then
            echo 0 > "$BAT_CHARGE_PAUSE"
        fi
    fi
    sleep 60
done
