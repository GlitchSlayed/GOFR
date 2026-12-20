#!/usr/bin/python3 -I
# SPDX-License-Identifier: MIT
"""Read-only post-login evidence from the user session. Never reports passwords."""
from pathlib import Path
import json
import os
import re
import subprocess
import sys

def output(*args):
    try:
        p = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, timeout=8)
        return p.stdout.strip() if p.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def session_receipt(env, live):
    directory = Path(env.get("XDG_RUNTIME_DIR", ""))
    outer = env.get("GOFR_KIOSK_SOCKET", "")
    inner = env.get("WAYLAND_DISPLAY", "")
    if (not directory.is_absolute() or not re.fullmatch(r"gofr-host-[0-9]+", outer)
            or not re.fullmatch(r"[a-zA-Z0-9_-]+", inner) or inner == outer):
        return {}
    receipt = directory / ("gofr-ready-" + outer)
    try:
        if receipt.is_symlink() or not receipt.is_file() or receipt.stat().st_size > 4096:
            return {}
        seen = json.loads(receipt.read_bytes())
    except (OSError, ValueError):
        return {}
    if (not isinstance(seen, dict) or seen.get("backend") != "weston-drm-kiosk"
            or seen.get("outer") != outer or seen.get("display") != inner
            or seen.get("live") is not live or not isinstance(seen.get("started"), list)):
        return {}
    return seen


def route_observed():
    # Status consumes the boot service's read-only observation, never raw EFI.
    try:
        data = json.loads(output("/usr/libexec/gofr-boot-choice", "status") or "{}")
    except ValueError:
        return False
    return (isinstance(data, dict) and data.get("active") in ("direct", "systemd-boot")
            and data.get("running_kernel") == os.uname().release)


def checks():
    root = Path("/")
    live = (root / "usr/lib/gofr/live-system").is_file()
    shell = "/usr/bin/strata-shell"
    seen = session_receipt(os.environ, live)
    procs = set()
    for exe in Path("/proc").glob("[0-9]*/exe"):
        try:
            procs.add(str(exe.readlink()))
        except OSError:
            pass
    names = {Path(exe).name for exe in procs}
    fs = output("findmnt", "-nro", "FSTYPE", "--mountpoint", "/")
    mode = output("findmnt", "-nro", "OPTIONS", "--mountpoint", "/") or ""
    return {
        "Strata compositor": str(Path(shell).resolve()) in procs,
        "Weston DRM kiosk host (not standalone KMS)": "/usr/bin/weston" in procs,
        "Apps on Strata display": bool(seen),
        "Requested startup client spawned": ("/usr/bin/gofr-installer" if live else "/usr/bin/gofr-welcome")
            in seen.get("started", []),
        "Wayland protocol": output("wayland-info") is not None,
        "Wayland session": os.getenv("XDG_SESSION_TYPE") == "wayland"
            and "Strata" in os.getenv("XDG_CURRENT_DESKTOP", "").split(":"),
        "No X session": not os.getenv("DISPLAY") and not names & {"Xorg", "Xwayland", "X"},
        "No GNOME session": not names & {"gnome-shell", "gnome-session", "gnome-session-binary",
                                         "mutter", "gdm", "gdm-wayland-session"},
        "User bus": output("busctl", "--user", "--no-pager", "list") is not None,
        "Native file manager": (root / "usr/bin/nautilus").is_file(),
        "UEFI": (root / "sys/firmware/efi/efivars").is_dir(),
        "SELinux enforcing": output("getenforce") == "Enforcing",
        "Writable root": "rw" in mode.split(",") and fs == ("overlay" if live else "btrfs"),
        "Live profile agreement": live == ("gofr.live=1" in Path("/proc/cmdline").read_text().split()),
        "No installer leakage": live == (root / "usr/bin/gofr-installer").is_file(),
        "No deployment helper leakage": live == (root / "usr/libexec/gofr-deploy").is_file(),
        "Welcome": (root / "usr/bin/gofr-welcome").is_file(),
        "No inherited greeter IPC": not os.getenv("GREETD_SOCK"),
        "Strata locker binary present (not a lock test)": os.access("/usr/bin/swaylock", os.X_OK),
        "Mutable package manager (DNF5)": os.access("/usr/bin/dnf5", os.X_OK),
        "RustyUKI guarded updates": "--kernel-version" in
            (output("/usr/bin/rustyuki", "kernel-update", "--help") or ""),
        **({} if live else {"Boot route observed for this kernel": route_observed()}),
    }


if __name__ == "__main__":
    result = checks()
    print(json.dumps(result, indent=2))
    sys.exit(0 if all(result.values()) else 1)
