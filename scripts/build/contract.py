#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Strict schema for GOFR. A profile describes a known image, not arbitrary commands."""
from pathlib import Path
import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import os
import tomllib

ROOT = Path(__file__).resolve().parents[2]
PROFILE = ROOT / "profiles/strata.json"
SETUP = ROOT / "src/strata-setup"
KIOSK = "weston-drm-kiosk"
NATIVE = "strata-managed-kms"
ALPHA_PIN = "a844ab0c6e13b62ff4b04b732f7490591419145cb49c1d39a1420d611f5d4365"
# A Git tree, not a public commit: includes the preserved 13-file handoff
# and the audited managed-seat/cursor patch. Never substitute branch HEAD.
STRATA_TREE = "9447cd8b9a9d920b053c338a50c5b9ecdecba4ef"
SEAT_ABI = "strata-managed-seat = 1"
CAGE_PIN = "b7b774ac957b6d8c7b39f0dcb9ebe19de3e8a45d"
CAGE = "cage-wayland-only"
NO_WESTON = ["weston*", "libweston*", "cage", "cage-*"]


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
    mode = p["desktop"]["backend"]
    require(mode in (NATIVE, KIOSK), "Unreviewed desktop backend")
    source = "strata_tree" in p["inputs"]
    if source:
        require(mode == NATIVE and p["inputs"]["strata_tree"] == STRATA_TREE,
                "Unexpected native Strata source tree")
    require((mode == KIOSK) == (p["inputs"].get("strata_sha256") == ALPHA_PIN),
            "Nested alpha and managed-seat RPM pins must not be interchanged")
    cage = p["desktop"].get("greeter_backend") == CAGE
    if cage:
        require(mode == NATIVE and p["inputs"].get("cage_commit") == CAGE_PIN,
                "Wrong dedicated greeter source or session")
    require(p["desktop"] == {"session": "strata", "backend": mode,
                             **({"greeter_backend": CAGE} if cage else {}),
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
    pins = {"strata_tree" if source else "strata_sha256", "rustyuki_commit", "regreet_commit", "flutter"}
    if cage:
        pins.add("cage_commit")
    require(set(p["inputs"]) == pins
            and (source or re.fullmatch(r"[a-f0-9]{64}", p["inputs"]["strata_sha256"]))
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
    if cage:
        require(set(NO_WESTON) <= set(p["exclude"]) and "wlroots" in p["packages"]["seat"],
                "Native greeter requires wlroots and excludes stock compositor packages")
    else:
        require({"weston", "weston-libs"} <= set(p["packages"]["seat"]), "Missing greeter kiosk")
    require({"nautilus", "greetd", "libseat", "swaylock", "dracut-live", "systemd-boot-unsigned", "dnf5",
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
    if "cage_commit" in p["inputs"]:
        require(("Private greeter-only Cage source: " + CAGE_PIN + ".") in greeter.splitlines(),
                "Cage source pin mismatch")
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


def inspect_native(path, expected):
    """Read metadata only; the caller supplies the separately reviewed digest."""
    require(path.is_absolute() and path.is_file() and not path.is_symlink(),
            "Supply an absolute, regular Strata RPM path")
    require(re.fullmatch("[0-9a-f]{64}", expected) and expected != ALPHA_PIN,
            "Expected the reviewed digest of a new managed-seat build")
    with path.open("rb") as source:
        require(hashlib.file_digest(source, "sha256").hexdigest() == expected,
                "Strata RPM digest mismatch")
    def query(*args):
        return subprocess.check_output(["rpm", "-qp", *args, str(path)],
                                       text=True, timeout=15).splitlines()
    require(query("--qf", "%{NAME}:%{ARCH}") == ["strata-shell:x86_64"],
            "Not the x86_64 Strata Shell RPM")
    require(SEAT_ABI in query("--provides"), "Strata RPM has no managed-seat capability")
    require({"/usr/bin/strata-shell", "/usr/bin/strata-settings"} <= set(query("-l")),
            "Strata RPM lacks the compositor or Settings")


def choose(p, mode, rpm=None, sha=None, without_weston=None):
    if without_weston is None:
        without_weston = mode == NATIVE
    source = mode == NATIVE and rpm is None and sha is None
    if mode == NATIVE and not source:
        require(rpm is not None and sha is not None, "Native selection requires --rpm and --sha256")
        inspect_native(rpm, sha)
    elif mode != NATIVE:
        require(mode == KIOSK and rpm is None and sha is None and not without_weston, "Unsupported profile switch")
        sha = ALPHA_PIN
    # Preserve storage, UKI and PAM policy. The private kiosk is the default:
    # Fedora Cage 0.3.1 has no -x flag to disable Xwayland.
    desktop = {**p["desktop"], "backend": mode}
    pins = {"strata_tree": STRATA_TREE} if source else {"strata_sha256": sha}
    pins.update({key: value for key, value in p["inputs"].items()
                 if key not in ("strata_tree", "strata_sha256")})
    seat = [pkg for pkg in p["packages"]["seat"] if pkg not in ("weston", "weston-libs", "wlroots")]
    index = seat.index("libseat")
    excluded = [pkg for pkg in p["exclude"] if pkg not in NO_WESTON]
    if without_weston:
        desktop["greeter_backend"] = CAGE
        pins["cage_commit"] = CAGE_PIN
        seat.insert(index, "wlroots")
        excluded.extend(NO_WESTON)
    else:
        desktop.pop("greeter_backend", None)
        pins.pop("cage_commit", None)
        seat[index:index] = ["weston", "weston-libs"]
    updated = {**p, "desktop": desktop, "inputs": pins,
               "packages": {**p["packages"], "seat": seat}, "exclude": excluded}
    validate(updated)
    gate(updated)
    return updated


def write_profile(profile, path=PROFILE):
    require(not path.is_symlink() and path.is_file(), "Unsafe profile path")
    require(not os.path.lexists(ROOT / "out/strata-prepared.json"), "Prepared outputs already exist")
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as temp:
        staged = Path(temp.name)
        try:
            json.dump(profile, temp, indent=2, ensure_ascii=False)
            temp.write("\n")
            temp.flush()
            os.fsync(temp.fileno())
            staged.chmod(0o644)
            require(read(staged) == profile, "Profile verification failed")
            os.replace(staged, path)
        finally:
            staged.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "dnf", "plan", "rustyuki", "regreet", "strata",
                                          "backend", "greeter", "cage", "select-native", "select-alpha"))
    parser.add_argument("--rpm", type=Path)
    parser.add_argument("--sha256")
    parser.add_argument("--write", action="store_true")
    kiosk = parser.add_mutually_exclusive_group()
    kiosk.add_argument("--without-weston", action="store_true", default=None,
                       help="Use the default private Wayland-only Cage for ReGreet")
    kiosk.add_argument("--with-weston-greeter", action="store_false", dest="without_weston",
                       default=None, help="Explicitly use Weston only for ReGreet")
    args = parser.parse_args()
    p = read()
    gate(p)
    if args.action in ("select-native", "select-alpha"):
        mode = NATIVE if args.action == "select-native" else KIOSK
        if mode == KIOSK and args.without_weston is not None:
            parser.error("Only select-native accepts greeter overrides")
        selected = choose(p, mode, args.rpm, args.sha256, args.without_weston)
        if args.write:
            write_profile(selected)
        print(("Selected" if args.write else "Preview only:"), mode, selected["inputs"].get("strata_sha256", STRATA_TREE),
              "ReGreet kiosk:", selected["desktop"].get("greeter_backend", "weston"))
        return
    if args.rpm is not None or args.sha256 is not None or args.write or args.without_weston is not None:
        parser.error("selection flags are only valid for select-native or select-alpha")
    if args.action == "backend":
        print(p["desktop"]["backend"])
    elif args.action == "greeter":
        print(p["desktop"].get("greeter_backend", "weston"))
    elif args.action == "cage":
        require("cage_commit" in p["inputs"], "No private kiosk in this profile")
        print(p["inputs"]["cage_commit"])
    elif args.action == "dnf":
        print(*dnf_args(p), sep="\n")
    elif args.action == "strata" and "strata_tree" in p["inputs"]:
        print(p["inputs"]["strata_tree"])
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
    except (ValueError, TypeError, KeyError, IndexError, OSError, subprocess.SubprocessError) as e:
        sys.exit("GOFR profile refused: " + str(e))
