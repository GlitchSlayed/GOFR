#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Strict schema for GOFR. A profile describes a known image, not arbitrary commands."""
from pathlib import Path
import argparse
import hashlib
import json
import re
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[2]
PROFILE = ROOT / "profiles/strata.json"
SETUP = ROOT / "src/strata-setup"


def require(test, message):
    if not test:
        raise ValueError(message)


def read(path=PROFILE):
    def unique(pairs):
        data = dict(pairs)
        require(len(data) == len(pairs), "Duplicate profile key")
        return data
    data = json.loads(path.read_text(), object_pairs_hook=unique)
    validate(data)
    return data


def validate(p):
    require(set(p) == {"schema", "release", "architecture", "variant", "product", "kernel",
                       "repositories", "inputs", "desktop", "boot", "storage", "region",
                       "packages", "exclude"}, "Invalid profile keys")
    require((p["schema"], p["release"], p["architecture"], p["variant"], p["product"])
            == (1, 45, "x86_64", "strata", "GOFR 45"), "Unsupported image")
    require(p["repositories"] == ["fedora", "updates"], "Only stock Fedora repos are reviewed")
    require(p["kernel"] == ["kernel-core", "kernel-modules", "kernel-modules-extra"],
            "Only the Fedora guest kernel is reviewed")
    require(p["desktop"] == {"session": "strata", "backend": "weston-drm-kiosk",
                             "compositor": "/usr/bin/strata-shell", "live": "/usr/bin/gofr-installer",
                             "installed": "/usr/bin/gofr-welcome", "login": "regreet",
                             "locker": "swaylock"}, "Wrong session contract")
    require(p["boot"] == {"default": "systemd-boot", "routes": ["systemd-boot", "direct"],
                          "esp": "/efi", "one_shot": True}, "Wrong boot contract")
    # Changing a number in JSON must never enable another drive class or shrink recovery space.
    require(p["storage"] == {"policy": "blank-tagged-qemu", "serial_prefix": "GOFR-TEST-",
                             "min_gib": 32, "max_gib": 512, "esp_gib": 4, "root_min_gib": 24,
                             "headroom_gib": 6, "root_subvol": "@", "home_subvol": "@home",
                             "filesystem": "btrfs", "encrypted": False}, "Wrong storage contract")
    require(set(p["inputs"]) == {"strata_sha256", "rustyuki_commit", "regreet_commit", "flutter"}
            and re.fullmatch(r"[a-f0-9]{64}", p["inputs"]["strata_sha256"])
            and re.fullmatch(r"[a-f0-9]{40}", p["inputs"]["rustyuki_commit"])
            and re.fullmatch(r"[a-f0-9]{40}", p["inputs"]["regreet_commit"])
            and re.fullmatch(r"\d+\.\d+\.\d+", p["inputs"]["flutter"]), "Invalid input pin")
    region = p["region"]
    require(set(region) == {"locales", "layouts", "zones"}, "Unknown region setting")
    require(region["locales"] == ["en_US.UTF-8", "en_GB.UTF-8", "de_DE.UTF-8",
                                  "es_ES.UTF-8", "fr_FR.UTF-8"]
            and region["layouts"] == ["us", "gb", "de", "es", "fr"]
            and region["zones"][0] == "UTC"
            and all(re.fullmatch(r"UTC|[A-Za-z]+/[A-Za-z_]+", zone)
                    for zone in region["zones"])
            and len(set(region["zones"])) == len(region["zones"]), "Unsupported locale or zone")
    require(set(p["packages"]) == {"base", "boot", "seat", "desktop", "media", "apps", "terminal"},
            "Unexpected package group")
    packages = p["kernel"] + [name for group in p["packages"].values() for name in group]
    require(all(re.fullmatch(r"@core|[a-zA-Z0-9][a-zA-Z0-9+._-]*", name) for name in packages)
            and len(packages) == len(set(packages)), "Duplicate or invalid package")
    require({"nautilus", "greetd", "weston", "swaylock", "dracut-live", "systemd-boot-unsigned", "dnf5",
             "systemd-ukify", "gtk4", "libadwaita", "efibootmgr", "btrfs-progs",
             "fedora-release", "selinux-policy-targeted", "xdg-desktop-portal-gtk",
             "polkit", "mate-polkit", "wayland-utils", "ptyxis"} <= set(packages),
            "Core package missing")
    patterns = p["exclude"]
    require(all(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9+._-]*\*?", name) for name in patterns)
            and {"gnome-shell*", "gnome-session*", "gdm", "mutter", "xorg-x11-server-X*",
                 "xwayland", "rpm-ostree", "sway"} <= set(patterns), "Bad desktop exclusions")
    require(not any(name.startswith(pat[:-1]) if pat.endswith("*") else name == pat
                    for pat in patterns for name in packages), "Forbidden package in profile")


def dnf_args(p):
    validate(p)
    return (["--repo=" + repo for repo in p["repositories"]] +
            ["--exclude=" + name for name in p["exclude"]] +
            ["install", *p["kernel"]] + [pkg for group in p["packages"].values() for pkg in group])


def gate(p):
    """Cross-check independently consumed files, before resolving packages."""
    setup = SETUP
    conf = tomllib.loads((setup / "config.toml").read_text())
    require(conf["bootloader"]["backend"] == p["boot"]["default"]
            and conf["bootloader"]["trial_boot"] is True and conf["bootloader"]["keep_backup"] is True
            and conf["uki"]["esp_path"] == p["boot"]["esp"]
            and conf["signing"]["enabled"] is False, "RustyUKI disagrees with the profile")
    spec = (ROOT / "packaging/strata-rustyuki/rustyuki.spec").read_text()
    require(("GOFR development build of " + p["inputs"]["rustyuki_commit"] + ".") in spec.splitlines(),
            "RPM and RustyUKI source pins disagree")
    greeter = (ROOT / "packaging/gofr-regreet/gofr-regreet.spec").read_text()
    require(("GOFR development build of " + p["inputs"]["regreet_commit"] + ".") in greeter.splitlines(),
            "RPM and ReGreet source pins disagree")
    def partition(file):
        lines = (setup / "live/repart.d" / file).read_text().splitlines()
        require(lines[0] == "[Partition]", "Missing repart section")
        fields = dict(line.split("=", 1) for line in lines[1:] if line)
        require(len(fields) == len(lines) - 1, "Duplicate or blank repart field")
        return fields
    size = p["storage"]
    require(partition("10-esp.conf") == {"Type": "esp", "Label": "GOFR EFI", "Format": "vfat",
            "SizeMinBytes": f'{size["esp_gib"]}G', "SizeMaxBytes": f'{size["esp_gib"]}G'},
            "Unexpected ESP")
    require(partition("20-root.conf") == {"Type": "root-x86-64", "Label": "GOFR",
            "Format": size["filesystem"], "SizeMinBytes": f'{size["root_min_gib"]}G', "Weight": "1000"},
            "Unexpected root")
    require(len(list((setup / "live/repart.d").glob("*.conf"))) == 2, "Unreviewed partition")
    require(json.loads((ROOT / "src/welcome-flutter/.fvmrc").read_text())["flutter"]
            == p["inputs"]["flutter"], "Unexpected Flutter SDK")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "dnf", "plan", "rustyuki", "regreet", "strata"))
    args = parser.parse_args()
    p = read()
    gate(p)
    if args.action == "dnf":
        print(*dnf_args(p), sep="\n")
    elif args.action in ("rustyuki", "regreet", "strata"):
        print(p["inputs"][args.action + ("_sha256" if args.action == "strata" else "_commit")])
    elif args.action == "plan":
        print(json.dumps({"product": p["product"], "target": p["architecture"],
                          "inputs": p["inputs"], "desktop": p["desktop"], "storage": p["storage"],
                          "boot": p["boot"], "repositories": p["repositories"],
                          "packages": p["kernel"] + sum(p["packages"].values(), []),
                          "excluded": p["exclude"],
                          "profile_sha256": hashlib.sha256(PROFILE.read_bytes()).hexdigest()},
                         indent=2))
    else:
        print("GOFR profile, desktop, RustyUKI and partition contracts agree.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, TypeError, KeyError, IndexError, OSError) as e:
        sys.exit("GOFR profile refused: " + str(e))
