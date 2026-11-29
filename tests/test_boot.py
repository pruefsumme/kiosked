"""Boot, install, Wi-Fi and deploy checks that need no tablet: python -m unittest discover tests"""
import gzip
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import unittest
from unittest import mock

from kiosked import cli
from kiosked.bootimg import unpack_bootimg
from kiosked.cpio import CpioEntry, read_cpio, write_cpio
from kiosked.patch import REPO_ROOT, patch_boot_bytes

# Stands in for "ld-musl busybox <applet>" by running the host's tool.
BUSYBOX = '#!/bin/sh\nshift\nexec "$@"\n'
CAN_UNSHARE = subprocess.run(["unshare", "-rm", "true"], capture_output=True).returncode == 0


def script(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)


class InitRc(unittest.TestCase):
    def test_patched_image_autostarts_and_can_install(self):
        ramdisk = gzip.compress(write_cpio([CpioEntry("init.rc", 0o100750, data=b"on early-init\n")]))
        header = bytearray(2048)
        header[:8] = b"ANDROID!"
        struct.pack_into("<10I", header, 8, 1, 0, len(ramdisk), 0, 0, 0, 0, 2048, 0, 0)
        boot = bytes(header) + b"K".ljust(2048, b"\0") + ramdisk.ljust(2048, b"\0")
        files = {e.name: e.data for e in read_cpio(unpack_bootimg(patch_boot_bytes(boot)).ramdisk_cpio)}
        rc = files["init.kiosked.rc"].decode()
        services = {b.split()[0]: b for b in rc.split("\nservice ")[1:]}

        self.assertEqual(set(services), {"kiosked_boot", "kiosked_install"})
        self.assertIn("class core", services["kiosked_boot"])
        self.assertNotIn("disabled", services["kiosked_boot"])
        self.assertIn("disabled", services["kiosked_install"])
        self.assertIn("on property:debug.kiosked.install=1", rc)
        self.assertTrue(all(len(name) <= 16 for name in services))  # Android init's limit


@unittest.skipUnless(CAN_UNSHARE, "needs unprivileged user namespaces")
class Install(unittest.TestCase):
    """Runs install.sh in a private mount namespace with userdata mounted inside the old rootfs."""

    def setUp(self):
        self.tmp = tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        self.stage, self.dest, self.userdata = tmp / "stage", tmp / "dest", tmp / "userdata"
        stage = self.stage
        script(stage / "ld-musl.so", BUSYBOX)
        script(stage / "busybox", "x")
        script(tmp / "tree/bin/busybox", "new")
        script(tmp / "tree/etc/ssh/sshd_config", "stock")
        self.pack_rootfs()
        shutil.copytree(REPO_ROOT / "runtime", stage / "runtime",
                        ignore=shutil.ignore_patterns("pocketjs", "fbui", "__pycache__"))
        shutil.copytree(REPO_ROOT / "devices/alcatel-i213", stage / "device")
        script(tmp / "bin/setprop", "#!/bin/sh\n")
        script(tmp / "bin/chown", "#!/bin/sh\n")  # only uid 0 exists in the namespace
        (self.userdata / "precious").mkdir(parents=True)
        (self.dest / "rootfs/data").mkdir(parents=True)

        text = (REPO_ROOT / "runtime/install.sh").read_text()
        for var, value in (("STAGE", stage), ("DEST", self.dest), ("LOG", tmp / "log")):
            text = re.sub(rf"(?m)^{var}=.*$", f"{var}={value}", text)
        script(tmp / "install.sh", text)

    def pack_rootfs(self):
        subprocess.run(["tar", "-czf", self.stage / "rootfs.tar.gz", "-C", self.tmp / "tree", "."], check=True)

    def install(self) -> str:
        subprocess.run(
            ["unshare", "-rm", "sh", "-c",
             f"mount --bind {self.userdata} {self.dest}/rootfs/data 2>/dev/null; "
             f"PATH={self.tmp}/bin:$PATH sh {self.tmp}/install.sh"],
            capture_output=True,
        )
        self.assertTrue((self.userdata / "precious").is_dir(), "userdata was deleted")
        log = self.tmp / "log"
        return log.read_text() if log.exists() else ""

    def add_user_files(self):
        root = self.dest / "rootfs"
        for name, text in (("etc/wpa_supplicant/wpa_supplicant.conf", "network"), ("etc/ssh/sshd_config", "mine"),
                           ("root/.ssh/authorized_keys", "ssh-ed25519 OLD"),  # no final newline
                           ("etc/kiosked/data/settings.json", "{}")):
            script(root / name, text)

    def read(self, name: str) -> str:
        return (self.dest / "rootfs" / name).read_text()

    def test_reinstall_keeps_userdata_and_user_files(self):
        self.add_user_files()
        script(self.stage / "authorized_keys", "ssh-ed25519 NEW\r\nssh-ed25519 OLD\n")
        self.assertIn("[install] done", self.install())
        self.assertTrue((self.dest / "display.sh").is_file())
        self.assertEqual(self.read("bin/busybox"), "new")
        self.assertEqual(self.read("etc/wpa_supplicant/wpa_supplicant.conf"), "network")
        self.assertEqual(self.read("etc/ssh/sshd_config"), "mine")
        self.assertEqual(self.read("etc/kiosked/data/settings.json"), "{}")
        self.assertEqual(self.read("root/.ssh/authorized_keys"), "ssh-ed25519 OLD\nssh-ed25519 NEW\n")
        self.assertFalse((self.dest / "keep.tar").exists())

    def test_interrupted_install_does_not_lose_user_files(self):
        self.add_user_files()
        (self.tmp / "tree/bin/busybox").write_text("")  # extraction check fails
        self.pack_rootfs()
        self.assertIn("aborting", self.install())
        self.assertTrue((self.dest / "keep.tar").exists())

        (self.tmp / "tree/bin/busybox").write_text("new")
        self.pack_rootfs()
        self.assertIn("[install] done", self.install())
        self.assertEqual(self.read("etc/ssh/sshd_config"), "mine")
        self.assertEqual(self.read("etc/wpa_supplicant/wpa_supplicant.conf"), "network")

    def test_aborts_if_a_mount_stays(self):
        script(self.tmp / "bin/umount", "#!/bin/sh\nexit 1\n")
        log = self.install()
        self.assertIn("aborting", log)
        self.assertNotIn("[install] done", log)


class Wifi(unittest.TestCase):
    """kioskd must not save a network until it has connected."""

    def connect(self, state: str) -> list[str]:
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        script(tmp / "bin/wpa_cli", f'''#!/bin/sh
shift 2
echo "$*" >> {tmp}/calls
case $1 in
add_network) echo 1 ;;
status) printf 'id=1\\nwpa_state={state}\\n' ;;
esac
''')
        script(tmp / "bin/wpa_passphrase", f"#!/bin/sh\necho '  psk={'a' * 64}'\n")
        script(tmp / "bin/sleep", "#!/bin/sh\n")
        script(tmp / "bin/ip", "#!/bin/sh\n")
        functions = (REPO_ROOT / "runtime/kioskd.sh").read_text().split("\napplied=\n")[0]
        script(tmp / "kioskd.sh", functions + "\nconnect Home password123\n")
        subprocess.run(["sh", tmp / "kioskd.sh"], capture_output=True,
                       env={"PATH": f"{tmp}/bin:/usr/bin:/bin", "KIOSKED_DATA": str(tmp / "data")})
        return (tmp / "calls").read_text().splitlines()

    def test_saved_after_it_connects(self):
        calls = self.connect("COMPLETED")
        self.assertLess(calls.index("enable_network all"), calls.index("save_config"))
        self.assertNotIn("reconfigure", calls)

    def test_wrong_password_is_not_saved(self):
        calls = self.connect("4WAY_HANDSHAKE")
        self.assertNotIn("save_config", calls)
        self.assertEqual(calls[-2:], ["reconfigure", "enable_network all"])


class Inputs(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_only_public_keys_are_pushed(self):
        key = self.tmp / "k"
        key.write_text("# laptop\nssh-ed25519 AAAA me\n")
        cli._check_public_key(key)
        for bad in ("", "-----BEGIN OPENSSH PRIVATE KEY-----\nabc\n"):
            key.write_text(bad)
            with self.assertRaises(SystemExit):
                cli._check_public_key(key)

    def test_theme_index_follows_the_folders(self):
        for name in ("alpha", "daylight", "half-copied"):
            script(self.tmp / "themes" / name / "index.tsx", "")
            if name != "half-copied":
                script(self.tmp / "themes" / name / "fonts.ts", "")
        cli._write_theme_index(self.tmp)
        index = (self.tmp / "themes/index.ts").read_text()
        self.assertIn('import t0 from "./daylight/index.tsx";', index)
        self.assertIn('import t1 from "./alpha/index.tsx";', index)
        self.assertNotIn("half-copied", index)
        self.assertIn('{ "daylight": t0, "alpha": t1 }', (self.tmp / "themes/fonts.ts").read_text())


class BootLoopGuard(unittest.TestCase):
    def test_fourth_quick_start_is_skipped_then_retried(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        script(tmp / "rootfs/lib/ld-musl-armhf.so.1",
               '#!/bin/sh\nshift\ncase $1 in\nchroot) echo STARTED; exit 0 ;;\n'
               'mount|mountpoint|sync) exit 0 ;;\nesac\nexec "$@"\n')
        script(tmp / "rootfs/bin/busybox", "x")
        script(tmp / "bin/sleep", '#!/bin/sh\n[ "$1" != 120 ]\n')  # never reaches "healthy"
        text = (REPO_ROOT / "runtime/boot.sh").read_text().replace("BASE=/data/kiosked", f"BASE={tmp}")
        script(tmp / "boot.sh", text)
        started = []
        for _ in range(5):
            subprocess.run(["sh", tmp / "boot.sh"], env={"PATH": f"{tmp}/bin:/usr/bin:/bin"}, check=True)
            started.append("STARTED" in (tmp / "boot.log").read_text())
        self.assertEqual(started, [True, True, True, False, True])


@mock.patch("time.sleep")
class WaitForInstall(unittest.TestCase):
    def test_outcomes(self, _sleep):
        with mock.patch.object(cli, "_adb_out", return_value="[install] start\n[install] done"):
            cli._wait_for_install("adb")
        for log, message in (("", "never started"), ("[install] x; aborting", "install failed"),
                             ("[install] start", "did not finish")):
            with mock.patch.object(cli, "_adb_out", return_value=log):
                with self.assertRaisesRegex(SystemExit, message):
                    cli._wait_for_install("adb", timeout=20)


if __name__ == "__main__":
    unittest.main()
