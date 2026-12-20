# SPDX-License-Identifier: MIT
"""Offline checks for the only supported build, never touching a device or NVRAM."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock, skipUnless
import os
import shutil
import subprocess
import tarfile

from common import ROOT, SETUP, module

contract = module("contract", "scripts/build/contract.py")
package = module("package", "scripts/build/package-strata.py")
prepared = module("prepared", "scripts/build/prepare.py")
stage = module("stage", "scripts/build/stage-strata.py")
welcome = module("welcome", "src/welcome-flutter/tool/stage.py")


class Profile(TestCase):
    def test_fedora_package_resolution_has_only_reviewed_inputs(self):
        p = contract.read()
        contract.gate(p)
        args = contract.dnf_args(p)
        self.assertEqual([a for a in args if a.startswith("--repo")], ["--repo=fedora", "--repo=updates"])
        packages = args[args.index("install")+1:]
        self.assertEqual(len(set(packages)), len(packages))
        for name in ["dnf5", "kernel-core", "gtk4", "libadwaita", "nautilus", "gnome-calculator",
                     "gnome-text-editor", "loupe", "papers", "ptyxis", "greetd", "dracut-live",
                     "wlroots" if "cage_commit" in p["inputs"] else "weston"]:
            self.assertIn(name, packages)
        self.assertIn("--exclude=gnome-shell*", args)
        self.assertIn("--exclude=xorg-x11-server-X*", args)

    def test_no_unreviewed_profile_paths(self):
        p = contract.read()
        for path, replacement in [
            (("repositories",), ["fedora", "custom"]), (("extra",), "command"),
            (("inputs", "strata_sha256"), "unpinned"), (("desktop", "session"), "gnome"),
            (("boot", "one_shot"), False), (("storage", "policy"), "physical"),
            (("storage", "esp_gib"), 1), (("storage", "filesystem"), "ext4"),
            (("region", "zones"), ["UTC", "../foo"]),
            (("region", "layouts"), ["us"]), (("exclude",), ["none"]),
        ]:
            modified = deepcopy(p)
            dest = modified if len(path) == 1 else modified[path[0]]
            dest[path[-1]] = replacement
            with self.subTest(path=path), self.assertRaises(ValueError):
                contract.dnf_args(modified)
        for forbidden in ["gnome-session-wayland-session", "gnome-shell", "gdm",
                          "xorg-x11-server-Xwayland", "xorg-x11-server-Xorg", "rpm-ostree",
                          "--no-gpgchecks", "https://invalid", "dnf5"]:
            modified = deepcopy(p)
            modified["packages"]["base"].append(forbidden)
            with self.subTest(forbidden=forbidden), self.assertRaises(ValueError):
                contract.dnf_args(modified)

    def test_repart_drop_in_drift_is_detected(self):
        with TemporaryDirectory() as folder:
            setup = Path(folder) / "setup"
            shutil.copytree(SETUP, setup)
            with mock.patch.object(contract, "SETUP", setup):
                contract.gate(contract.read())
                extra = setup / "live/repart.d/30-extra.conf"
                extra.write_text("[Partition]\nType=home\n")
                with self.assertRaisesRegex(ValueError, "Unreviewed"):
                    contract.gate(contract.read())
                extra.unlink()
                esp = setup / "live/repart.d/10-esp.conf"
                esp.write_text(esp.read_text().replace("SizeMinBytes=4G", "SizeMinBytes=1G"))
                with self.assertRaisesRegex(ValueError, "ESP"):
                    contract.gate(contract.read())

    def test_kernel_install_requires_the_single_gofr_generator(self):
        profile = dict(row.split("=", 1) for row in (SETUP / "90-gofr-kernel.conf").read_text().splitlines()
                       if row and not row.startswith("#"))
        self.assertEqual(profile, dict(layout="gofr", initrd_generator="rustyuki", uki_generator="rustyuki"))
        # Scope is the developer tree: inspect the hook, never install or execute it here.
        hook = (SETUP / "90-rustyuki.install").read_text()
        for key in profile:
            self.assertIn("KERNEL_INSTALL_" + key.upper(), hook)
        self.assertIn('kernel-add "$version"', hook)
        self.assertIn("exit 1", hook)
        self.assertNotIn("rustyuki generate", hook)

    def test_single_public_build_and_no_release_side_effects(self):
        make = (ROOT / "Makefile").read_text()
        workflow = (ROOT / ".github/workflows/strata.yml").read_text()
        self.assertIn("compose: verify-prepared", make)
        self.assertIn("iso: compose", make)
        self.assertIn("contents: read", workflow)
        self.assertNotIn("contents: write", workflow)
        self.assertNotIn("privileged:", workflow)
        for retired in ("smoke-iso", "build-workstation-image", "gofr-workstation.ks",
                        "build-iso.sh", "gh release", "git push"):
            self.assertNotIn(retired, make + workflow)
        self.assertEqual(sorted(file.name for file in (ROOT / ".github/workflows").iterdir()
                                if file.suffix in (".yml", ".yaml")), ["strata.yml"])

    @skipUnless(shutil.which("desktop-file-validate"), "desktop-file-utils unavailable")
    def test_xdg_entries(self):
        files = [SETUP / "strata.desktop", *(ROOT / "src/installer/data").glob("*.desktop"),
                 *(ROOT / "src/welcome-flutter").glob("*.desktop")]
        self.assertGreaterEqual(len(files), 4)
        subprocess.run(["desktop-file-validate", *files], check=True)

    @skipUnless(shutil.which("systemd-analyze"), "systemd-analyze unavailable")
    def test_observer_and_greetd_unit_parse_in_disposable_root(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            units = root / "usr/lib/systemd/system"
            units.mkdir(parents=True)
            for name in ("local-fs", "sysinit", "basic", "multi-user", "shutdown", "network",
                         "sockets", "timers", "paths", "default"):
                (units / (name + ".target")).write_text(
                    "[Unit]\nDescription=fixture\nDefaultDependencies=no\n")
            for filename in ("usr/libexec/gofr-boot-choice", "usr/bin/greetd"):
                p = root / filename
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("#!/bin/sh\nexit 1\n")
                p.chmod(0o755)
            (units / "greetd.service").write_text(
                "[Unit]\nDescription=fixture\n[Service]\nExecStart=/usr/bin/greetd\n")
            drop = units / "greetd.service.d"
            drop.mkdir()
            shutil.copy(SETUP / "50-gofr-greetd.conf", drop / "50-gofr.conf")
            shutil.copy(SETUP / "gofr-boot-observe.service", units)
            subprocess.run(["systemd-analyze", "verify", "--root=" + folder,
                            "greetd.service", "gofr-boot-observe.service"], check=True)


class BuildArtifacts(TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.base = Path(work.name)

    def layers(self):
        bundle = self.base / "bundle"
        for filename in welcome.FILES:
            p = bundle / filename
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"fixture")
            p.chmod(0o644)
        (bundle / "gofr-welcome").chmod(0o755)
        installer = self.base / "installer"
        installer.write_bytes(b"fixture")
        installer.chmod(0o755)
        stage.stage(self.base / "layers", bundle, installer)
        return self.base / "layers/target"

    def test_reproducible_payload_contains_owned_files_only(self):
        layer = self.layers()
        a, b = self.base / "first.tar.gz", self.base / "second.tar.gz"
        package.build(layer, a)
        for p in layer.rglob("*"):
            if p.is_file() and not p.is_symlink():
                os.utime(p, (100, 200))
        package.build(layer, b)
        self.assertEqual(a.read_bytes(), b.read_bytes())
        with tarfile.open(a) as tar:
            raw = tar.extractfile(package.NAME + "/files.list").read().decode()
            names = {row.split()[-1].lstrip("/") for row in raw.splitlines()}
            self.assertEqual(names, {p.relative_to(layer).as_posix() for p in layer.rglob("*")
                                     if not p.is_dir()})
            self.assertEqual(len(tar.getmembers()), len(names) + 1)
            self.assertIn("%config(noreplace) /etc/greetd/gofr.toml", raw)
            self.assertNotIn("/etc/greetd/config.toml", raw)
            self.assertNotIn("gofr-installer", raw)
            self.assertNotIn("deploy", raw)
            self.assertNotIn("/repart.d/", raw)
            self.assertTrue(all(m.mtime == m.uid == m.gid == 0 for m in tar.getmembers()))

    def test_never_package_privileged_live_artifacts_or_foreign_link(self):
        layer = self.layers()
        for name in ["usr/bin/gofr-installer", "usr/libexec/gofr-deploy",
                     "usr/lib/gofr/live-system", "etc/greetd/config.toml",
                     "usr/share/polkit-1/rules.d/50-gofr-test-install.rules"]:
            p = layer / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("not installed")
            with self.subTest(file=name), self.assertRaises(ValueError):
                package.build(layer, self.base / "invalid.tar.gz")
            p.unlink()
        (layer / "usr/bin/other").symlink_to("/etc/passwd")
        with self.assertRaises(ValueError):
            package.build(layer, self.base / "linked.tar.gz")

    def test_stale_or_writable_prepared_file_is_never_silently_reused(self):
        src = self.base / "profiles"
        src.mkdir()
        p = src / "strata.json"
        p.write_text("A")
        p.chmod(0o644)
        with mock.patch.object(prepared, "ROOT", self.base):
            a = prepared.inventory("profiles")
            prepared.verify(a, prepared.inventory("profiles"))
            p.write_text("B")
            with self.assertRaisesRegex(ValueError, "stale"):
                prepared.verify(a, prepared.inventory("profiles"))
            p.chmod(0o666)
            with self.assertRaisesRegex(ValueError, "writable"):
                prepared.inventory("profiles")
            p.unlink()
            p.symlink_to(ROOT / "LICENSE")
            with self.assertRaisesRegex(ValueError, "link"):
                prepared.inventory("profiles")
