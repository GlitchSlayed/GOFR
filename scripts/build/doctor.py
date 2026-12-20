#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Read-only builder diagnostics. No installation, network, devices or firmware."""
from pathlib import Path
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess

PROFILE = Path(__file__).resolve().parents[2] / "profiles/strata.json"
RELEASE = Path("/etc/fedora-release")


def rpm_matches(path, expected):
    if not (path.is_absolute() and not path.is_symlink() and path.is_file()):
        return False
    try:
        with path.open("rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest() == expected
    except OSError:
        return False


def has_commit(repo, pin, kind="commit"):
    if kind not in ("commit", "tree") or not (repo.is_absolute() and not repo.is_symlink() and repo.is_dir()
            and re.fullmatch(r"[0-9a-f]{40}", pin)):
        return False
    # Never download an object, honor replacements, discover a parent repo
    # or silently use a caller's GIT_DIR while inspecting a local checkout.
    env = dict(PATH=os.environ.get("PATH", os.defpath), GIT_NO_REPLACE_OBJECTS="1",
               GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0",
               GIT_CEILING_DIRECTORIES=str(repo.parent))
    try:
        p = subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", pin + "^{" + kind + "}"],
                           env=env, capture_output=True, text=True, timeout=10)
        return p.returncode == 0 and p.stdout.strip() == pin
    except (OSError, subprocess.SubprocessError):
        return False


def report():
    pins = json.loads(PROFILE.read_bytes())["inputs"]
    checks = {"Fedora 45 x86_64": RELEASE.is_file() and "release 45 " in RELEASE.read_text()
              and platform.machine() == "x86_64"}
    for category, names in {
        "Apps": "cargo rustc flutter dart clang cmake ninja pkg-config",
        "Packages": "dnf5 rpmbuild rpm git gcc g++ sha256sum",
        "Media": ("dracut ukify lsinitrd xorriso mkfs.vfat mmd mcopy mksquashfs "
                  "objcopy setfiles rsync openssl systemd-detect-virt"),
    }.items():
        for exe in names.split():
            checks[f"{category}: {exe}"] = shutil.which(exe) is not None
    checks["RUSTYUKI_SRC contains " + pins["rustyuki_commit"]] = has_commit(
        Path(os.environ.get("RUSTYUKI_SRC", "")), pins["rustyuki_commit"])
    checks["REGREET_SRC contains " + pins["regreet_commit"]] = has_commit(
        Path(os.environ.get("REGREET_SRC", "")), pins["regreet_commit"])
    if "strata_tree" in pins:
        checks["STRATA_SRC contains tree " + pins["strata_tree"]] = has_commit(
            Path(os.environ.get("STRATA_SRC", "")), pins["strata_tree"], "tree")
        for dev in ("libseat", "libinput", "libudev", "libdrm", "gbm", "egl", "glesv2",
                    "wayland-client", "xkbcommon"):
            checks["Shell: " + dev] = bool(shutil.which("pkg-config")) and subprocess.run(
                ["pkg-config", "--exists", dev], capture_output=True).returncode == 0
    else:
        checks["STRATA_RPM SHA-256 " + pins["strata_sha256"]] = rpm_matches(
            Path(os.environ.get("STRATA_RPM", "")), pins["strata_sha256"])
    if "cage_commit" in pins:
        checks["CAGE_SRC contains " + pins["cage_commit"]] = has_commit(
            Path(os.environ.get("CAGE_SRC", "")), pins["cage_commit"])
        for tool in ("meson", "ninja", "readelf", "wayland-scanner"):
            checks["Greeter: " + tool] = shutil.which(tool) is not None
        for dev in ("wlroots-0.20", "wayland-server", "wayland-protocols", "xkbcommon"):
            checks["Greeter: " + dev] = bool(shutil.which("pkg-config")) and subprocess.run(
                ["pkg-config", "--exists", dev], capture_output=True).returncode == 0
    for pkg in ("gtk4 >= 4.16", "libadwaita-1", "gtk+-3.0", "gstreamer-1.0",
                "librsvg-2.0", "libseccomp", "pango"):
        checks[pkg] = bool(shutil.which("pkg-config")) and subprocess.run(
            ["pkg-config", "--exists", pkg], capture_output=True).returncode == 0
    return checks


if __name__ == "__main__":
    result = report()
    print("Builder tooling and pinned inputs only. For the separate VM host use make doctor-guest.")
    for name, passed in result.items():
        print(("OK      " if passed else "MISSING OR MISMATCHED ") + name)
    raise SystemExit(0 if all(result.values()) else 1)
