# SPDX-License-Identifier: MIT
"""Unprivileged fixtures only: never run QEMU, Cargo or RustyUKI in this suite."""
from pathlib import Path
from unittest import TestCase, mock, skipIf
from common import ROOT, SETUP, module
import hashlib
import json
import os
import subprocess
import tempfile

doctor = module("doctor", "scripts/build/doctor.py")
contract = module("contract", "scripts/build/contract.py")
diagnose = module("diagnose", SETUP / "diagnose.py")
deploy = module("deploy", SETUP / "install.py")


def executable(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\nset -eu\n" + body + "\n")
    path.chmod(0o700)


class Fixtures(TestCase):
    def setUp(self):
        base = tempfile.TemporaryDirectory()
        self.addCleanup(base.cleanup)
        self.tmp = Path(base.name)
        self.env = dict(os.environ, PATH=str(self.tmp / "bin") + os.pathsep + os.defpath)


class Inputs(Fixtures):
    def test_builder_independent_of_guest_or_store(self):
        release = self.tmp / "fedora-release"
        release.write_text("Fedora Linux release 45 (Test)")
        with mock.patch.object(doctor, "RELEASE", release), \
             mock.patch.object(doctor.platform, "machine", return_value="x86_64"), \
             mock.patch.object(doctor, "rpm_matches", return_value=True), \
             mock.patch.object(doctor, "has_commit", return_value=True), \
             mock.patch.object(doctor.shutil, "which", side_effect=lambda x: not x.startswith("qemu")), \
             mock.patch.object(doctor.subprocess, "run", return_value=mock.Mock(returncode=0)):
            self.assertTrue(all(doctor.report().values()))
        packages = contract.dnf_args(contract.read())
        self.assertIn("dnf5", packages)
        self.assertNotIn("strata-appstore", packages)
        self.assertIn("strata-shell", (ROOT / "packaging/gofr-strata-system/gofr-strata-system.spec").read_text())

    def test_digest_checks_bytes_not_name(self):
        rpm = self.tmp / "strata-shell.rpm"
        rpm.write_bytes(b"fixture")
        pin = hashlib.sha256(b"fixture").hexdigest()
        self.assertTrue(doctor.rpm_matches(rpm, pin))
        link = self.tmp / "copy"
        link.symlink_to(rpm)
        self.assertFalse(doctor.rpm_matches(link, pin))
        rpm.write_bytes(b"different")
        self.assertFalse(doctor.rpm_matches(rpm, pin))

    def test_only_local_exact_commit(self):
        def git(*args):
            return subprocess.check_output(["git", "-C", self.tmp, *args], text=True).strip()
        git("init", "--quiet")
        git("-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
            "-c", "commit.gpgSign=false", "commit", "--allow-empty", "-qm", "Fixture")
        pin = git("rev-parse", "HEAD")
        self.assertTrue(doctor.has_commit(self.tmp, pin))
        self.assertFalse(doctor.has_commit(self.tmp, "0" * 40))
        self.assertFalse(doctor.has_commit(self.tmp, "HEAD"))
        nested = self.tmp / "nested"
        nested.mkdir()
        self.assertFalse(doctor.has_commit(nested, pin))

    def test_rpm_and_profile_must_agree(self):
        p = contract.read()
        p["inputs"]["rustyuki_commit"] = "0" * 40
        with self.assertRaisesRegex(ValueError, "pins disagree"):
            contract.gate(p)

    def test_installer_requires_new_cli_before_probing(self):
        with mock.patch.object(deploy, "run", side_effect=["--sysroot", "--kernel-version",
                                                         "--kernel-version", "--trial"]) as run:
            deploy.require_rustyuki()
            self.assertTrue(all(c.args[-1] == "--help" for c in run.call_args_list))
        for failure in ("", subprocess.CalledProcessError(2, ["rustyuki"])):
            with mock.patch.object(deploy, "run", side_effect=["--sysroot", "--kernel-version", failure]):
                with self.assertRaisesRegex(deploy.Stop, "uki-cli"):
                    deploy.require_rustyuki()

    def test_session_proof_matched_to_active_wayland_layer(self):
        env = {"XDG_RUNTIME_DIR": str(self.tmp), "WAYLAND_DISPLAY": "wayland-2",
               "GOFR_KIOSK_SOCKET": "gofr-host-123"}
        receipt = self.tmp / "gofr-ready-gofr-host-123"
        data = dict(display="wayland-2", outer="gofr-host-123", live=True,
                    backend="weston-drm-kiosk", started=["/usr/bin/gofr-installer"])
        receipt.write_text(json.dumps(data))
        self.assertEqual(diagnose.session_receipt(env, True), data)
        self.assertFalse(diagnose.session_receipt(env, False))
        self.assertFalse(diagnose.session_receipt({}, True))
        for value in ([], dict(data, display=data["outer"]), dict(data, backend="unknown"),
                      dict(data, started="/usr/bin/gofr-installer")):
            receipt.write_text(json.dumps(value))
            self.assertFalse(diagnose.session_receipt(env, True))

    def test_boot_observation_is_not_the_saved_preference(self):
        data = {"backend": "direct", "active": "systemd-boot", "running_kernel": os.uname().release}
        with mock.patch.object(diagnose, "output", side_effect=[
                json.dumps(data), json.dumps(dict(data, active=None)),
                json.dumps(dict(data, running_kernel="stale")), "", "not-json"]) as read:
            self.assertTrue(diagnose.route_observed())
            for _ in range(4):
                self.assertFalse(diagnose.route_observed())
            self.assertTrue(all(c.args == ("/usr/libexec/gofr-boot-choice", "status")
                                for c in read.call_args_list))

    def test_packaging_gate_refuses_empty_test_selection_and_missing_update(self):
        verify = ROOT / "packaging/strata-rustyuki/verify-rustyuki.sh"
        # Test doubles prove the gate's plumbing, NOT the Rust implementation.
        cargo = self.tmp / "bin/cargo"
        executable(cargo, "exit 0")
        cli = self.tmp / "target/release/rustyuki"
        executable(cli, "exit 1")
        def gate():
            return subprocess.run(["bash", verify], cwd=self.tmp, env=self.env,
                                  text=True, capture_output=True)
        self.assertIn("Missing RustyUKI test:", gate().stderr)
        names = [s.strip() for s in verify.read_text().splitlines() if "::tests::" in s]
        self.assertEqual(len(names), 4)
        executable(cargo, """test "$CARGO_NET_OFFLINE" = true
test "$1 $2 $3 $4 $5" = "test --frozen --release --lib --"
if [ "$6" = "--exact" ]; then test "$#" = 10; exit; fi
test "$6" = "--list"
""" + "\n".join("echo '" + s + ": test'" for s in names))
        hook = self.tmp / "packaging/90-rustyuki.install"
        hook.parent.mkdir()
        hook.write_text("kernel-update --kernel-version")
        help_text = "echo '--kernel-version --trial --sysroot'"
        executable(cli, 'case "$*" in *kernel-update*) exit 1;; esac\n' + help_text)
        self.assertNotEqual(gate().returncode, 0)
        executable(cli, help_text)
        result = gate()
        self.assertEqual(result.returncode, 0, result.stderr)


class Guest(Fixtures):
    def setUp(self):
        super().setUp()
        self.script = self.tmp / "scripts/test/strata-vm.sh"
        self.script.parent.mkdir(parents=True)
        self.fw = self.tmp / "fw"
        self.fw.mkdir()
        script = (ROOT / "scripts/test/strata-vm.sh").read_text()
        self.script.write_text(script.replace("/usr/share/edk2/ovmf/", "fw/")
                               .replace("/usr/share/OVMF/", "fw/"))
        self.iso = self.tmp / "out/gofr-45-strata-live-x86_64.iso"
        self.vm = self.tmp / "out/strata-vm"
        self.code = self.fw / "OVMF_CODE.fd"
        self.code.write_bytes(b"firmware fixture")
        self.vars = self.fw / "OVMF_VARS.fd"
        self.vars.write_bytes(b"blank variables fixture")
        executable(self.tmp / "bin/qemu-system-x86_64", 'printf "%s\\n" "$@" > args')
        executable(self.tmp / "bin/qemu-img", '''
case "$1" in
    create) test "$4" = out/strata-vm/test.qcow2; echo fixture > "$4" ;;
    info) echo '{"format":"qcow2","virtual-size":51539607552}' ;;
    *) exit 1 ;;
esac''')

    def launch(self, mode, ok=True):
        p = subprocess.run(["bash", self.script, mode], text=True, capture_output=True, env=self.env)
        self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
        return p.stdout

    def test_guest_does_not_require_builder_or_mix_firmware_pairs(self):
        self.launch("--doctor")
        self.vars.rename(self.fw / "OVMF_VARS_4M.fd")
        self.launch("--doctor", False)
        self.assertFalse(self.vm.exists())

    def test_two_plans_private_storage_and_no_media_on_second_boot(self):
        live = self.launch("--plan")
        installed = self.launch("--plan-installed")
        self.assertIn("media=cdrom", live)
        self.assertNotIn(".iso", installed)
        for plan in (live, installed):
            for arg in ("-nic none", "-no-reboot", "serial=GOFR-TEST-01", "out/strata-vm/test.qcow2",
                        "out/strata-vm/OVMF_VARS.fd", "-serial file:"):
                self.assertIn(arg, plan)
        self.assertFalse((self.tmp / "out").exists())
        self.assertFalse((self.tmp / "args").exists())

    @skipIf(os.geteuid() == 0, "VM launcher refuses root, including test doubles")
    def test_private_firmware_pair_and_unique_logs_across_restarts(self):
        self.iso.parent.mkdir()
        self.iso.write_bytes(b"iso fixture")
        digest = hashlib.sha256(self.iso.read_bytes()).hexdigest()
        checksum = self.iso.with_suffix(".iso.sha256")
        checksum.write_text(f"{digest}  another.iso\n")
        self.launch("--live", False)
        self.assertFalse(self.vm.exists())
        checksum.write_text(f"{digest}  {self.iso.name}\n")
        self.launch("--live")
        self.launch("--live", False)
        (self.vm / "OVMF_VARS.fd").write_bytes(b"X" * self.vars.stat().st_size)
        self.launch("--installed")
        self.assertNotIn(".iso", (self.tmp / "args").read_text())
        self.assertEqual(len(list(self.vm.glob("serial-*.log"))), 2)
        self.assertTrue((self.vm / "OVMF_VARS.fd").read_bytes().startswith(b"X"))
        self.code.write_bytes(b"new firmware")
        self.launch("--installed", False)
        self.assertEqual(len(list(self.vm.glob("serial-*.log"))), 2)
