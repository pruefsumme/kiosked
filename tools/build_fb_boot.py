"""Build a boot image that renders the kiosk UI with no adb and no Android UI.

Delta vs the known-good boot-kiosked.img:
  * init.kiosked.rc replaced (auto-start disarmed, kiosk_fb service added)
  * /sbin/fbclock        - static ARMv7 renderer
  * /sbin/kiosk-fb.sh    - stops the framework, then execs the renderer
  * init.usb.rc untouched (stock)

Everything else is byte-identical; repacking uses the same tool that built the
known-good image.
"""
import gzip
import io
import sys
from pathlib import Path

REPO = Path(r"C:\Users\Bastian\Workspace\kiosked")
TOOLS = Path(r"C:\Users\Bastian\.gemini\antigravity\scratch\alcatel-panel\tools")
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(TOOLS))

import bootimg_tool
from kiosked.cpio import CpioEntry, read_cpio, write_cpio
from kiosked.bootimg import unpack_bootimg

WORK = Path(r"C:\Users\Bastian\.gemini\antigravity\scratch\alcatel-panel\work")
SRC = WORK / "boot-kiosked.img"
UNP = WORK / "unp-fb"
DST = WORK / "boot-kiosked-fb.img"
DST16 = WORK / "boot-kiosked-fb-16m.img"
BIN = REPO / "runtime" / "fbui" / "fbclock"

RC = """\
# Imported by init.rc. Kiosk framebuffer shell.

on post-fs-data
    mkdir /data/kiosked 0755 root root

# Never let a saved value hide adb
on property:persist.sys.usb.config=mtp
    setprop persist.sys.usb.config mtp,adb

on property:persist.sys.usb.config=mass_storage
    setprop persist.sys.usb.config mtp,adb

on boot
    setprop persist.sys.usb.config mtp,adb
    setprop sys.usb.config mtp,adb
    start adbd

# Disarm any stale kiosked auto-start flag left on /data
on property:persist.kiosked.enabled=1
    setprop persist.kiosked.enabled 0

on property:debug.kiosked.start=1
    setprop debug.kiosked.start 0
    start kiosked_boot

on property:debug.kiosked.reset=1
    setprop debug.kiosked.reset 0
    stop kiosked_boot

# Takes the panel from the framework and draws the clock.
# class core: this device's init.rc never fires class_start late_start
# (no framework), but core demonstrably starts (vold/netd run).
service kiosk_fb /system/bin/sh /sbin/kiosk-fb.sh
    class core
    user root
    group root graphics system
    seclabel u:r:init:s0

service kiosked_boot /system/bin/sh /data/kiosked/boot.sh
    class late_start
    user root
    group root
    seclabel u:r:init:s0
    disabled
    oneshot
"""

FB_SH = """\
#!/system/bin/sh
# Hand the panel over to the kiosk renderer.
# The mtkfb display engine comes up frozen on the LK boot-logo buffer;
# resume/lcm kicks via debugfs are what actually reprogram it.
[ -d /sys/kernel/debug ] || mount -t debugfs none /sys/kernel/debug
echo resume > /sys/kernel/debug/mtkfb
echo "lcm:on" > /sys/kernel/debug/mtkfb
setprop ctl.stop surfaceflinger
setprop ctl.stop zygote
if [ -e /sys/class/leds/lcd-backlight/brightness ]; then
    echo 200 > /sys/class/leds/lcd-backlight/brightness
fi
# let the framework release /dev/graphics/fb0
sleep 3
# /data/local/tmp/fbclock (if present) overrides the ramdisk copy, so the
# renderer can be iterated with adb alone - no reflashing needed.
BIN=/sbin/fbclock
[ -x /data/local/tmp/fbclock ] && BIN=/data/local/tmp/fbclock
exec $BIN 90
"""


def main() -> None:
    if not BIN.exists():
        raise SystemExit(f"renderer not built yet: {BIN}")

    bootimg_tool.unpack_bootimg(str(SRC), str(UNP))
    entries = read_cpio((UNP / "ramdisk.cpio").read_bytes())
    by = {e.name: e for e in entries}
    assert "init.kiosked.rc" in by

    by["init.kiosked.rc"].data = RC.encode()

    bin_data = BIN.read_bytes()
    for name, data, mode in (
        ("sbin/fbclock", bin_data, 0o100750),
        ("sbin/kiosk-fb.sh", FB_SH.encode(), 0o100750),
    ):
        if name in by:
            by[name].data = data
            by[name].mode = mode
        else:
            entries.append(CpioEntry(name=name, mode=mode, data=data))

    cpio = write_cpio(entries)
    print(f"cpio: {len(cpio)} bytes, {len(entries)} entries, fbclock {len(bin_data)} bytes")

    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0, compresslevel=9) as gz:
        gz.write(cpio)
    gz_path = WORK / "ramdisk-fb.cpio.gz"
    gz_path.write_bytes(buf.getvalue())
    print(f"ramdisk gz: {len(buf.getvalue())} bytes")

    bootimg_tool.repack_bootimg(str(UNP), str(gz_path), str(DST))

    d = DST.read_bytes()
    assert len(d) <= 0x1000000, len(d)
    DST16.write_bytes(d + b"\x00" * (0x1000000 - len(d)))
    print(f"padded: {DST16} ({0x1000000} bytes)")

    img = unpack_bootimg(DST16.read_bytes())
    ve = {e.name: e for e in read_cpio(img.ramdisk_cpio)}
    assert ve["sbin/fbclock"].data == bin_data, "fbclock not stored intact"
    assert "start kiosked_boot" in ve["init.kiosked.rc"].data.decode()
    print("verified: fbclock intact, service present")
    print("usb stock:", "setprop sys.usb.config $persist.sys.usb.config"
          in ve["init.usb.rc"].data.decode())


if __name__ == "__main__":
    main()
