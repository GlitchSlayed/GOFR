#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Stage two disjoint trees. Neither command accepts / or an existing path."""
from pathlib import Path
import argparse
import json
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SETUP = ROOT / "src/strata-setup"
APP = ROOT / "src/installer/data"
WELCOME = ROOT / "src/welcome-flutter"
PK = "usr/share/polkit-1/actions/"
ID = "io.github.glitchslayed.GofrInstaller"


def copy(source, dest, mode=0o644):
    if source.is_symlink() or not source.is_file() or not source.stat().st_size:
        raise ValueError(f"Invalid input: {source}")
    dest.parent.mkdir(exist_ok=True, parents=True)
    shutil.copyfile(source, dest)
    dest.chmod(mode)


def stage(destination, bundle, installer):
    if destination.exists() or destination.is_symlink():
        raise ValueError("Choose an empty, new staging path.")
    if destination.resolve().is_relative_to(bundle.resolve()):
        raise ValueError("Staging must be outside the bundle.")
    if installer.is_symlink() or not installer.is_file() or not installer.stat().st_mode & 0o111:
        raise ValueError("Build the Relm4 release binary first.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        parent = Path(tmp) / "layers"
        parent.mkdir()
        target = parent / "target"
        subprocess.run([sys.executable, "-I", str(WELCOME / "tool/stage.py"),
                        str(bundle), str(target)], check=True)
        copy(ROOT / "profiles/strata.json", target / "usr/lib/gofr/strata.json")
        copy(SETUP / "os-release.gofr", target / "etc/os-release.gofr")
        copy(SETUP / "gofr-boot-observe.service",
             target / "usr/lib/systemd/system/gofr-boot-observe.service")
        copy(SETUP / "boot.py", target / "usr/libexec/gofr-boot-choice", 0o755)
        copy(SETUP / "90-rustyuki.install", target / "etc/kernel/install.d/90-rustyuki.install", 0o755)
        policy = "io.github.glitchslayed.gofr.boot.policy"
        copy(SETUP / policy, target / PK / policy)
        copy(SETUP / "50-gofr-trial.conf",
             target / "usr/lib/systemd/system/rustyuki-boot-confirm.service.d/50-gofr-trial.conf")

        # greetd starts the wrapper on both roots. Do not rely on a compositor
        # implementing XDG autostart, and do not autostart Welcome twice.
        (target / "etc/xdg/autostart/gofr-welcome-once.desktop").unlink()
        copy(SETUP / "session.py", target / "usr/libexec/gofr-strata-session", 0o755)
        copy(SETUP / "session.py", target / "usr/libexec/gofr-strata-ready", 0o755)
        profile = json.loads((target / "usr/lib/gofr/strata.json").read_bytes())
        private = profile["desktop"].get("greeter_backend") == "cage-wayland-only"
        greeter = "greeter-native.sh" if private else "greeter.sh"
        for src, dst in ((greeter, "gofr-graphical-greeter"),
                         ("regreet-client.sh", "gofr-regreet-client")):
            copy(SETUP / src, target / "usr/libexec" / dst, 0o755)
        copy(SETUP / "gofr-regreet.toml", target / "etc/greetd/gofr-regreet.toml")
        if not private:
            copy(SETUP / "gofr-greeter.ini", target / "etc/greetd/gofr-greeter.ini")
        copy(SETUP / "greetd.toml", target / "etc/greetd/gofr.toml")
        copy(SETUP / "50-gofr-greetd.conf",
             target / "usr/lib/systemd/system/greetd.service.d/50-gofr.conf")
        copy(SETUP / "90-gofr-kernel.conf", target / "usr/lib/kernel/install.conf.d/90-gofr.conf")
        copy(SETUP / "60-gofr-shell.sh", target / "etc/profile.d/60-gofr-shell.sh")
        copy(ROOT / "LICENSE", target / "usr/share/licenses/gofr-strata-system/LICENSE")
        copy(SETUP / "strata.desktop", target / "usr/share/wayland-sessions/strata.desktop")
        copy(SETUP / "strata-mimeapps.list", target / "etc/xdg/strata-mimeapps.list")
        copy(SETUP / "strata-portal.service", target /
             "usr/share/dbus-1/services/org.freedesktop.impl.portal.desktop.strata.service")
        copy(SETUP / "x-strata-portals.conf",
             target / "usr/share/xdg-desktop-portal/x-strata-portals.conf")
        copy(SETUP / "diagnose.py", target / "usr/bin/gofr-check-session", 0o755)

        live = parent / "live"
        copy(installer, live / "usr/bin/gofr-installer", 0o755)
        copy(APP / (ID + ".desktop"), live / "usr/share/applications" / (ID + ".desktop"))
        copy(APP / (ID + ".svg"), live / "usr/share/icons/hicolor/scalable/apps" / (ID + ".svg"))
        copy(SETUP / "install.py", live / "usr/libexec/gofr-deploy", 0o755)
        policy = "io.github.glitchslayed.gofr.deploy.policy"
        copy(SETUP / "live" / policy, live / PK / policy)
        copy(SETUP / "live/50-gofr-test-install.rules",
             live / "usr/share/polkit-1/rules.d/50-gofr-test-install.rules")
        copy(SETUP / "live/greetd.toml", live / "etc/greetd/gofr.toml")
        for file in ("10-esp.conf", "20-root.conf"):
            copy(SETUP / "live/repart.d" / file, live / "usr/lib/gofr/repart.d" / file)
        parent.rename(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--bundle", type=Path, default=WELCOME / "build/linux/x64/release/bundle")
    parser.add_argument("--installer", type=Path,
                        default=ROOT / "src/installer/target/release/gofr-installer")
    args = parser.parse_args()
    try:
        stage(args.destination, args.bundle, args.installer)
    except (ValueError, OSError, subprocess.CalledProcessError) as e:
        parser.error(str(e))
