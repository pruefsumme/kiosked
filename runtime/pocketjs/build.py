#!/usr/bin/env python3
"""Build the static Linux framebuffer PocketJS runtime. One binary serves every tablet.

Requirements on the host machine:
  - git
  - bun (for exporting the layout's pocket_profile.rs)
  - docker (runs messense/cargo-zigbuild so cross-compiling works on Windows,
    macOS, and Linux without installing local ARM toolchains)
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
CACHE_DIR = REPO_ROOT / ".cache"
POCKETJS_DIR = CACHE_DIR / "pocketjs"
POCKETJS_REPO = "https://github.com/pocket-nexus/pocketjs.git"
ZIGBUILD_IMAGE = "messense/cargo-zigbuild:latest"

TARGET = "armv7-unknown-linux-musleabihf"  # runtime/boot.sh loads only 32-bit ARM


def run(cmd: list[str], cwd: Path | None = None) -> None:
    print(f"+ {' '.join(cmd)}")
    subprocess.run(cmd, cwd=cwd, check=True)


def ensure_pocketjs(bun: str) -> Path:
    """Clone the pinned PocketJS commit into .cache/pocketjs and apply patches."""
    pin = (HERE / "VERSION").read_text(encoding="utf-8").strip()

    if not (POCKETJS_DIR / ".git").exists():
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        run(["git", "clone", "--depth", "1", POCKETJS_REPO, str(POCKETJS_DIR)])

    # The checkout is a cache: when the pin or a patch changes, start again from
    # the pin. Patches may touch the same files, so they apply in name order.
    patches = sorted((HERE / "patches").glob("*.patch"))
    wanted = hashlib.sha256(pin.encode() + b"".join(p.read_bytes() for p in patches)).hexdigest()
    stamp = POCKETJS_DIR / ".git" / "kiosked-stamp"
    if not stamp.is_file() or stamp.read_text() != wanted:
        run(["git", "fetch", "--depth", "1", "origin", pin], cwd=POCKETJS_DIR)
        run(["git", "checkout", "--force", pin], cwd=POCKETJS_DIR)
        for patch in patches:
            run(["git", "apply", str(patch)], cwd=POCKETJS_DIR)
        stamp.write_text(wanted)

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


def build_runtime(bun: str, out_path: Path) -> Path:
    pjs = ensure_pocketjs(bun)

    # Copy the layout's host contract into PocketJS's linux-kms program and export pocket_profile.rs.
    shutil.copyfile(HERE / "pocket.host.json", pjs / "programs" / "linux-kms" / "pocket.host.json")
    profile_dir = CACHE_DIR / "profile"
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
        f"rustup target add {TARGET} && "
        f"cargo zigbuild -p pocket-linux-kms "
        f"--features pocket-guest-rquickjs/bindgen "
        f"--target {TARGET} --release"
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
            "POCKETJS_PROFILE_RS=/work/profile/pocket_profile.rs",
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

    built = CACHE_DIR / "target-linux" / TARGET / "release" / "pocket-linux-kms"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(built, out_path)
    print(f"wrote {out_path} ({out_path.stat().st_size:,} bytes)")
    return out_path


def main() -> None:
    ap = argparse.ArgumentParser(description="Build the static PocketJS fbdev binary")
    ap.add_argument("--bun", default="bun", help="path to bun binary")
    ap.add_argument("-o", "--output", default=str(REPO_ROOT / "dist" / "kiosked-ui"), help="output binary path")
    args = ap.parse_args()
    build_runtime(args.bun, Path(args.output))


if __name__ == "__main__":
    main()
