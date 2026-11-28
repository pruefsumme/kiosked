#!/system/bin/sh
# MediaTek MT8127 / MT6627 WMT Wi-Fi bringup.
# On stock ramdisks init.project.rc already runs wmt_loader + 6620_launcher;
# calling wmt_loader a second time while 6620_launcher holds /dev/stpwmt panics 3.4 kernels.
#
# The "already running" guard must NOT depend on the Alpine rootfs. If busybox is
# missing or empty, a `$BB pidof` test fails open and we reload the firmware into a
# live 6620_launcher -> watchdog reset. Use Android's own ps/grep instead.

BB=${BB:-/data/kiosked/rootfs/lib/ld-musl-armhf.so.1 /data/kiosked/rootfs/bin/busybox}

launcher_running() {
    ps | grep '[6]620_launcher' >/dev/null 2>&1
}

if [ ! -c /dev/stpwmt ]; then
    echo "[wifi] /dev/stpwmt missing; loading WMT detect driver"
    insmod /system/lib/modules/mtk_wmt_detect.ko 2>/dev/null
    mknod /dev/stpwmt c 190 0 2>/dev/null
    mknod /dev/wmtWifi c 153 0 2>/dev/null
fi

# conn_launcher is class core, but give a slow boot a moment before deciding it is absent
i=0
while ! launcher_running && [ $i -lt 10 ]; do
    sleep 1
    i=$((i + 1))
done

if launcher_running; then
    echo "[wifi] 6620_launcher already running; not reloading firmware"
else
    echo "[wifi] starting nvram_daemon + 6620_launcher"
    ps | grep '[n]vram_daemon' >/dev/null 2>&1 || /system/bin/nvram_daemon &
    sleep 1
    /system/bin/6620_launcher -p /system/etc/firmware/ &
fi

# Trigger the WMT driver once, then wait for wlan0 to show up (up to 15s)
if ! ip link show wlan0 >/dev/null 2>&1; then
    echo 1 > /dev/wmtWifi
fi

i=0
while ! ip link show wlan0 >/dev/null 2>&1 && [ $i -lt 15 ]; do
    sleep 1
    i=$((i + 1))
done

if ip link show wlan0 >/dev/null 2>&1; then
    echo "[wifi] wlan0 is present"
else
    echo "[wifi] wlan0 did not appear"
fi
