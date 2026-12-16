#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Assemble a new, unprivileged GOFR Welcome staging tree, never install it."""
import argparse
from pathlib import Path
import shutil
import tempfile

ROOT = Path(__file__).resolve().parents[1]
APP = "io.github.glitchslayed.GofrWelcome"
FILES = ("gofr-welcome", "lib/libapp.so", "lib/libflutter_linux_gtk.so",
         "data/icudtl.dat", "data/flutter_assets/NOTICES.Z")


def stage(bundle: Path, destination: Path):
    if not bundle.is_dir() or bundle.is_symlink():
        raise ValueError("Expected a Linux release bundle directory")
    if any(item.is_symlink() or not (item.is_file() or item.is_dir())
           for item in bundle.rglob("*")):
        raise ValueError("Release bundles cannot contain links or special files")
    for name in FILES:
        item = bundle / name
        if not item.is_file() or not item.stat().st_size:
            raise ValueError(f"Missing release file: {name}")
    if not (bundle / "gofr-welcome").stat().st_mode & 0o111:
        raise ValueError("The release launcher is not executable")
    if destination.exists() or destination.is_symlink():
        raise ValueError("Choose a new staging directory")
    if destination.resolve().is_relative_to(bundle.resolve()):
        raise ValueError("The staging directory must be outside the bundle")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".gofr-") as work:
        tree = Path(work) / "root"
        usr = tree / "usr"
        shutil.copytree(bundle, usr / "libexec/gofr-welcome")
        (usr / "bin").mkdir()
        (usr / "bin/gofr-welcome").symlink_to("../libexec/gofr-welcome/gofr-welcome")
        for name, folder in (
            (f"{APP}.desktop", usr / "share/applications"),
            (f"{APP}.svg", usr / "share/icons/hicolor/scalable/apps"),
            ("gofr-welcome-once.desktop", tree / "etc/xdg/autostart"),
            ("LICENSE", usr / "share/licenses/gofr-welcome"),
            ("UPSTREAM.md", usr / "share/licenses/gofr-welcome"),
            ("upstream.json", usr / "share/licenses/gofr-welcome"),
        ):
            folder.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / name, folder / name)
        if destination.exists() or destination.is_symlink():
            raise ValueError("The staging directory already exists")
        tree.rename(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        stage(args.bundle, args.destination)
    except (ValueError, OSError) as err:
        parser.error(str(err))
    print(f"Staged in {args.destination}. No system files changed.")
