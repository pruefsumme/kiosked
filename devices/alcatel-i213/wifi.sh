#!/system/bin/sh
# MediaTek MT8127 / MT6627 WMT Wi-Fi bringup

if [ ! -c /dev/wmtWifi ]; then
    insmod /system/lib/modules/mtk_wmt_detect.ko 2>/dev/null
    mknod /dev/stpwmt c 190 0 2>/dev/null
    mknod /dev/wmtWifi c 153 0 2>/dev/null
fi

$BB pidof nvram_daemon >/dev/null 2>&1 || /system/bin/nvram_daemon &
sleep 1
/system/bin/wmt_loader
$BB pidof 6620_launcher >/dev/null 2>&1 || /system/bin/6620_launcher -p /system/etc/firmware/ &
sleep 2

echo 1 > /dev/wmtWifi
