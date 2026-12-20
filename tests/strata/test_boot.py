# SPDX-License-Identifier: MIT
"""Filesystem fixtures and simulated firmware. Never call real boot utilities."""
from copy import deepcopy
from pathlib import Path
from unittest import TestCase, mock
from common import SETUP, module
import hashlib
import json
import os
import tempfile
import tomllib

b = module("boot", SETUP / "boot.py")
CFG = (SETUP / "config.toml").read_bytes()
GUID = "ad93674a-01e5-4ad2-b073-7a388803efaa"
K = "6.18.1-200.fc45.x86_64"
NEW = "6.18.2-200.fc45.x86_64"


def entry(label, path, guid=GUID):
    return f"{label}\tHD(1,GPT,{guid},0x800,0x10000)/File({path})"


def manager():
    return entry("GOFR systemd-boot", b.MANAGER)


def direct(version):
    return entry("Linux UKI " + version, rf"\EFI\Linux\linux-{version}.efi")


class TestSyntax(TestCase):
    def test_configuration_preserves_comments_and_unrelated_data(self):
        data = CFG.replace(b'backend = "systemd-boot"', b"backend = 'systemd-boot'  # chosen")
        data += b'[test]\nbackend="systemd-boot"\n'
        changed = b.replace_backend(data, b.DIRECT)
        self.assertIn(b"backend = 'direct'  # chosen", changed)
        self.assertEqual(tomllib.loads(changed.decode())["test"]["backend"], b.SD)
        self.assertEqual(b.replace_backend(changed, b.SD), data)

    def test_rejects_unsupported_or_ambiguous_toml(self):
        for original, replacement in ((b"/efi/EFI/Linux", b"/boot/EFI/Linux"),
                                      (b"keep_backup = true", b"keep_backup = false"),
                                      (b'[bootloader]', b'["bootloader"]')):
            with self.subTest(original=original), self.assertRaises(b.Refused):
                b.replace_backend(CFG.replace(original, replacement), b.DIRECT)

    def test_parse_verified_esp_and_foreign_entries(self):
        report = f"BootCurrent: 0001\nBootOrder: 0001,abcd\nBoot0001* {manager()}\nBootabcd* Windows"
        fw = b.parse_fw(report)
        self.assertEqual(fw["order"], ["0001", "ABCD"])
        self.assertEqual(b.match_entries(fw, GUID, K), {b.SD: "0001"})
        fw["entries"]["0004"] = direct(K).replace(GUID, GUID[::-1])
        with self.assertRaisesRegex(b.Refused, "foreign-entry"):
            b.match_entries(fw, GUID, K)
        fw["entries"]["0004"] = manager()
        with self.assertRaisesRegex(b.Refused, "duplicate"):
            b.match_entries(fw, GUID, K)

    def test_compact_efi_paths_are_tied_to_exact_binary(self):
        value = direct(K).replace("/File(", "/").removesuffix(")")
        fw = {"entries": {"0001": manager(), "0002": value}}
        self.assertEqual(b.match_entries(fw, GUID, K)[b.DIRECT], "0002")
        fw["entries"]["0002"] += ".bak"
        with self.assertRaisesRegex(b.Refused, "foreign-entry"):
            b.match_entries(fw, GUID, K)

    def test_parse_rejects_missing_duplicated_or_malformed_firmware(self):
        for line in ["BootOrder: 0001", "BootCurrent: 0001\nBootOrder: 0001,0001",
                     "BootCurrent: 1234\nBootOrder: 0001", "BootCurrent: 0001\nBootOrder: 0001\nBootNext: 1"]:
            with self.subTest(line=line), self.assertRaises(b.Refused):
                b.parse_fw(line + "\nBoot0001* Linux")

    def test_live_deny_precedes_both_read_and_mutate(self):
        with mock.patch.object(b, "live", return_value=True), mock.patch.object(b, "call") as call:
            for argv in (["status"], ["confirm"], ["trial", b.DIRECT], ["kernel-add", K]):
                with self.assertRaisesRegex(b.Refused, "live"):
                    b.main(argv)
            call.assert_not_called()

    def test_hash_requires_real_manifest_and_expected_kernel(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            (p / "EFI/Linux").mkdir(parents=True)
            (p / "EFI/systemd").mkdir()
            (p / "EFI/systemd/systemd-bootx64.efi").touch()
            (p / "config").write_bytes(CFG)
            (p / "SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c").write_bytes(bytes(5))
            img = p / f"EFI/Linux/linux-{K}.efi"
            img.write_bytes(b"test binary")
            m = {"schema_version": 1, "generator": "rustyuki",
                 "kernel_version": K, "uki_sha256": b.digest(img)}
            Path(str(img) + ".manifest.json").write_text(json.dumps(m))
            with mock.patch.multiple(b, CONFIG=p / "config", ESP=p, EFI=p, trusted=mock.Mock(),
                                     call=mock.Mock(side_effect=["vfat", GUID, "--trial", "--kernel-version",
                                                                  "vfat", GUID])), \
                    mock.patch.object(Path, "is_mount", return_value=True):
                self.assertEqual(b.inspect(K)[1]["sha"], b.digest(img))
                img.write_bytes(b"different binary")
                with self.assertRaisesRegex(b.Refused, "unmanaged"):
                    b.inspect(K)

    def test_atomic_write_preserves_mode(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "config"
            p.write_bytes(CFG)
            p.chmod(0o640)
            b.atomic(p, b"new", preserve=True)
            self.assertEqual(p.stat().st_mode & 0o777, 0o640)
            self.assertEqual(p.read_bytes(), b"new")
            self.assertEqual(list(p.parent.iterdir()), [p])


class TestTransaction(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = Path(tmp.name)
        self.config = p / "config"
        self.config.write_bytes(CFG)
        self.boot = p / "boot-id"
        self.boot.write_text("initial")
        self.kernel = K
        self.health = "running"
        self.calls = []
        self.original_call = b.call
        self.fw = {"current": "0001", "order": ["0001", "0002", "0003"], "once": None,
                   "entries": {"0001": manager(), "0002": "Windows", "0003": "Other"}}
        self.vars = {"LoaderEntrySelected": "linux-" + K + ".efi"}
        patcher = mock.patch.multiple(b, CONFIG=self.config, STATE=p, PENDING=p / "pending.json",
                                      BOOT_ID=self.boot, OBSERVED=p / "route.json", ESP=p,
                                      running_kernel=lambda: self.kernel, healthy=lambda: self.health == "running",
                                      firmware=lambda: deepcopy(self.fw),
                                      efi_value=self.vars.get, inspect=self.inspect, call=self.call,
                                      trusted=mock.Mock(), live=lambda: False,
                                      loader_file_default=lambda: "linux-" + K + ".efi")
        patcher.start()
        self.addCleanup(patcher.stop)

    def inspect(self, version=None):
        k = version or self.kernel
        data = self.config.read_bytes()
        return data, {"kernel": k, "guid": GUID, "sha": "sha-" + k,
                      "cfg": hashlib.sha256(data).hexdigest()}

    def call(self, *args):
        self.calls.append(args)
        if args[0] == b.RUSTY:
            target, action = args[2:4]
            if action in ("kernel-update", "activate"):
                version = args[5]
                self.assertEqual(args[4:], ("--kernel-version", version, "--trial")
                                 if action == "activate" else ("--kernel-version", version))
                if target == b.DIRECT:
                    key = "0004" if version == K else "0005"
                    self.fw["entries"][key] = direct(version)
                    self.fw["once"] = key
                else:
                    self.vars["LoaderEntryOneShot"] = "linux-" + version + ".efi"
                    if action == "activate":
                        self.vars["LoaderConfigTimeoutOneShot"] = "3"
            else:
                self.assertEqual(action, "confirm")
                if target == b.DIRECT:
                    n = self.fw["current"]
                    self.fw["order"] = [n] + [x for x in self.fw["order"] if x != n]
        elif args[0] == b.EFIBOOT:
            if args[1] == "--bootnext":
                self.fw["once"] = args[2]
            elif args[1] == "--bootorder":
                self.fw["order"] = args[2].split(",")
            else:
                self.assertEqual(args[1], "--delete-bootnext")
                self.fw["once"] = None
        elif args[0] == b.BOOTCTL:
            key = {"set-default": "LoaderEntryDefault", "set-oneshot": "LoaderEntryOneShot",
                   "set-timeout-oneshot": "LoaderConfigTimeoutOneShot"}[args[1]]
            self.vars[key] = args[2] or None
        else:
            self.assertEqual(args, ("/usr/bin/systemctl", "is-system-running"))
            return self.health

    def restart(self, version=K):
        self.boot.write_text(self.boot.read_text() + "+")
        self.fw["current"] = self.fw["once"] or self.fw["order"][0]
        self.fw["once"] = None
        self.kernel = version
        self.vars["LoaderEntrySelected"] = self.vars.pop("LoaderEntryOneShot", None)
        self.vars.pop("LoaderConfigTimeoutOneShot", None)

    def choose_direct(self):
        self.assertEqual(b.trial(b.DIRECT), "armed")
        self.restart()
        self.assertEqual(b.confirm(), "saved")

    def test_direct_and_back_preserve_other_operating_systems(self):
        state = b.main(["status"])
        self.assertEqual(state["backend"], b.SD)
        self.assertIsNone(state["active"])
        self.assertFalse(state["can_trial"])
        self.assertEqual(state["reason"], "unobserved")
        self.assertFalse(self.calls)
        self.assertEqual(b.trial(b.DIRECT), "armed")
        self.assertEqual(b.main(["status"])["pending"], b.DIRECT)
        self.assertEqual(self.config.read_bytes(), CFG)
        self.assertEqual(self.fw["order"], ["0001", "0002", "0003"])
        with self.assertRaisesRegex(b.Refused, "restart-first"):
            b.confirm()
        self.restart()
        self.assertEqual(b.confirm(), "saved")
        self.assertEqual(self.fw["order"], ["0004", "0001", "0002", "0003"])
        self.assertEqual(b.config(self.config.read_bytes()), b.DIRECT)
        self.assertEqual(b.trial(b.SD), "armed")
        self.assertEqual(self.fw["once"], "0001")
        self.restart()
        self.assertEqual(b.confirm(), "saved")
        self.assertEqual(self.fw["order"], ["0001", "0004", "0002", "0003"])
        self.assertEqual(self.config.read_bytes(), CFG)
        self.assertFalse(b.PENDING.exists())

    def test_block_other_trials_and_foreign_oneshot(self):
        self.fw["once"] = "0002"
        with self.assertRaisesRegex(b.Refused, "foreign-oneshot"):
            b.trial(b.DIRECT)
        self.assertFalse(self.calls)
        self.fw["once"] = None
        b.trial(b.DIRECT)
        with self.assertRaisesRegex(b.Refused, "pending"):
            b.trial(b.DIRECT)
        self.fw["once"] = "0002"
        with self.assertRaisesRegex(b.Refused, "foreign-oneshot"):
            b.abandon()
        self.assertEqual(self.fw["once"], "0002")
        self.assertTrue(b.PENDING.exists())

    def test_discard_does_not_delete_any_boot_entry(self):
        b.trial(b.DIRECT)
        self.assertEqual(b.abandon(), "discarded")
        self.assertEqual(self.config.read_bytes(), CFG)
        self.assertIsNone(self.fw["once"])
        self.assertIn("0004", self.fw["entries"])
        self.choose_direct()
        b.trial(b.SD)
        b.abandon()
        self.assertIsNone(self.vars["LoaderEntryOneShot"])
        self.assertIsNone(self.vars["LoaderConfigTimeoutOneShot"])

    def test_wrong_boot_wrong_image_bad_health_and_config_change(self):
        b.trial(b.DIRECT)
        self.restart()
        self.fw["current"] = "0001"
        with self.assertRaisesRegex(b.Refused, "wrong-boot"):
            b.confirm()
        self.fw["current"] = "0004"
        self.health = "degraded"
        with self.assertRaisesRegex(b.Refused, "unhealthy"):
            b.confirm()
        self.health = "running"
        self.kernel = NEW
        with self.assertRaisesRegex(b.Refused, "changed"):
            b.confirm()
        self.kernel = K
        self.config.write_bytes(CFG + b"\n")
        with self.assertRaisesRegex(b.Refused, "changed"):
            b.confirm()
        self.assertFalse(any("confirm" in args for args in self.calls))

    def test_rollback_on_config_failure(self):
        b.trial(b.DIRECT)
        self.restart()
        save = b.atomic

        def fail_config(path, data, **kwargs):
            if path == self.config:
                raise OSError("read-only")
            save(path, data, **kwargs)
        with mock.patch.object(b, "atomic", side_effect=fail_config), self.assertRaises(OSError):
            b.confirm()
        self.assertEqual(self.fw["order"], ["0001", "0002", "0003"])
        self.assertEqual(b.read_pending()["phase"], "armed")
        self.assertEqual(self.config.read_bytes(), CFG)

    def test_interrupted_arming_leaves_recovery_record(self):
        with mock.patch.object(b, "call", side_effect=OSError("forced")), self.assertRaises(OSError):
            b.trial(b.DIRECT)
        self.assertEqual(b.read_pending()["phase"], "preparing")
        self.assertEqual(b.abandon(), "discarded")

    def test_new_kernel_manager_and_direct(self):
        b.trial(b.SD, NEW)
        self.assertEqual(b.main(["status"])["kernel"], NEW)
        self.assertIsNone(self.fw["once"])
        self.restart(NEW)
        b.confirm()
        self.assertEqual(self.vars["LoaderEntryDefault"], "linux-" + NEW + ".efi")
        self.assertEqual(self.config.read_bytes(), CFG)

    def test_new_kernel_direct_uses_bootnext_before_promotion(self):
        self.choose_direct()
        b.trial(b.DIRECT, NEW)
        self.assertEqual(self.fw["once"], "0005")
        self.assertEqual(self.fw["order"][0], "0004")
        self.restart(NEW)
        b.confirm()
        self.assertEqual(self.fw["order"][:2], ["0005", "0004"])
        self.assertEqual(b.config(self.config.read_bytes()), b.DIRECT)

    def test_wildcard_default_not_safe_for_update(self):
        self.vars["LoaderEntryDefault"] = "linux-*.efi"
        with self.assertRaisesRegex(b.Refused, "unpinned-default"):
            b.trial(b.SD, NEW)
        self.assertFalse(self.calls)

    def test_kernel_add_not_available_through_polkit(self):
        with mock.patch.object(os, "geteuid", return_value=0), mock.patch.dict(os.environ, PKEXEC_UID="1000"):
            with self.assertRaisesRegex(b.Refused, "invalid-verb"):
                b.main(["kernel-add", NEW])
        self.assertFalse(self.calls)

    def test_status_projects_only_a_verified_matching_boot(self):
        b.observe()
        initial = b.main(["status"])
        self.assertEqual(initial["active"], b.SD)
        self.assertTrue(initial["can_trial"])
        self.assertFalse(self.calls)
        b.trial(b.DIRECT)
        pending = b.status()
        self.assertEqual(pending["reason"], "restart-first")
        self.assertFalse(pending["ready"])
        self.assertNotEqual(initial["revision"], pending["revision"])
        self.restart()
        self.assertEqual(b.status()["reason"], "unobserved")
        b.observe()
        self.assertNotIn(GUID, b.OBSERVED.read_text())
        ready = b.main(["status"])
        self.assertEqual(ready["active"], b.DIRECT)
        self.assertEqual(ready["backend"], b.SD)
        self.assertTrue(ready["ready"])
        self.assertFalse(ready["can_trial"])
        self.assertIsNone(ready["reason"])
        self.assertEqual(self.calls[-1][3], "activate")
        self.health = "degraded"
        self.assertEqual(b.status()["reason"], "unhealthy")
        self.assertFalse(b.status()["ready"])
        self.health = "running"
        self.config.write_bytes(CFG + b"\n")
        self.assertEqual(b.status()["reason"], "changed")

    def test_authorized_dialog_only_changes_the_reviewed_trial(self):
        b.observe()
        old = b.status()["revision"]
        with mock.patch.object(os, "geteuid", return_value=0), mock.patch.dict(os.environ, PKEXEC_UID="1000"):
            for argv in (["observe"], ["confirm"], ["trial", b.SD], ["discard", "old"]):
                with self.assertRaisesRegex(b.Refused, "invalid-verb"):
                    b.main(argv)
            self.assertEqual(b.main(["trial", b.DIRECT, old]), {"result": "armed"})
            with self.assertRaisesRegex(b.Refused, "stale"):
                b.main(["discard", old])
            rev = b.status()["revision"]
            with self.assertRaisesRegex(b.Refused, "restart-first"):
                b.main(["confirm", rev])
            b.main(["discard", rev])
            b.main(["trial", b.DIRECT, b.status()["revision"]])
            with self.assertRaisesRegex(b.Refused, "stale"):
                b.main(["discard", rev])
            self.restart()
            b.observe()
            self.assertEqual(b.main(["confirm", b.status()["revision"]]), {"result": "saved"})
            self.assertEqual(b.status()["backend"], b.DIRECT)

    def test_observer_rejects_wrong_loader_and_detects_fallback(self):
        self.vars["LoaderEntrySelected"] = "foreign.efi"
        with self.assertRaisesRegex(b.Refused, "wrong-boot"):
            b.observe()
        self.assertFalse(b.OBSERVED.exists())
        self.vars["LoaderEntrySelected"] = "linux-" + K + ".efi"
        b.trial(b.DIRECT)
        self.restart()
        self.fw["current"] = "0001"
        self.vars["LoaderEntrySelected"] = "linux-" + K + ".efi"
        b.observe()
        status = b.status()
        self.assertEqual(status["reason"], "wrong-boot")
        self.assertFalse(status["ready"])

    def test_foreign_one_shot_never_cleared_or_promoted(self):
        self.choose_direct()
        b.trial(b.SD)
        before = deepcopy(self.fw)
        self.vars["LoaderEntryOneShot"] = "other.efi"
        with self.assertRaisesRegex(b.Refused, "foreign-oneshot"):
            b.abandon()
        self.assertEqual(before, self.fw)
        self.vars["LoaderEntryOneShot"] = "linux-" + K + ".efi"
        self.restart()
        self.vars["LoaderEntryOneShot"] = "other.efi"
        with self.assertRaisesRegex(b.Refused, "foreign-oneshot"):
            b.confirm()
        self.assertEqual(self.vars["LoaderEntryOneShot"], "other.efi")

    def test_kernel_trial_needs_exact_managed_image_and_clean_order(self):
        b.trial(b.SD, NEW)
        self.restart(NEW)
        b.observe()
        self.assertTrue(b.status()["ready"])
        self.fw["order"] = ["0001", "0003", "0002"]
        b.observe()
        self.assertEqual(b.status()["reason"], "changed")
        self.assertFalse(b.status()["ready"])

    def test_interrupted_promotion_is_not_discardable(self):
        b.trial(b.DIRECT)
        b.journal(dict(b.read_pending(), phase="promoting"))
        self.assertEqual(b.status()["reason"], "interrupted")
        with self.assertRaisesRegex(b.Refused, "check-recovery"):
            b.abandon()
        self.assertTrue(b.PENDING.exists())

    def test_update_is_one_guarded_invocation_and_never_changes_the_manager_timeout(self):
        b.trial(b.SD, NEW)
        self.assertEqual(self.calls, [(b.RUSTY, "--backend", b.SD, "kernel-update", "--kernel-version", NEW)])
        self.assertNotIn("LoaderConfigTimeoutOneShot", self.vars)
        self.vars["LoaderConfigTimeoutOneShot"] = "3"  # scheduled elsewhere after arming
        with self.assertRaisesRegex(b.Refused, "foreign-oneshot"):
            b.abandon()
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.vars["LoaderConfigTimeoutOneShot"], "3")
        self.assertTrue(b.PENDING.exists())

    def test_direct_kernel_update_never_arms_loader_too(self):
        self.choose_direct()
        self.calls.clear()
        b.trial(b.DIRECT, NEW)
        self.assertEqual(self.calls, [(b.RUSTY, "--backend", b.DIRECT,
                                      "kernel-update", "--kernel-version", NEW)])
        self.assertIsNone(self.vars.get("LoaderEntryOneShot"))
        self.assertEqual(self.fw["once"], "0005")

    def test_update_refuses_backups_and_occupied_or_linked_paths_before_journaling(self):
        base = b.ESP / "EFI/Linux"
        base.mkdir(parents=True)
        for suffix in (".prev.efi", ".efi", ".efi.manifest.json"):
            path = base / ("linux-" + NEW + suffix)
            for linked in (False, True):
                if linked:
                    path.symlink_to("absent")
                else:
                    path.write_text("untouched")
                with self.subTest(suffix=suffix, link=linked), self.assertRaisesRegex(b.Refused, "existing"):
                    b.trial(b.SD, NEW)
                self.assertFalse(b.PENDING.exists())
                self.assertFalse(self.calls)
                path.unlink()

    def test_unarmed_failed_update_cannot_be_promoted_or_retried_blindly(self):
        with mock.patch.object(b, "call", side_effect=OSError("upstream refused after staging")):
            with self.assertRaisesRegex(OSError, "refused"):
                b.trial(b.SD, NEW)
        self.assertEqual(b.status()["reason"], "interrupted")
        self.assertFalse(b.status()["ready"])
        self.assertEqual(self.fw["order"], ["0001", "0002", "0003"])
        with self.assertRaisesRegex(b.Refused, "pending"):
            b.trial(b.SD, NEW)
        self.assertFalse(self.calls)

    def test_observed_foreign_oneshot_disables_welcome_trial(self):
        self.fw["once"] = "0002"
        b.observe()
        self.assertFalse(b.status()["can_trial"])
        self.assertEqual(b.status()["reason"], "foreign-oneshot")
        self.assertEqual(self.fw["once"], "0002")
        self.assertFalse(self.calls)

    def test_only_kernel_update_receives_dracut_time_budget(self):
        with mock.patch.object(b, "call", new=self.original_call), mock.patch.object(b.subprocess, "run") as run:
            b.call(b.RUSTY, "--backend", b.SD, "kernel-update", "--kernel-version", NEW)
            self.assertEqual(run.call_args.kwargs["timeout"], 1800)
            b.call(b.RUSTY, "activate", "--help")
            self.assertEqual(run.call_args.kwargs["timeout"], 75)
