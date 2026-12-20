#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Reject sessions, forbidden packages and host state before packing either root."""
from pathlib import Path
import argparse
import os
import re
import subprocess
import tomllib

DENY = re.compile(
    r"(?:gdm|mutter|gnome-shell|gnome-session|gnome-initial-setup|gnome-classic-session|"
    r"xorg-x11-server(?:-Xorg|-Xwayland|-Xvfb|-Xephyr|-Xnest)|xwayland|"
    r"xorg-x11-xinit|xinit|sway|plasma-workspace|gofr-welcome|gofr-boot|gofr-release|gofr-rustyuki-integration|gofr-defaults|rpm-ostree)(?:-|$)", re.I)
REQUIRED = {"nautilus", "gnome-text-editor", "gnome-calculator", "loupe", "papers", "ptyxis",
            "xdg-desktop-portal", "xdg-desktop-portal-gtk", "greetd", "NetworkManager",
            "rustyuki", "strata-shell", "weston", "weston-libs", "dnf5", "gofr-strata-system",
            "gofr-regreet", "swaylock", "greetd-selinux"}
PROGRAMS = (
    "usr/libexec/gofr-graphical-greeter", "usr/libexec/gofr-regreet-client",
    "usr/bin/regreet", "usr/bin/swaylock", "usr/bin/gofr-check-session", "usr/libexec/gofr-strata-session", "usr/libexec/gofr-strata-ready",
    "usr/bin/greetd", "usr/bin/strata-shell", "usr/bin/strata-settings", "usr/bin/weston",
    "usr/libexec/gofr-welcome/gofr-welcome", "usr/libexec/gofr-boot-choice",
    "usr/libexec/polkit-mate-authentication-agent-1", "usr/bin/agreety",
    "usr/bin/wayland-info", "usr/bin/pkexec", "usr/bin/bootctl", "usr/bin/ukify",
    "usr/bin/rustyuki", "usr/bin/dnf5", "usr/bin/flock", "usr/bin/sha256sum",
    "usr/bin/dbus-update-activation-environment",
    "usr/bin/systemd-repart", "usr/bin/unsquashfs", "usr/bin/efibootmgr",
)
LIVE_ONLY = ("usr/lib/gofr/live-system", "usr/bin/gofr-installer", "usr/libexec/gofr-deploy",
             "usr/share/polkit-1/actions/io.github.glitchslayed.gofr.deploy.policy",
             "usr/share/polkit-1/rules.d/50-gofr-test-install.rules")


def check(condition, msg):
    if not condition:
        raise ValueError(msg)


def validate_packages(pkgs):
    denied = sorted(pkg for pkg in pkgs if DENY.match(pkg))
    check(not denied, "Forbidden desktop, fallback or conflicting RPM: " + ", ".join(denied))
    check(REQUIRED <= pkgs, "Missing native packages: " + ", ".join(sorted(REQUIRED - pkgs)))


def validate(root, live, session):
    check(root != Path("/") and root.is_dir(), "Only audit an offline root")
    profile = Path(__file__).resolve().parents[2] / "profiles/strata.json"
    check((root / "usr/lib/gofr/strata.json").read_bytes() == profile.read_bytes(), "Profile mismatch")
    check((root / "usr/lib/systemd/system/gofr-boot-observe.service").is_file(), "Missing boot observer")
    setup = profile.parents[1] / "src/strata-setup"
    for source, destination in (
        ("gofr-greeter.ini", "etc/greetd/gofr-greeter.ini"),
        ("gofr-regreet.toml", "etc/greetd/gofr-regreet.toml"),
        ("greeter.sh", "usr/libexec/gofr-graphical-greeter"),
        ("regreet-client.sh", "usr/libexec/gofr-regreet-client"),
        ("50-gofr-greetd.conf", "usr/lib/systemd/system/greetd.service.d/50-gofr.conf"),
        ("90-gofr-kernel.conf", "usr/lib/kernel/install.conf.d/90-gofr.conf"),
        ("90-rustyuki.install", "etc/kernel/install.d/90-rustyuki.install"),
        ("gofr-boot-observe.service", "usr/lib/systemd/system/gofr-boot-observe.service"),
    ):
        check((setup / source).read_bytes() == (root / destination).read_bytes(),
              "Unexpected installed policy: " + destination)
    for file in PROGRAMS:
        p = root / file
        check(p.resolve().is_relative_to(root) and p.is_file() and os.access(p, os.X_OK),
              "Missing or unsafe executable: " + file)
    for file in ("usr/bin/X", "usr/bin/Xorg", "usr/bin/Xwayland", "usr/bin/gnome-shell",
                 "usr/bin/gnome-session", "usr/bin/gdm", "usr/bin/mutter",
                 "etc/xdg/autostart/gofr-welcome-once.desktop"):
        check(not os.path.lexists(root / file), "Forbidden fallback or duplicate: " + file)
    for directory in ("usr/share/xsessions", "usr/local/share/xsessions",
                      "usr/local/share/wayland-sessions"):
        check(not list((root / directory).glob("*.desktop")), "Unexpected session: " + directory)
    sessions = [p.name for p in (root / "usr/share/wayland-sessions").glob("*.desktop")]
    check(sessions == [session + ".desktop"], f"Expected only the Strata session, got {sessions}")
    for file in ("usr/lib64/weston/kiosk-shell.so", "usr/share/xdg-desktop-portal/portals/strata.portal",
                 "usr/share/xdg-desktop-portal/strata-portals.conf",
                 "usr/share/dbus-1/services/org.freedesktop.impl.portal.desktop.strata.service"):
        check((root / file).is_file(), "Missing session integration: " + file)
    desktop = (root / "usr/share/wayland-sessions/strata.desktop").read_text().splitlines()
    check("Exec=/usr/libexec/gofr-strata-session" in desktop, "Incorrect Strata login entry")
    for file in LIVE_ONLY:
        check(os.path.lexists(root / file) == live, "Wrong layer: " + file)
    check(live == any(s.startswith("gofr-live:") for s in (root / "etc/passwd").read_text().splitlines()),
          "Wrong account layer")
    login = tomllib.loads((root / "etc/greetd/gofr.toml").read_text())
    command = ("/usr/bin/agreety --cmd /usr/libexec/gofr-strata-session" if live
               else "/usr/libexec/gofr-graphical-greeter")
    check(login["default_session"] == {"user": "greetd", "command": command}, "Wrong login")
    check(all(any((root / folder / name).is_file() for folder in ("usr/lib/pam.d", "etc/pam.d"))
              for name in ("greetd", "greetd-greeter", "swaylock")), "Missing Fedora PAM service")
    check(("initial_session" in login) == live, "Autologin must exist only on live media")
    if live:
        check(login["initial_session"] == {"user": "gofr-live", "command": "/usr/libexec/gofr-strata-session"},
              "Invalid live login")
    check(not (root / "etc/machine-id").read_bytes(), "Machine identity leakage")
    check(not list((root / "etc/ssh").glob("ssh_host_*_key")), "Baked SSH private key")
    check(not (root / "var/lib/systemd/random-seed").exists(), "Baked random seed")
    check(not list((root / "etc/NetworkManager/system-connections").glob("*")), "Baked connection")
    cfg = tomllib.loads((root / "etc/rustyuki/config.toml").read_text())
    check(cfg["bootloader"]["backend"] == "systemd-boot"
          and cfg["uki"]["esp_path"] == "/efi" and "sysroot" not in cfg["uki"], "Wrong UKI layout")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--session", required=True)
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    try:
        validate(root, args.live, args.session)
        names = subprocess.check_output(["rpm", "--root", str(root), "-qa", "--qf", "%{NAME}\n"],
                                        text=True).splitlines()
        validate_packages(set(names))
    except (OSError, KeyError, ValueError, subprocess.SubprocessError) as e:
        parser.error(str(e))
    print("Profile audit OK:", "live" if args.live else "installed", len(names), "packages")


if __name__ == "__main__":
    main()
