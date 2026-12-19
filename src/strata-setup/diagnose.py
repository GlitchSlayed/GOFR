#!/usr/bin/python3 -I
# SPDX-License-Identifier: MIT
"""Read-only post-login evidence from the user session. Never reports passwords."""
from pathlib import Path
import json
import os
import subprocess
import sys

def output(*args):
    try:
        p = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, timeout=8)
        return p.stdout.strip() if p.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def checks():
    root = Path("/")
    live = (root / "usr/lib/gofr/live-system").is_file()
    shell = "/usr/bin/strata-shell"
    outer = os.getenv("GOFR_KIOSK_SOCKET", "")
    receipt = Path(os.environ["XDG_RUNTIME_DIR"]) / ("gofr-ready-" + outer)
    try:
        seen = json.loads(receipt.read_bytes())
    except (OSError, ValueError):
        seen = {}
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
        "Apps on Strata display": bool(outer) and seen.get("display") == os.getenv("WAYLAND_DISPLAY")
            and seen.get("outer") == outer != seen.get("display"),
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
        "RustyUKI": (root / "usr/bin/rustyuki").is_file(),
    }


if __name__ == "__main__":
    result = checks()
    print(json.dumps(result, indent=2))
    sys.exit(0 if all(result.values()) else 1)
