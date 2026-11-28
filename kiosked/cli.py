import argparse
from pathlib import Path
import subprocess
import tarfile
import tempfile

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


def cmd_deploy(args: argparse.Namespace) -> None:
    adb = args.adb
    rootfs_tar = Path(args.rootfs).resolve()
    dev_dir = Path(args.device).resolve()
    runtime_dir = REPO_ROOT / "runtime"
    modules_dir = REPO_ROOT / "modules"

    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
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
        _adb(adb, "shell",
             f"rm -rf {remote} && mkdir -p {remote}/runtime {remote}/device {remote}/modules")
        _push(adb, rootfs_tar, f"{remote}/rootfs.tar.gz")
        _push(adb, stage / "ld-musl.so", f"{remote}/ld-musl.so")
        _push(adb, stage / "busybox", f"{remote}/busybox")
        runtime_files = _push_tree(adb, runtime_dir, f"{remote}/runtime")
        device_files = _push_tree(adb, dev_dir, f"{remote}/device")
        module_files = _push_tree(adb, modules_dir, f"{remote}/modules")

        if args.wpa_conf:
            _push(adb, Path(args.wpa_conf), f"{remote}/wpa_supplicant.conf")

        _push(adb, stage / "kiosked-install.sh", "/data/local/tmp/kiosked-install.sh")
        _require_nonempty(
            adb,
            f"{remote}/rootfs.tar.gz",
            f"{remote}/ld-musl.so",
            f"{remote}/busybox",
            "/data/local/tmp/kiosked-install.sh",
            *runtime_files,
            *device_files,
            *module_files,
        )
        _adb(adb, "shell", "chmod 755 /data/local/tmp/kiosked-install.sh && setprop debug.kiosked.install 1")
        print("triggered kiosked_install on device")


def main() -> None:
    ap = argparse.ArgumentParser(prog="kiosked", description="kiosked boot image & deployment toolkit")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_ins = sub.add_parser("inspect", help="inspect an android/mediatek boot.img")
    p_ins.add_argument("image", help="path to boot.img")
    p_ins.add_argument("-f", "--files", action="store_true", help="list ramdisk files")
    p_ins.set_defaults(func=cmd_inspect)

    p_pat = sub.add_parser("patch-boot", help="disable android userspace and inject kiosked boot hook")
    p_pat.add_argument("image", help="input stock boot.img")
    p_pat.add_argument("-o", "--output", required=True, help="output patched boot.img")
    p_pat.add_argument("-d", "--device", help="path to devices/<model> folder for vendor service overrides")
    p_pat.add_argument("--usb-config", default="mtp,adb", help="default sys.usb.config (default: mtp,adb)")
    p_pat.set_defaults(func=cmd_patch_boot)

    p_dep = sub.add_parser("deploy", help="push alpine rootfs + device profile over adb and start kiosked")
    p_dep.add_argument("--rootfs", required=True, help="path to alpine-minirootfs-*.tar.gz")
    p_dep.add_argument("--device", required=True, help="path to devices/<model> folder")
    p_dep.add_argument("--wpa-conf", help="optional wpa_supplicant.conf to preconfigure wifi")
    p_dep.add_argument("--adb", default="adb", help="path to adb binary")
    p_dep.set_defaults(func=cmd_deploy)

    args = ap.parse_args()
    args.func(args)
