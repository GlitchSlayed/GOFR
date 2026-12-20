#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Read-only build diagnostics. No package installation, device scans or VM starts."""
from pathlib import Path
import os
import platform
import shutil
import subprocess


def report():
    base = Path("/etc/fedora-release")
    checks = {"Fedora 45 x86_64": base.is_file() and "release 45 " in base.read_text()
              and platform.machine() == "x86_64"}
    for category, names in {
        "Apps": "cargo rustc flutter dart clang cmake ninja pkg-config",
        "Packages": "dnf5 rpmbuild rpm git gcc",
        "Media": "dracut ukify lsinitrd xorriso mkfs.vfat mmd mcopy mksquashfs objcopy setfiles rsync",
        "Guest": "qemu-img qemu-system-x86_64",
    }.items():
        for exe in names.split():
            checks[f"{category}: {exe}"] = shutil.which(exe) is not None
    for key, arg in (("RUSTYUKI_SRC", "is_dir"), ("STRATA_RPM", "is_file")):
        value = Path(os.environ.get(key, ""))
        checks[key] = value.is_absolute() and getattr(value, arg)() and not value.is_symlink()
    for pkg in ("gtk4", "libadwaita-1", "gtk+-3.0"):
        checks[pkg] = bool(shutil.which("pkg-config")) and subprocess.run(
            ["pkg-config", "--exists", pkg], capture_output=True).returncode == 0
    checks["OVMF code + template"] = any(
        (Path(x) / ("OVMF_CODE" + suffix)).is_file() and (Path(x) / ("OVMF_VARS" + suffix)).is_file()
        for x, suffix in (("/usr/share/edk2/ovmf", ".fd"), ("/usr/share/OVMF", "_4M.fd")))
    return checks


if __name__ == "__main__":
    result = report()
    print("Presence checks only. No installation, build or firmware access.")
    for name, passed in result.items():
        print(("OK      " if passed else "MISSING ") + name)
    raise SystemExit(0 if all(result.values()) else 1)
