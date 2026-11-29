import argparse
import json
from pathlib import Path
import re
import socket
import subprocess
import sys
import tarfile
import tempfile
import time

from kiosked.bootimg import unpack_bootimg
from kiosked.cpio import read_cpio
from kiosked.patch import REPO_ROOT, parse_conf, patch_boot_bytes


def cmd_inspect(args: argparse.Namespace) -> None:
    buf = Path(args.image).read_bytes()
    img = unpack_bootimg(buf)
    entries = read_cpio(img.ramdisk_cpio)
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
    patched = patch_boot_bytes(raw, usb_config=args.usb_config, extra_disable=extra)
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


def cmd_probe(args: argparse.Namespace) -> None:
    """Inspect a connected Android tablet over ADB and draft a device profile."""
    adb = args.adb
    model = _adb_out(adb, "shell", "getprop ro.product.model")
    brand = _adb_out(adb, "shell", "getprop ro.product.brand")
    soc = _adb_out(adb, "shell", "getprop ro.board.platform") or _adb_out(adb, "shell", "getprop ro.hardware")
    proc_ver = _adb_out(adb, "shell", "cat /proc/version")
    m_k = re.search(r"Linux version\s+(\S+)", proc_ver)
    kernel = m_k.group(1) if m_k else "unknown"
    abi = _adb_out(adb, "shell", "getprop ro.product.cpu.abi")
    arch = "aarch64" if "64" in abi else "armv7"

    fb_dev = _adb_out(adb, "shell", "[ -c /dev/graphics/fb0 ] && echo /dev/graphics/fb0 || echo /dev/fb0")
    backlight = next(
        (p for p in _adb_out(adb, "shell", "ls /sys/class/leds/*backlight*/brightness 2>/dev/null").splitlines() if p.startswith("/")),
        "",
    )
    bat_cap = next(
        (p for p in _adb_out(adb, "shell", "ls /sys/class/power_supply/*bat*/capacity 2>/dev/null").splitlines() if p.startswith("/")),
        "",
    )
    getevent = _adb_out(adb, "shell", "getevent -p")
    touch_dev, width, height = _detect_touch_dev(getevent)

    print(f"model:     {brand} {model}".strip())
    print(f"soc:       {soc} ({arch}, kernel {kernel})")
    print(f"fb:        {fb_dev} ({width}x{height})" if width else f"fb:        {fb_dev}")
    print(f"touch:     {touch_dev or '(not found)'}")
    print(f"backlight: {backlight or '(not found)'}")
    print(f"battery:   {bat_cap or '(not found)'}")

    if not args.out:
        return

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    name = f"{brand} {model}".strip() or out_dir.name
    conf_lines = [
        f'NAME="{name}"',
        f'SOC="{soc}"',
        f'ARCH="{arch}"',
        f'FB_DEV="{fb_dev}"',
        'FB_ROTATE="0"',
        f'TOUCH_DEV="{touch_dev}"',
        f'BACKLIGHT="{backlight}"',
        f'BAT_CAPACITY="{bat_cap}"',
    ]
    (out_dir / "device.conf").write_text("\n".join(conf_lines) + "\n", encoding="utf-8")

    w, h = (width, height) if (width and height) else (800, 600)
    host = {
        "format": "pocket-host/2",
        "id": out_dir.name,
        "platform": "linux",
        "form": "embedded",
        "cadences": [60],
        "display": {
            "logicalViewports": [[w, h]],
            "presentations": ["native"],
            "rasterDensity": 1,
            "animation": "composited",
        },
        "panel": {"primary": [w, h]},
        "capabilities": ["input.touch", "text.glyphs.baked"],
    }
    (out_dir / "pocket.host.json").write_text(json.dumps(host, indent=2) + "\n", encoding="utf-8")
    print(f"wrote draft profile to {out_dir}")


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
        {tz_env}mkdir -p /data
        mountpoint -q /data || mount -t ext4 /dev/block/mmcblk0p9 /data 2>/dev/null || true
        killall pocket-linux-kms kiosked-ui 2>/dev/null || true
        BIN=/usr/local/bin/kiosked-ui
        [ -x /data/local/tmp/pocket-linux-kms ] && BIN=/data/local/tmp/pocket-linux-kms
        cat /dev/zero > {fb_dev} 2>/dev/null  # the app draws 540 of the panel's 544 rows; clear stale ones
        export KIOSKED_DATA=/etc/kiosked/data
        pgrep -f /etc/kiosked/kioskd.sh >/dev/null || [ ! -x /etc/kiosked/kioskd.sh ] || nohup /etc/kiosked/kioskd.sh >/tmp/kioskd.log 2>&1 </dev/null &
        KIOSKED_ROTATE={fb_rotate} nohup "$BIN" --package /data/local/tmp/app.pkb --fb {fb_dev} {touch_flag} >/tmp/kiosked-ui.log 2>&1 </dev/null &
        sleep 1
        ps | grep -E 'kiosked-ui|pocket-linux-kms' | grep -v grep
        """,
    )
    print(out.strip())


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
    ui_bin = Path(args.ui_bin) if args.ui_bin else REPO_ROOT / "dist" / f"kiosked-ui-{dev_dir.name}"
    if not ui_bin.is_file():
        raise SystemExit(f"missing {ui_bin}; build it first: "
                         f"python runtime/pocketjs/build.py --device {args.device}")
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
    p_prb.add_argument("-o", "--out", help="directory to write draft device.conf and pocket.host.json")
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
    p_dep.add_argument("--ui-bin", help="kiosked-ui binary (default: dist/kiosked-ui-<device>)")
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

    args = ap.parse_args()
    if not (REPO_ROOT / "runtime").is_dir():
        raise SystemExit("kiosked runs from a clone of its repository: pip install -e .")
    args.func(args)
