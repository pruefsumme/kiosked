import argparse
from importlib import resources
import json
from pathlib import Path
import re
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import zoneinfo

from kiosked.bootimg import unpack_bootimg
from kiosked.cpio import read_cpio
from kiosked.patch import REPO_ROOT, parse_conf, patch_boot_bytes

LAYOUT = (960, 540)  # runtime/pocketjs/pocket.host.json; larger screens show it centred


def cmd_inspect(args: argparse.Namespace) -> None:
    buf = Path(args.image).read_bytes()
    try:
        img = unpack_bootimg(buf)
        entries = read_cpio(img.ramdisk_cpio)
    except ValueError as e:
        raise SystemExit(f"{args.image}: {e}")
    mtk_tag = (
        img.mtk_ramdisk_hdr[8:40].split(b"\x00", 1)[0].decode("latin1")
        if img.mtk_ramdisk_hdr
        else "none"
    )
    print(f"board:       {img.board or '(empty)'}")
    print(f"page_size:   {img.page_size}")
    print(f"kernel:      {len(img.kernel_raw)} bytes @ {img.kernel_addr:#010x}")
    print(f"ramdisk:     {len(img.ramdisk_cpio)} bytes unpacked @ {img.ramdisk_addr:#010x} (mtk={mtk_tag})")
    print(f"cmdline:     {img.cmdline or '(empty)'}")
    print(f"device tree: {len(img.dt_raw)} bytes")
    print(f"files:       {len(entries)}")
    if args.files:
        for e in entries:
            print(f"  {e.mode:06o} {len(e.data):8d}  {e.name}")


def cmd_patch_boot(args: argparse.Namespace) -> None:
    extra: set[str] = set()
    if args.device:
        conf = parse_conf(Path(args.device) / "device.conf")
        extra = set(conf.get("EXTRA_DISABLE", "").split())

    raw = Path(args.image).read_bytes()
    try:
        patched = patch_boot_bytes(raw, usb_config=args.usb_config, extra_disable=extra)
    except ValueError as e:
        raise SystemExit(f"{args.image}: {e}")
    out = Path(args.output)
    out.write_bytes(patched)
    print(f"wrote {out} ({len(patched)} bytes)")


def _adb(adb_bin: str, *cmd: str) -> None:
    subprocess.run([adb_bin, *cmd], check=True)


def _push(adb_bin: str, local: Path, remote: str) -> None:
    subprocess.run([adb_bin, "push", str(local), remote], check=True,
                   stdout=subprocess.DEVNULL)


def _remote_nonempty(adb_bin: str, remote: str) -> bool:
    r = subprocess.run(
        [adb_bin, "shell", f"[ -s '{remote}' ] && echo yes || echo no"],
        capture_output=True, text=True,
    )
    return "yes" in r.stdout


def _require_nonempty(adb_bin: str, *remotes: str) -> None:
    """Fail loudly if adb reported success but the device got 0-byte files.

    A reset/flaky adbd mid-push can leave empty files; installing from those
    produced a half-populated rootfs that later tripped the MTK watchdog.
    """
    missing = [r for r in remotes if not _remote_nonempty(adb_bin, r)]
    if missing:
        raise SystemExit("push verification failed (missing/empty on device):\n  "
                         + "\n  ".join(missing))


def _push_tree(adb_bin: str, local_dir: Path, remote_dir: str) -> list[str]:
    pushed: list[str] = []
    for path in sorted(local_dir.rglob("*")):
        rel = path.relative_to(local_dir).as_posix()
        remote = f"{remote_dir}/{rel}"
        if path.is_dir():
            subprocess.run([adb_bin, "shell", f"mkdir -p '{remote}'"], check=True)
        else:
            _push(adb_bin, path, remote)
            pushed.append(remote)
    return pushed


def _adb_out(adb_bin: str, *cmd: str) -> str:
    r = subprocess.run([adb_bin, *cmd], capture_output=True, text=True)
    return r.stdout.strip()


def _detect_touch_dev(getevent_out: str) -> tuple[str, int, int]:
    """Find the primary touchscreen evdev node and its X/Y max bounds."""
    dev = ""
    max_x, max_y = 0, 0
    for block in re.split(r"(?=add device \d+:)", getevent_out):
        if "INPUT_PROP_DIRECT" not in block:
            continue
        m_dev = re.search(r"add device \d+:\s*(\S+)", block)
        if not m_dev:
            continue
        dev = m_dev.group(1)
        m_x = re.search(r"(?:0035|0000)\s*:.*?max\s+(\d+)", block)
        m_y = re.search(r"(?:0036|0001)\s*:.*?max\s+(\d+)", block)
        if m_x and m_y:
            max_x, max_y = int(m_x.group(1)), int(m_y.group(1))
        break
    return dev, max_x, max_y


def _screen_size(adb: str) -> tuple[int, int] | None:
    """The panel's native size. `wm` needs Android running; the fb driver does not."""
    for cmd, pattern in (("wm size", r"Physical size:\s*(\d+)x(\d+)"),
                         ("cat /sys/class/graphics/fb0/modes", r":(\d+)x(\d+)")):
        m = re.search(pattern, _adb_out(adb, "shell", cmd))
        if m:
            return int(m[1]), int(m[2])
    return None


def _posix_tz(zone: str) -> str:
    """"Europe/Berlin" -> "CET-1CEST,...": the rule on the last line of a zone file."""
    if not re.fullmatch(r"[A-Za-z0-9_+-]+(/[A-Za-z0-9_+-]+)*", zone):
        return ""
    candidates = [Path(root) / zone for root in zoneinfo.TZPATH]
    try:  # Windows has no system zone files; the tzdata package does
        candidates.append(resources.files("tzdata").joinpath("zoneinfo", *zone.split("/")))
    except ModuleNotFoundError:
        pass
    for path in candidates:
        if path.is_file() and (data := path.read_bytes()).startswith(b"TZif"):
            return data.rstrip(b"\n").rsplit(b"\n", 1)[-1].decode("ascii")
    return ""


def _first_path(adb: str, pattern: str) -> str:
    out = _adb_out(adb, "shell", f"ls {pattern} 2>/dev/null")
    return next((p for p in out.splitlines() if p.startswith("/") and "No such file" not in p), "")


def cmd_probe(args: argparse.Namespace) -> None:
    """Inspect a connected Android tablet over ADB and draft a device profile."""
    adb = args.adb
    prop = lambda name: _adb_out(adb, "shell", f"getprop {name}")
    abi = prop("ro.product.cpu.abi")
    if not abi:
        raise SystemExit("no tablet answers over adb")
    if "armeabi-v7a" not in re.split(r"[ ,]+", f"{abi} {prop('ro.product.cpu.abilist32')}"):
        raise SystemExit(f"unsupported CPU '{abi}': kiosked needs 32-bit ARMv7 (armeabi-v7a)")

    out_dir = Path(args.out) if args.out else None
    if out_dir and (out_dir / "device.conf").exists() and not args.force:
        raise SystemExit(f"{out_dir} already has a profile; pass --force to overwrite it")

    model = f"{prop('ro.product.brand')} {prop('ro.product.model')}".strip()
    soc = prop("ro.board.platform") or prop("ro.hardware")
    m_k = re.search(r"Linux version\s+(\S+)", _adb_out(adb, "shell", "cat /proc/version"))
    fb_dev = _adb_out(adb, "shell", "[ -c /dev/graphics/fb0 ] && echo /dev/graphics/fb0 || echo /dev/fb0")
    backlight = (_first_path(adb, "/sys/class/leds/*backlight*/brightness")
                 or _first_path(adb, "/sys/class/backlight/*/brightness"))
    bat_cap = _first_path(adb, "/sys/class/power_supply/*bat*/capacity")
    call_state = _first_path(adb, "/sys/devices/platform/battery/Charging_CallState")
    touch_dev = _detect_touch_dev(_adb_out(adb, "shell", "getevent -p"))[0]
    size = tuple(int(n) for n in args.size.lower().split("x")) if args.size else _screen_size(adb)
    zone = args.tz or prop("persist.sys.timezone")
    tz = _posix_tz(zone)

    print(f"model:     {model}")
    print(f"soc:       {soc} ({abi}, kernel {m_k[1] if m_k else 'unknown'})")
    print(f"screen:    {'x'.join(map(str, size)) if size else '(not found)'} native, {fb_dev}")
    print(f"touch:     {touch_dev or '(not found)'}")
    print(f"backlight: {backlight or '(not found)'}")
    print(f"battery:   {bat_cap or '(not found)'}")
    print(f"time zone: {zone or '(not found)'}")

    if not out_dir:
        return
    if not size:
        raise SystemExit("could not read the screen size; pass --size WIDTHxHEIGHT (native, e.g. 800x1280)")

    # The kiosk is landscape: turn a portrait panel on its side.
    rotate = args.rotate if args.rotate is not None else (90 if size[1] > size[0] else 0)
    width, height = size[::-1] if rotate in (90, 270) else size

    # device.conf is sourced by a root shell, so device-reported strings lose shell metacharacters.
    clean = lambda value: re.sub(r'["$`\\\r\n]', "", value)
    conf = {"NAME": model or out_dir.name, "SOC": soc, "ARCH": "armv7", "FB_DEV": fb_dev,
            "FB_ROTATE": str(rotate), "TOUCH_DEV": touch_dev, "BACKLIGHT": backlight,
            "BAT_CAPACITY": bat_cap, "TZ": tz}
    lines = [f'{key}="{clean(value)}"' for key, value in conf.items()]
    lines += ["# Writing 1 to this file must pause charging and 0 resume it. Without it the",
              "# battery stays at 100 %, which swells old cells on a wall panel.",
              f'# BAT_CHARGE_PAUSE="{call_state or "/sys/..."}"']
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "device.conf").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"\nwrote {out_dir} ({width}x{height}, rotation {rotate})\nCheck before installing:")
    if rotate:
        print(f"  - picture upside down? set FB_ROTATE=\"{(rotate + 180) % 360}\" in device.conf")
    if width < LAYOUT[0] or height < LAYOUT[1]:
        print(f"  - the shell needs at least {LAYOUT[0]}x{LAYOUT[1]}; this screen is too small for it")
    elif (width, height) != LAYOUT:
        print(f"  - the {LAYOUT[0]}x{LAYOUT[1]} shell will sit centred with a black border")
    if not touch_dev:
        print("  - no touchscreen found: set TOUCH_DEV")
    if not tz:
        print("  - no time zone: the clock will show UTC (probe again with --tz Area/City)")
    hint = f" This looks like a MediaTek: try the commented {call_state} and watch that charging pauses." if call_state else ""
    print(f"  - battery charge limiting is OFF until you set BAT_CHARGE_PAUSE.{hint}")
    print("  - if Wi-Fi or the screen stay off after installing, add wifi.sh or display.sh")


def _run_chroot_shell(adb: str, script: str) -> str:
    """Run a short root command inside the Alpine chroot via adb forward tcp:2323."""
    _adb(adb, "forward", "tcp:2323", "tcp:2323")
    with socket.create_connection(("127.0.0.1", 2323), timeout=5) as sock:
        sock.settimeout(8)
        sock.sendall((script.rstrip() + "\nexit\n").encode("utf-8"))
        chunks: list[bytes] = []
        try:
            while data := sock.recv(4096):
                chunks.append(data)
        except TimeoutError:
            pass
    return b"".join(chunks).decode("utf-8", "replace")


def _write_theme_index(view_dir: Path) -> None:
    """List the theme folders present, so installing a theme is just adding its folder."""
    themes = view_dir / "themes"
    if not themes.is_dir():
        return
    ids = sorted(
        (p.name for p in themes.iterdir() if (p / "index.tsx").is_file() and (p / "fonts.ts").is_file()),
        key=lambda name: (name != "daylight", name),  # the first is the default
    )

    def imports(file: str) -> str:
        return "".join(f"import t{i} from {json.dumps(f'./{n}/{file}')};\n" for i, n in enumerate(ids))

    head = "// Generated by kiosked from the folders here. Do not edit.\n"
    listed = ", ".join(f"t{i}" for i in range(len(ids)))
    keyed = ", ".join(f"{json.dumps(n)}: t{i}" for i, n in enumerate(ids))
    (themes / "index.ts").write_text(
        f"{head}{imports('index.tsx')}\nexport const THEMES = [{listed}];\n", encoding="utf-8")
    (themes / "fonts.ts").write_text(
        f"{head}{imports('fonts.ts')}\nexport const THEME_FONTS = {{ {keyed} }};\n", encoding="utf-8")


def _compile_view(view_dir: Path, bun: str) -> Path:
    config = view_dir / "pocket.host.config.ts"
    if not config.is_file():
        raise SystemExit(f"missing {config}")
    _write_theme_index(view_dir)

    # Reuse the cached PocketJS toolchain from runtime/pocketjs/build.py.
    sys.path.insert(0, str(REPO_ROOT / "runtime" / "pocketjs"))
    from build import ensure_pocketjs  # type: ignore

    pjs = ensure_pocketjs(bun)
    out_pkb = REPO_ROOT / "dist" / f"{view_dir.name}.pkb"
    out_pkb.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [bun, "tools/pocket.ts", "compile", "--config", str(config), "--output", str(out_pkb)],
        cwd=pjs,
        check=True,
    )
    return out_pkb


def cmd_dev(args: argparse.Namespace) -> None:
    """Compile a PocketJS view locally and push + restart it on the tablet."""
    out_pkb = _compile_view(Path(args.view).resolve(), args.bun)

    conf = parse_conf(Path(args.device) / "device.conf") if args.device else {}
    fb_dev = conf.get("FB_DEV", "/dev/graphics/fb0")
    fb_rotate = conf.get("FB_ROTATE", "0")
    touch_dev = conf.get("TOUCH_DEV", "")
    touch_flag = f"--input {touch_dev}" if touch_dev else ""

    if args.ssh:
        subprocess.run(["scp", str(out_pkb), f"{args.ssh}:/etc/kiosked/app.pkb"], check=True)
        subprocess.run(["ssh", args.ssh, "killall kiosked-ui 2>/dev/null || true"], check=True)
        print(f"deployed {out_pkb.name} to {args.ssh}")
        return

    adb = args.adb
    _push(adb, out_pkb, "/data/local/tmp/app.pkb")
    tz = conf.get("TZ", "")
    tz_env = f"export TZ='{tz}'\n        " if tz else ""
    out = _run_chroot_shell(
        adb,
        f"""
        {tz_env}A=/proc/1/root/data/local/tmp  # Android's files, seen from the chroot without mounting
        killall pocket-linux-kms kiosked-ui 2>/dev/null || true
        BIN=/usr/local/bin/kiosked-ui
        [ -x $A/pocket-linux-kms ] && BIN=$A/pocket-linux-kms
        cat /dev/zero > {fb_dev} 2>/dev/null  # the app may not cover every row; clear stale ones
        export KIOSKED_DATA=/etc/kiosked/data
        pgrep -f /etc/kiosked/kioskd.sh >/dev/null || [ ! -x /etc/kiosked/kioskd.sh ] || nohup /etc/kiosked/kioskd.sh >/tmp/kioskd.log 2>&1 </dev/null &
        KIOSKED_ROTATE={fb_rotate} nohup "$BIN" --package $A/app.pkb --fb {fb_dev} {touch_flag} >/tmp/kiosked-ui.log 2>&1 </dev/null &
        sleep 1
        ps | grep -E 'kiosked-ui|pocket-linux-kms' | grep -v grep
        """,
    )
    print(out.strip())


# Runs inside Alpine; prints key=value for whatever is up.
STATUS_SCRIPT = r"""
[ -f /etc/kiosked/device.conf ] && . /etc/kiosked/device.conf
echo linux=running
pgrep -f /etc/kiosked/kioskd.sh >/dev/null && echo kioskd=running
pgrep -f 'kiosked-ui|pocket-linux-kms' >/dev/null && echo shell=running
pgrep -f /usr/sbin/sshd >/dev/null && echo ssh=running
echo "wifi=$(wpa_cli -i wlan0 status 2>/dev/null | sed -n 's/^wpa_state=//p')"
echo "ip=$(ip -4 addr show wlan0 2>/dev/null | sed -n 's/.*inet \([0-9.]*\).*/\1/p')"
[ -n "$BAT_CHARGE_PAUSE" ] && [ -w "$BAT_CHARGE_PAUSE" ] && echo battery_limit=on
"""


def cmd_status(args: argparse.Namespace) -> None:
    """Say what is running on a connected tablet. Exits 1 if kiosked is not fully up."""
    sh = lambda command: _adb_out(args.adb, "shell", command)
    if sh("echo ok") != "ok":
        raise SystemExit("no tablet answers over adb")
    service = sh("getprop init.svc.kiosked_boot")
    safe = sh("[ -e /data/local/tmp/kiosked-safe ] && echo yes") == "yes"
    try:
        report = _run_chroot_shell(args.adb, STATUS_SCRIPT)
    except OSError:
        report = ""
    up = dict(line.strip().split("=", 1) for line in report.splitlines() if "=" in line)

    wifi = " ".join(v for v in (up.get("wifi"), up.get("ip")) if v) or "down"
    for label, value in (
        ("boot service", service or "never started (is the patched boot image flashed?)"),
        ("safe mode", "ON: delete /data/local/tmp/kiosked-safe and power-cycle" if safe else "off"),
        ("linux", up.get("linux", "not reachable")),
        ("kioskd", up.get("kioskd", "not running")),
        ("shell", up.get("shell", "not running")),
        ("ssh", up.get("ssh", "not running")),
        ("wi-fi", wifi),
        ("battery limit", up.get("battery_limit", "OFF")),
    ):
        print(f"{label + ':':15}{value}")

    if not all(up.get(key) == "running" for key in ("linux", "kioskd", "shell")):
        log = sh("cat /data/kiosked/boot.log 2>/dev/null").splitlines()[-15:]
        print("\nend of /data/kiosked/boot.log:\n  " + "\n  ".join(log or ["(empty)"]))
        raise SystemExit(1)


INSTALL_LOG = "/data/local/tmp/kiosked-install.log"


def _wait_for_install(adb: str, timeout: int = 180) -> None:
    """setprop succeeds even if nothing listens, so follow the installer's log."""
    for waited in range(timeout):
        log = _adb_out(adb, "shell", f"cat {INSTALL_LOG} 2>/dev/null")
        if "[install] done" in log:
            return
        if "aborting" in log:
            raise SystemExit(f"install failed:\n{log}")
        if not log and waited >= 15:
            raise SystemExit("the installer never started: is the tablet running a boot image "
                             "from this version's patch-boot? Patch and flash it again.")
        time.sleep(1)
    raise SystemExit(f"install did not finish in {timeout} s:\n{log}")


def _check_public_key(path: Path) -> None:
    """Refuse anything but public keys, so a private key never lands on the tablet."""
    lines = [l.strip() for l in path.read_text(encoding="utf-8", errors="replace").splitlines()]
    keys = [l for l in lines if l and not l.startswith("#")]
    if not keys or not all(l.startswith(("ssh-", "ecdsa-", "sk-")) for l in keys):
        raise SystemExit(f"{path} is not a public key (pass the .pub file)")


def _add_packages(rootfs: Path, out: Path) -> None:
    """Add Wi-Fi and SSH here: a fresh tablet has no network to fetch them with.

    apk verifies the packages with the keys in the rootfs. --no-scripts means no
    ARM code runs; the sshd user already exists in Alpine's base files.
    """
    script = ("set -e; mkdir /r; tar -xzf - -C /r; "
              "apk --root /r --no-scripts --no-cache add openssh wpa_supplicant >&2; "
              "tar -czf - -C /r .")
    with rootfs.open("rb") as src, out.open("wb") as dst:
        subprocess.run(["docker", "run", "-i", "--rm", "alpine:3.21", "sh", "-c", script],
                       stdin=src, stdout=dst, check=True)


def cmd_deploy(args: argparse.Namespace) -> None:
    adb = args.adb
    dev_dir = Path(args.device).resolve()
    runtime_dir = REPO_ROOT / "runtime"
    ui_bin = Path(args.ui_bin) if args.ui_bin else REPO_ROOT / "dist" / "kiosked-ui"
    if not ui_bin.is_file():
        raise SystemExit(f"missing {ui_bin}; build it first: python runtime/pocketjs/build.py")
    if args.ssh_key:
        _check_public_key(Path(args.ssh_key))
    bundle = Path(args.bundle) if args.bundle else _compile_view(REPO_ROOT / "views" / "shell", args.bun)

    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        rootfs_tar = stage / "rootfs.tar.gz"
        _add_packages(Path(args.rootfs), rootfs_tar)
        # Pull musl + busybox out of the Alpine tarball so Android doesn't need tar installed
        with tarfile.open(rootfs_tar, "r:gz") as tf:
            for member in tf.getmembers():
                norm = member.name.lstrip("./")
                if norm.startswith("lib/ld-musl-") and member.isfile():
                    (stage / "ld-musl.so").write_bytes(tf.extractfile(member).read())
                elif norm == "bin/busybox" and member.isfile():
                    (stage / "busybox").write_bytes(tf.extractfile(member).read())

        install_lf = (runtime_dir / "install.sh").read_bytes().replace(b"\r\n", b"\n")
        (stage / "kiosked-install.sh").write_bytes(install_lf)

        remote = "/data/local/tmp/kiosked-stage"
        _adb(adb, "shell", f"rm -rf {remote} && mkdir -p {remote}/runtime {remote}/device")
        _push(adb, rootfs_tar, f"{remote}/rootfs.tar.gz")
        _push(adb, stage / "ld-musl.so", f"{remote}/ld-musl.so")
        _push(adb, stage / "busybox", f"{remote}/busybox")
        runtime_files = _push_tree(adb, runtime_dir, f"{remote}/runtime")
        device_files = _push_tree(adb, dev_dir, f"{remote}/device")

        extra_verify: list[str] = []
        if args.wpa_conf:
            _push(adb, Path(args.wpa_conf), f"{remote}/wpa_supplicant.conf")
            extra_verify.append(f"{remote}/wpa_supplicant.conf")
        if args.ssh_key:
            _push(adb, Path(args.ssh_key), f"{remote}/authorized_keys")
            extra_verify.append(f"{remote}/authorized_keys")
        _push(adb, ui_bin, f"{remote}/kiosked-ui")
        _push(adb, bundle, f"{remote}/app.pkb")
        extra_verify += [f"{remote}/kiosked-ui", f"{remote}/app.pkb"]

        _push(adb, stage / "kiosked-install.sh", "/data/local/tmp/kiosked-install.sh")
        _require_nonempty(
            adb,
            f"{remote}/rootfs.tar.gz",
            f"{remote}/ld-musl.so",
            f"{remote}/busybox",
            "/data/local/tmp/kiosked-install.sh",
            *runtime_files,
            *device_files,
            *extra_verify,
        )
        _adb(adb, "shell", f"rm -f {INSTALL_LOG}; chmod 755 /data/local/tmp/kiosked-install.sh "
                           "&& setprop debug.kiosked.install 1")
        _wait_for_install(adb)
        print("installed; kiosked is starting")


def main() -> None:
    ap = argparse.ArgumentParser(prog="kiosked", description="kiosked boot image & deployment toolkit")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_ins = sub.add_parser("inspect", help="inspect an android/mediatek boot.img")
    p_ins.add_argument("image", help="path to boot.img")
    p_ins.add_argument("-f", "--files", action="store_true", help="list ramdisk files")
    p_ins.set_defaults(func=cmd_inspect)

    p_prb = sub.add_parser("probe", help="inspect a connected tablet over adb and draft a device profile")
    p_prb.add_argument("-o", "--out", help="directory to write a draft device.conf into")
    p_prb.add_argument("--rotate", type=int, choices=(0, 90, 180, 270), help="override the guessed rotation")
    p_prb.add_argument("--size", help="native screen size WIDTHxHEIGHT, if it cannot be read")
    p_prb.add_argument("--tz", help="time zone such as Europe/Berlin (default: the tablet's)")
    p_prb.add_argument("--force", action="store_true", help="overwrite an existing profile")
    p_prb.add_argument("--adb", default="adb", help="path to adb binary")
    p_prb.set_defaults(func=cmd_probe)

    p_pat = sub.add_parser("patch-boot", help="disable android userspace and inject kiosked boot hook")
    p_pat.add_argument("image", help="input stock boot.img")
    p_pat.add_argument("-o", "--output", required=True, help="output patched boot.img")
    p_pat.add_argument("-d", "--device", help="path to devices/<model> folder for vendor service overrides")
    p_pat.add_argument("--usb-config", default="mtp,adb", help="default sys.usb.config (default: mtp,adb)")
    p_pat.set_defaults(func=cmd_patch_boot)

    p_dep = sub.add_parser("deploy", help="push alpine rootfs + device profile over adb and start kiosked")
    p_dep.add_argument("--rootfs", required=True, help="path to alpine-minirootfs-*.tar.gz")
    p_dep.add_argument("--device", required=True, help="path to devices/<model> folder")
    p_dep.add_argument("--ui-bin", help="kiosked-ui binary (default: dist/kiosked-ui)")
    p_dep.add_argument("--bundle", help="compiled .pkb to install (default: build views/shell)")
    p_dep.add_argument("--ssh-key", help="public key file allowed to log in as root over ssh")
    p_dep.add_argument("--bun", default="bun", help="path to bun binary")
    p_dep.add_argument("--wpa-conf", help="optional wpa_supplicant.conf to preconfigure wifi")
    p_dep.add_argument("--adb", default="adb", help="path to adb binary")
    p_dep.set_defaults(func=cmd_deploy)

    p_dev = sub.add_parser("dev", help="compile a PocketJS view and push it live to the tablet")
    p_dev.add_argument("view", help="path to views/<name> folder")
    p_dev.add_argument("-d", "--device", help="path to devices/<model> folder")
    p_dev.add_argument("--ssh", help="deploy over ssh (e.g. root@192.168.1.50) instead of adb")
    p_dev.add_argument("--bun", default="bun", help="path to bun binary")
    p_dev.add_argument("--adb", default="adb", help="path to adb binary")
    p_dev.set_defaults(func=cmd_dev)

    p_st = sub.add_parser("status", help="show what is running on a connected tablet")
    p_st.add_argument("--adb", default="adb", help="path to adb binary")
    p_st.set_defaults(func=cmd_status)

    args = ap.parse_args()
    if not (REPO_ROOT / "runtime").is_dir():
        raise SystemExit("kiosked runs from a clone of its repository: pip install -e .")
    args.func(args)
