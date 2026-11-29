#!/usr/bin/env python3
"""Build a static Linux framebuffer PocketJS runtime for a device profile.

Requirements on the host machine:
  - git
  - bun (for exporting the device's pocket_profile.rs)
  - docker (runs messense/cargo-zigbuild so cross-compiling works on Windows,
    macOS, and Linux without installing local ARM toolchains)
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
CACHE_DIR = REPO_ROOT / ".cache"
POCKETJS_DIR = CACHE_DIR / "pocketjs"
POCKETJS_REPO = "https://github.com/pocket-nexus/pocketjs.git"
ZIGBUILD_IMAGE = "messense/cargo-zigbuild:latest"

ARCH_TARGETS = {
    "armv7": "armv7-unknown-linux-musleabihf",
    "aarch64": "aarch64-unknown-linux-musl",
}


def run(cmd: list[str], cwd: Path | None = None) -> None:
    print(f"+ {' '.join(cmd)}")
    subprocess.run(cmd, cwd=cwd, check=True)


def ensure_pocketjs(bun: str) -> Path:
    """Clone the pinned PocketJS commit into .cache/pocketjs and apply patches."""
    pin = (HERE / "VERSION").read_text(encoding="utf-8").strip()

    if not (POCKETJS_DIR / ".git").exists():
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        run(["git", "clone", "--depth", "1", POCKETJS_REPO, str(POCKETJS_DIR)])
        run(["git", "fetch", "--depth", "1", "origin", pin], cwd=POCKETJS_DIR)
        run(["git", "checkout", pin], cwd=POCKETJS_DIR)

    # Apply every patch idempotently (skip those already applied), in name order.
    for patch in sorted((HERE / "patches").glob("*.patch")):
        check = subprocess.run(
            ["git", "apply", "--reverse", "--check", str(patch)],
            cwd=POCKETJS_DIR,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if check.returncode != 0:
            run(["git", "apply", str(patch)], cwd=POCKETJS_DIR)

    if not (POCKETJS_DIR / "node_modules").exists():
        run([bun, "install"], cwd=POCKETJS_DIR)

    # Views live outside PocketJS and resolve solid-js etc. from the repo root.
    link = REPO_ROOT / "node_modules"
    if not link.is_symlink() and not link.exists():
        try:
            link.symlink_to(Path(".cache/pocketjs/node_modules"), target_is_directory=True)
        except OSError:  # Windows without developer mode: a junction needs no rights
            import _winapi

            _winapi.CreateJunction(str(POCKETJS_DIR / "node_modules"), str(link))

    return POCKETJS_DIR


def build_runtime(device_dir: Path, arch: str, bun: str, out_path: Path) -> Path:
    target = ARCH_TARGETS.get(arch)
    if not target:
        raise SystemExit(f"unsupported arch '{arch}' (choose from: {', '.join(ARCH_TARGETS)})")

    host_json = device_dir / "pocket.host.json"
    if not host_json.is_file():
        raise SystemExit(f"missing {host_json}")

    pjs = ensure_pocketjs(bun)

    # Copy the device's host contract into PocketJS's linux-kms program and export pocket_profile.rs.
    shutil.copyfile(host_json, pjs / "programs" / "linux-kms" / "pocket.host.json")
    profile_dir = CACHE_DIR / "profile" / device_dir.name
    profile_dir.mkdir(parents=True, exist_ok=True)
    run(
        [
            bun,
            "tools/pocket.ts",
            "host",
            "export",
            "--config",
            "programs/linux-kms/pocket.host.config.ts",
            "--out",
            str(profile_dir),
        ],
        cwd=pjs,
    )

    # Cross-compile inside Docker using cached Cargo/Rustup volumes.
    cargo_cmd = (
        f"rustup target add {target} && "
        f"cargo zigbuild -p pocket-linux-kms "
        f"--features pocket-guest-rquickjs/bindgen "
        f"--target {target} --release"
    )
    run(
        [
            "docker",
            "run",
            "--rm",
            "-v",
            f"{CACHE_DIR}:/work",
            "-v",
            "kiosked-cargo:/usr/local/cargo/registry",
            "-v",
            "kiosked-cargo-git:/usr/local/cargo/git",
            "-v",
            "kiosked-rustup:/usr/local/rustup",
            "-w",
            "/work/pocketjs",
            "-e",
            f"POCKETJS_PROFILE_RS=/work/profile/{device_dir.name}/pocket_profile.rs",
            "-e",
            "CARGO_TARGET_DIR=/work/target-linux",
            "-e",
            "RUSTUP_TOOLCHAIN=stable",
            ZIGBUILD_IMAGE,
            "bash",
            "-c",
            cargo_cmd,
        ]
    )

    built = CACHE_DIR / "target-linux" / target / "release" / "pocket-linux-kms"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(built, out_path)
    print(f"wrote {out_path} ({out_path.stat().st_size:,} bytes)")
    return out_path


def main() -> None:
    ap = argparse.ArgumentParser(description="Build static PocketJS fbdev binary for a kiosked device")
    ap.add_argument("--device", required=True, help="path to devices/<model> folder")
    ap.add_argument("--arch", default="armv7", choices=sorted(ARCH_TARGETS))
    ap.add_argument("--bun", default="bun", help="path to bun binary")
    ap.add_argument("-o", "--output", help="output binary path (default: dist/kiosked-ui-<device>)")
    args = ap.parse_args()

    device_dir = Path(args.device).resolve()
    out = Path(args.output) if args.output else REPO_ROOT / "dist" / f"kiosked-ui-{device_dir.name}"
    build_runtime(device_dir, args.arch, args.bun, out)


if __name__ == "__main__":
    main()
