#!/bin/sh
# kioskd — the system side of the kiosked shell. Runs as root in the Alpine
# chroot and talks to the UI through files in $KIOSKED_DATA (the runtime's
# `kiosked.read/write` bridge):
#
#   UI writes   brightness      backlight in percent (0-100)
#               request         one command; removed once handled:
#                                 scan
#                                 connect\n<ssid>\n<passphrase, empty = open>
#                                 select\n<ssid>   (a saved network)
#                                 forget\n<ssid>
#   kioskd writes status.json   Wi-Fi, IP, battery, uptime, free space
#               networks.json   last scan, strongest first
#
# It also keeps wpa_supplicant, udhcpc and ntpd running for wlan0.

DATA=${KIOSKED_DATA:-/etc/kiosked/data}
WPA_CONF=/etc/wpa_supplicant/wpa_supplicant.conf
IFACE=wlan0
[ -f /etc/kiosked/device.conf ] && . /etc/kiosked/device.conf
BACKLIGHT=${BACKLIGHT:-/sys/class/leds/lcd-backlight/brightness}
BAT_CAPACITY=${BAT_CAPACITY:-/sys/class/power_supply/battery/capacity}

mkdir -p "$DATA"
chmod 700 "$DATA"

wpa() { wpa_cli -i "$IFACE" "$@" 2>/dev/null; }

# Atomic write so the UI never reads half a file.
put() { cat > "$DATA/.$1.tmp" && mv "$DATA/.$1.tmp" "$DATA/$1"; }

# JSON string escaping for awk: backslash, quote, control characters.
AWK_ESC='function esc(s) { gsub(/\\/, "\\\\", s); gsub(/"/, "\\\"", s); gsub(/[\001-\037]/, " ", s); return s }'

ensure_wifi() {
    ip link show "$IFACE" >/dev/null 2>&1 || return
    if [ ! -f "$WPA_CONF" ]; then
        mkdir -p "$(dirname "$WPA_CONF")"
        printf 'ctrl_interface=/var/run/wpa_supplicant\nupdate_config=1\n' > "$WPA_CONF"
        chmod 600 "$WPA_CONF"
    fi
    if ! pgrep -x wpa_supplicant >/dev/null; then
        ip link set "$IFACE" up
        wpa_supplicant -B -i "$IFACE" -c "$WPA_CONF"
        sleep 1
    fi
    # Renews the lease on every (re)connect: Alpine's wpa_cli.sh signals udhcpc.
    pgrep -f "wpa_cli -i $IFACE -a" >/dev/null ||
        wpa_cli -i "$IFACE" -a /etc/wpa_supplicant/wpa_cli.sh -B
    pgrep -f "udhcpc -i $IFACE" >/dev/null ||
        udhcpc -i "$IFACE" -b -R -p "/var/run/udhcpc.$IFACE.pid"
    # Android's network time is off with the framework stopped; the clock needs NTP.
    if ! pgrep -x ntpd >/dev/null && ip -4 addr show "$IFACE" | grep -q inet; then
        ntpd -p pool.ntp.org
    fi
}

network_id() {
    wpa list_networks | awk -F'\t' -v s="$1" 'NR > 1 && $2 == s { print $1; exit }'
}

# select_network disables every other network, so nothing is saved until this
# one connects: a wrong password must not cost the working network.
join() {
    wpa select_network "$1" >/dev/null
    tries=0
    while [ "$tries" -lt 20 ]; do
        state=$(wpa status)
        if echo "$state" | grep -qx "id=$1" && echo "$state" | grep -qx 'wpa_state=COMPLETED'; then
            wpa enable_network all >/dev/null
            wpa save_config >/dev/null
            return 0
        fi
        write_status
        sleep 1
        tries=$((tries + 1))
    done
    revert
    return 1
}

# Back to what is on disk, with every saved network usable again.
revert() {
    wpa reconfigure >/dev/null
    wpa enable_network all >/dev/null
}

connect() {
    ssid=$1 pass=$2
    id=$(network_id "$ssid")
    [ -n "$id" ] || id=$(wpa add_network | tail -n 1)
    # Hex spellings sidestep wpa_cli's quoting for any SSID or passphrase.
    wpa set_network "$id" ssid "$(printf %s "$ssid" | od -An -tx1 | tr -d ' \n')" >/dev/null
    if [ -z "$pass" ]; then
        wpa set_network "$id" key_mgmt NONE >/dev/null
    else
        psk=$(wpa_passphrase "$ssid" "$pass" | sed -n 's/^[[:space:]]*psk=\([0-9a-f]\{64\}\)$/\1/p')
        [ -n "$psk" ] || { revert; return 1; }
        wpa set_network "$id" key_mgmt WPA-PSK >/dev/null
        wpa set_network "$id" psk "$psk" >/dev/null
    fi
    join "$id"
}

use_saved() {
    id=$(network_id "$1")
    [ -n "$id" ] && join "$id"
}

forget() {
    id=$(network_id "$1")
    [ -n "$id" ] || return
    wpa remove_network "$id" >/dev/null
    wpa save_config >/dev/null
}

scan() {
    wpa scan >/dev/null
    sleep 4
    saved=$(wpa list_networks | awk -F'\t' 'NR > 1 { print $2 }')
    wpa scan_results | awk -F'\t' -v saved="$saved" "$AWK_ESC"'
        BEGIN { n = split(saved, s, "\n"); for (i = 1; i <= n; i++) known[s[i]] = 1 }
        # hidden networks report an empty or all-NUL name
        NR > 1 && $5 != "" && $5 !~ /^(\\x00)+$/ && !($5 in best && best[$5] >= $3) { best[$5] = $3; flags[$5] = $4 }
        END {
            printf "["; first = 1
            for (name in best) {
                printf "%s{\"ssid\":\"%s\",\"signal\":%d,\"secure\":%s,\"saved\":%s}", first ? "" : ",",
                    esc(name), best[name], (flags[name] ~ /WPA|WEP|RSN/) ? "true" : "false",
                    (name in known) ? "true" : "false"
                first = 0
            }
            print "]"
        }' | put networks.json
}

handle_request() {
    [ -f "$DATA/request" ] || return
    { IFS= read -r cmd; IFS= read -r arg1; IFS= read -r arg2; } < "$DATA/request"
    rm -f "$DATA/request" # holds a passphrase; gone before anything slow runs
    case "$cmd" in
        scan) scan ;;
        connect) connect "$arg1" "$arg2" && sleep 1 ;;
        select) use_saved "$arg1" && sleep 1 ;;
        forget) forget "$arg1" ;;
    esac
    write_status
}

apply_brightness() {
    want=$(cat "$DATA/brightness" 2>/dev/null) || return
    [ "$want" = "$applied" ] && return
    case "$want" in '' | *[!0-9]*) return ;; esac
    max=$(cat "$(dirname "$BACKLIGHT")/max_brightness" 2>/dev/null || echo 255)
    level=$((max * want / 100))
    [ "$level" -lt 3 ] && level=3 # never fully dark: the screen is the only way back
    echo "$level" > "$BACKLIGHT" && applied=$want
}

write_status() {
    wpa status | awk -F= -v bat="$(cat "$BAT_CAPACITY" 2>/dev/null)" \
        -v batstat="$(cat "$(dirname "$BAT_CAPACITY")/status" 2>/dev/null)" \
        -v rssi="$(wpa signal_poll | sed -n 's/^RSSI=//p')" \
        -v ip="$(ip -4 addr show "$IFACE" 2>/dev/null | awk '/inet /{ sub(/\/.*/, "", $2); print $2; exit }')" \
        -v mac="$(cat /sys/class/net/$IFACE/address 2>/dev/null)" \
        -v up="$(cut -d. -f1 /proc/uptime)" \
        -v free="$(df -h /data 2>/dev/null | awk 'NR == 2 { print $4 }')" "$AWK_ESC"'
        { v[$1] = substr($0, length($1) + 2) }
        END {
            printf "{\"wifi\":{\"state\":\"%s\",\"ssid\":\"%s\",\"signal\":%d},", esc(v["wpa_state"]), esc(v["ssid"]), rssi
            printf "\"ip\":\"%s\",\"mac\":\"%s\",", ip, mac
            printf "\"battery\":{\"level\":%d,\"charging\":%s},", bat, (batstat == "Charging" || batstat == "Full") ? "true" : "false"
            printf "\"uptime\":%d,\"free\":\"%s\"}\n", up, free
        }' | put status.json
}

applied=
tick=0
while true; do
    [ $((tick % 15)) -eq 0 ] && ensure_wifi
    handle_request
    apply_brightness
    [ $((tick % 3)) -eq 0 ] && write_status
    tick=$((tick + 1))
    sleep 1
done
