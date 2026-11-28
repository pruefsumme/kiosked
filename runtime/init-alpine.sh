#!/bin/sh
# Runs inside the Alpine Linux chroot on boot (/etc/kiosked/init-alpine.sh)

export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
export HOME=/root
[ -f /lib/libk34shim.so ] && export LD_PRELOAD=/lib/libk34shim.so

hostname kiosked 2>/dev/null

# Localhost-only root shell reachable via `adb forward tcp:2323 tcp:2323`
# (the Alpine minirootfs busybox has no telnetd applet, but nc supports -e)
if command -v nc >/dev/null 2>&1; then
    nc -lk -s 127.0.0.1 -p 2323 -e /bin/sh 2>/dev/null &
elif command -v telnetd >/dev/null 2>&1; then
    telnetd -i 127.0.0.1 -p 2323 -l /bin/sh 2>/dev/null
fi

# Bring up Wi-Fi if /etc/wpa_supplicant/wpa_supplicant.conf is configured
if [ -f /etc/wpa_supplicant/wpa_supplicant.conf ] && ip link show wlan0 >/dev/null 2>&1; then
    ip link set wlan0 up
    if [ -x /sbin/wpa_supplicant ]; then
        wpa_supplicant -B -i wlan0 -c /etc/wpa_supplicant/wpa_supplicant.conf
    elif [ -x /system/bin/wpa_supplicant ]; then
        /system/bin/wpa_supplicant -B -i wlan0 -c /etc/wpa_supplicant/wpa_supplicant.conf
    fi
    udhcpc -i wlan0 -b -q
fi

# Start SSH daemon if installed
if [ -x /usr/sbin/sshd ]; then
    mkdir -p /run/sshd
    ssh-keygen -A >/dev/null 2>&1
    /usr/sbin/sshd
fi

# Launch the /dev/fb0 QML shell if built, keeping it alive
if [ -x /usr/local/bin/kiosked-shell ]; then
    export QT_QPA_PLATFORM=linuxfb:fb=/dev/fb0
    export QT_QUICK_BACKEND=software
    while true; do
        /usr/local/bin/kiosked-shell /etc/kiosked/Shell.qml
        sleep 2
    done
fi

exec /bin/sh -c "while true; do sleep 3600; done"
