#!/system/bin/sh
# MediaTek mtkfb can come up still showing the bootloader logo; these debugfs
# writes reprogram the panel.
grep -q ' /sys/kernel/debug ' /proc/mounts || mount -t debugfs none /sys/kernel/debug
echo resume > /sys/kernel/debug/mtkfb
echo "lcm:on" > /sys/kernel/debug/mtkfb
echo 200 > /sys/class/leds/lcd-backlight/brightness
