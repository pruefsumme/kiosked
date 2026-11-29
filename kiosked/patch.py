from pathlib import Path

from kiosked.bootimg import pack_bootimg, unpack_bootimg
from kiosked.cpio import CpioEntry, read_cpio, write_cpio

REPO_ROOT = Path(__file__).resolve().parent.parent

# Standard AOSP services disabled so the kernel idles at ~5 MB RAM
AOSP_SERVICES = {
    "zygote", "zygote_secondary", "surfaceflinger", "media", "bootanim",
    "servicemanager", "drm", "installd", "keystore", "flash_recovery",
}


def parse_conf(path: Path) -> dict[str, str]:
    conf: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        conf[k.strip()] = v.strip().strip('"').strip("'")
    return conf


def _disable_services(rc_text: str, names: set[str]) -> str:
    out: list[str] = []
    in_target = False
    has_disabled = False

    def flush() -> None:
        nonlocal in_target, has_disabled
        if in_target and not has_disabled:
            out.append("    disabled\n")
        in_target = False
        has_disabled = False

    for line in rc_text.splitlines(keepends=True):
        s = line.strip()
        if line and not line[0].isspace() and s and not s.startswith("#"):
            flush()
            if s.startswith("service "):
                parts = s.split()
                if len(parts) > 1 and parts[1] in names:
                    in_target = True
        elif in_target and s == "disabled":
            has_disabled = True
        out.append(line)
    flush()
    return "".join(out)


def _set_props(prop_text: str, overrides: dict[str, str]) -> str:
    seen: set[str] = set()
    out: list[str] = []
    for line in prop_text.splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, _ = line.split("=", 1)
            k = k.strip()
            if k in overrides:
                out.append(f"{k}={overrides[k]}")
                seen.add(k)
                continue
        out.append(line)
    for k, v in overrides.items():
        if k not in seen:
            out.append(f"{k}={v}")
    return "\n".join(out) + "\n"


def patch_boot_bytes(
    raw_boot: bytes,
    usb_config: str = "mtp,adb",
    extra_disable: set[str] | None = None,
) -> bytes:
    img = unpack_bootimg(raw_boot)
    entries = read_cpio(img.ramdisk_cpio)
    by_name = {e.name: e for e in entries}
    if "init.rc" not in by_name:
        raise ValueError("no init.rc in the ramdisk, so there is nowhere to hook kiosked "
                         "(system-as-root images are not supported)")

    disabled = AOSP_SERVICES | (extra_disable or set())

    if "default.prop" in by_name:
        txt = by_name["default.prop"].data.decode("latin1")
        by_name["default.prop"].data = _set_props(txt, {
            "ro.secure": "0",
            "ro.debuggable": "1",
            "ro.adb.secure": "0",
            "service.adb.root": "1",
            "persist.sys.usb.config": usb_config,
        }).encode("latin1")

    for name, entry in by_name.items():
        if "fstab" in name:
            ftxt = entry.data.decode("latin1")
            ftxt = ftxt.replace(",nosuid", "").replace(",nodev", "")
            entry.data = ftxt.encode("latin1")

    if "sbchk/sec_chk.sh" in by_name:
        by_name["sbchk/sec_chk.sh"].data = b"#!/system/bin/sh\nexit 0\n"

    # NOTE: do NOT patch init.usb.rc to force sys.usb.config here.
    # Verified on hardware (2026-11-29): rewriting the $persist.sys.usb.config
    # trigger made the mtp,adb rule fire before the USB gadget was ready; init
    # never re-fires a property trigger, so the gadget never came up and USB
    # was dead on cold boot. The stock rule plus an explicit
    # `setprop sys.usb.config mtp,adb` on `on boot` (init.kiosked.rc) is the
    # correct approach.

    rc_hook_bytes = (REPO_ROOT / "runtime" / "init.kiosked.rc").read_bytes().replace(b"\r\n", b"\n")
    if "init.kiosked.rc" in by_name:
        by_name["init.kiosked.rc"].data = rc_hook_bytes
    else:
        entries.append(CpioEntry(name="init.kiosked.rc", mode=0o100750, data=rc_hook_bytes))

    for name, entry in by_name.items():
        if name.endswith(".rc"):
            rc = entry.data.decode("latin1")
            rc = _disable_services(rc, disabled)
            if name == "init.rc":
                if "import /init.kiosked.rc" not in rc:
                    rc = "import /init.kiosked.rc\n" + rc
                permissive = "    write /sys/fs/selinux/enforce 0\n"
                if permissive not in rc:  # the input may already be a patched image
                    rc = rc.replace("on early-init\n", "on early-init\n" + permissive, 1)
            entry.data = rc.encode("latin1")

    img.ramdisk_cpio = write_cpio(entries)
    return pack_bootimg(img)
