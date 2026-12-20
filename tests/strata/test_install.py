# SPDX-License-Identifier: MIT
"""Never passes a fixture device path to a subprocess."""
from pathlib import Path
from unittest import TestCase, mock
from common import SETUP, module
import contextlib
import hashlib
import json
import io
import tempfile

d = module("deploy", SETUP / "install.py")
VALID = {"name": "vda", "serial": "GOFR-TEST-01", "type": "disk", "size": 48 * d.GIB,
         "ro": False, "rm": False, "pttype": None, "fstype": None, "mountpoints": [None],
         "maj:min": "253:0"}
PLAN = {"serial": VALID["serial"], "path": "/dev/vda", "size": VALID["size"], "token": "opaque"}
REQ = {"name": "person", "secret": "never a real password", "locale": "en_US.UTF-8",
       "layout": "gb", "zone": "UTC", "token": PLAN["token"], "serial": PLAN["serial"],
       "consent": True}
PROFILE = {"kernel": "6.18.1-200.fc45.x86_64", "session": "strata",
           "boot_order": ["0001"], "unpacked_bytes": 6 * d.GIB}
FS = "e1f25877-49e1-4fb1-aa71-f982b76836f5"
GUID = "3fb077ee-17f5-4de6-a6a8-42856ed0d3d4"


class InstallTests(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.calls = []
        self.events = []
        self.run = mock.Mock(side_effect=self.fake)
        self.messages = []
        def collect(event, **kw):
            self.events.append(event)
            self.messages.append(dict(event=event, **kw))
        patcher = mock.patch.multiple(d, run=self.run, RUNTIME=self.root,
                                      TRACE=self.root / "trace", REVIEW=self.root / "review",
                                      STAGE=None, WRITE_STARTED=False, RECORDING=False,                                       verify_blank=mock.Mock(), emit=collect)
        patcher.start()
        self.addCleanup(patcher.stop)

    def fake(self, *args, data=None):
        self.calls.append(args)
        if args[0] == "objcopy":
            Path(args[2].split("=", 1)[1]).write_bytes((self.root / "etc/kernel/cmdline").read_bytes() + b"\0")
            Path(args[-1]).touch()
        if args[0] == "chroot" and args[-1].endswith("chpasswd"):
            self.assertEqual(data, f"{REQ['name']}:{REQ['secret']}\n")
        if args == ("efibootmgr", "--verbose"):
            if not any(c[:2] == ("efibootmgr", "--create") for c in self.calls):
                return "BootOrder: 0001"
            return (f"BootOrder: 0009,0001\nBoot0009* GOFR systemd-boot\tHD(1,GPT,{GUID},"
                    r"0x80,0x1000)/File(\EFI\systemd\systemd-bootx64.efi)")
        return ""

    def test_only_tagged_empty_virtual_disks(self):
        self.assertTrue(d.eligible(VALID))
        for key in VALID:
            reduced = dict(VALID)
            del reduced[key]
            with self.subTest(missing=key):
                self.assertFalse(d.eligible(reduced))
        for key, val in (("name", "sda"), ("name", "nvme0n1"), ("name", "../../dev/vda"),
                         ("name", "vda1"), ("type", "part"), ("rm", True), ("ro", True),
                         ("size", 24 * d.GIB), ("size", 513 * d.GIB), ("size", "48G"),
                         ("serial", "GOFR-TEST-"), ("serial", "unrelated"),
                         ("children", [{}]), ("pttype", "gpt"), ("fstype", "crypto_LUKS"),
                         ("mountpoints", ["/"]), ("maj:min", "unknown")):
            with self.subTest(key=key, value=val):
                self.assertFalse(d.eligible({**VALID, key: val}))

    def test_fedora_zram_swap_does_not_hide_only_disk(self):
        self.assertEqual(d.candidate([VALID, {"name": "zram0", "type": "disk"}]), VALID)
        with self.assertRaisesRegex(d.Stop, "no-target"):
            d.candidate([VALID, {"name": "vdb", "type": "disk"}])

    def test_no_ambiguous_target(self):
        for devices in ([], [VALID, VALID], [VALID, dict(VALID, name="sda")]):
            with self.subTest(devices=devices), mock.patch.object(
                    d, "run", return_value=json.dumps({"blockdevices": devices})):
                with self.assertRaisesRegex(d.Stop, "no-target"):
                    d.probe(PROFILE)

    def test_blank_vm_disk_must_be_zero_through_final_byte(self):
        data = bytes(4 * 1024 * 1024 + 1)
        d.verify_zeroes(io.BytesIO(data), len(data))
        for bad in (data[:-1], data + b"\0", data[:-1] + b"\x01", b"!" + data[1:]):
            with self.assertRaises(d.Stop):
                d.verify_zeroes(io.BytesIO(bad), len(data))

    def test_parameters_are_closed_and_credentials_validated(self):
        d.validate_input(REQ, PLAN)
        for k, val in (("name", "root"), ("name", "-rf"), ("name", "X"), ("path", "/dev/sda"),
                       ("secret", "too-short"), ("secret", "one line\ntwo lines"),
                       ("secret", " " * 12), ("secret", "a:b cdefghijkl"), ("consent", 1),
                       ("consent", False), ("serial", "GOFR-TEST-02"), ("token", "expired"),
                       ("zone", "../../passwd"), ("locale", "a\nb"), ("layout", "unknown")):
            with self.subTest(k=k, value=val), self.assertRaises(d.Stop):
                d.validate_input({**REQ, k: val}, PLAN)

    def test_untrusted_payload_or_duplicate_account_blocks_first_write(self):
        payload = self.root / "target.sqfs"
        payload.write_bytes(b"test data")
        with mock.patch.object(d, "PAYLOAD", payload):
            with self.assertRaisesRegex(d.Stop, "media"):
                d.deploy(REQ, dict(PROFILE, sha256="0" * 64), PLAN)
            self.run.assert_not_called()
            self.run.side_effect = None
            self.run.return_value = "person:x:500:500:Person:/home/person:/bin/bash"
            with self.assertRaisesRegex(d.Stop, "username"):
                d.deploy(REQ, dict(PROFILE, sha256=hashlib.sha256(payload.read_bytes()).hexdigest()), PLAN)
            self.assertEqual(self.run.call_count, 1)

    def test_stale_target_cannot_pass_second_check(self):
        with mock.patch.object(d, "verify_media"), mock.patch.object(d, "probe", return_value={}):
            with self.assertRaisesRegex(d.Stop, "changed-drive"):
                d.deploy(REQ, PROFILE, PLAN)
        self.assertEqual(len(self.calls), 1)
        self.assertIn("--dry-run=yes", self.calls[0])
        self.assertNotIn("partitioning", self.events)

    def test_partition_geometry_and_filesystems(self):
        parts = [{"name": "/dev/vda1", "type": "part", "fstype": "vfat", "uuid": "ABCD-0123",
                  "partlabel": "GOFR EFI", "size": 4*d.GIB, "parttype": d.ESP_TYPE,
                  "mountpoints": [None]},
                 {"name": "/dev/vda2", "type": "part", "fstype": "btrfs", "uuid": FS,
                  "partlabel": "GOFR", "size": 43*d.GIB, "parttype": d.ROOT_TYPE,
                  "mountpoints": [None]}]

        def boot_report():
            return json.dumps({"blockdevices": [{"name": "/dev/vda", "pttype": "gpt", "children": parts}]})
        self.run.side_effect = ["", boot_report(), GUID]
        self.assertEqual(d.check_partitions("/dev/vda"), ("ABCD-0123", FS, GUID))
        for n, key, bad in [(0, "partlabel", "OTHER"), (0, "size", 3*d.GIB),
                            (1, "parttype", d.ESP_TYPE), (1, "size", d.GIB)]:
            with self.subTest(n=n, key=key), mock.patch.dict(parts[n], {key: bad}):
                self.run.side_effect = ["", boot_report()]
                with self.assertRaisesRegex(d.Stop, "partitions"):
                    d.check_partitions("/dev/vda")
        parts[0]["mountpoints"] = ["/run/media"]
        self.run.side_effect = ["", boot_report()]
        with self.assertRaisesRegex(d.Stop, "partitions"):
            d.check_partitions("/dev/vda")
        esp = (SETUP / "live/repart.d/10-esp.conf").read_text()
        self.assertIn("SizeMaxBytes=4G", esp)
        self.assertIn("SizeMinBytes=4G", esp)
        self.assertIn("Format=btrfs", (SETUP / "live/repart.d/20-root.conf").read_text())

    def fixture(self):
        root = self.root
        for rel in ("etc/greetd", "usr/share/zoneinfo", "efi/loader", "run",
                    "efi/EFI/Linux", "efi/EFI/systemd", "efi/EFI/BOOT"):
            (root / rel).mkdir(parents=True, exist_ok=True)
        (root / "etc/greetd/gofr.toml").write_bytes((SETUP / "greetd.toml").read_bytes())
        (root / "usr/share/zoneinfo/UTC").touch()
        kernel = root / "usr/lib/modules" / PROFILE["kernel"]
        kernel.mkdir(parents=True)
        (kernel / "vmlinuz").touch()
        (root / "efi/EFI/BOOT/BOOTX64.EFI").touch()
        (root / "efi/EFI/systemd/systemd-bootx64.efi").touch()
        uki = root / "efi/EFI/Linux" / ("linux-" + PROFILE["kernel"] + ".efi")
        uki.write_bytes(b"example")
        Path(str(uki) + ".manifest.json").write_text(json.dumps({
            "schema_version": 1, "generator": "rustyuki", "kernel_version": PROFILE["kernel"],
            "uki_sha256": hashlib.sha256(uki.read_bytes()).hexdigest()}))
        return uki

    def test_write_fixture_is_mutable_offline_and_does_not_leak_secrets(self):
        image = self.fixture()
        d.write_target(self.root, REQ, PROFILE, "ABCD-0123", FS)
        fstab = (self.root / "etc/fstab").read_text()
        for sub in (" / btrfs subvol=@,", " /home btrfs subvol=@home,", " /efi vfat"):
            self.assertIn(sub, fstab)
        self.assertEqual((self.root / "etc/vconsole.conf").read_text(), "KEYMAP=uk\n")
        self.assertEqual((self.root / "etc/gofr/keyboard").read_text(), "gb\n")
        self.assertIn("default " + image.name, (self.root / "efi/loader/loader.conf").read_text())
        self.assertIn("rw", (self.root / "etc/kernel/cmdline").read_text())
        self.assertNotIn("gofr.live", (self.root / "etc/kernel/cmdline").read_text())
        self.assertNotIn(REQ["secret"], repr(self.calls))
        rusty = next(argv for argv in self.calls if argv[0] == "rustyuki")
        self.assertEqual(rusty[rusty.index("--sysroot") + 1], str(self.root))
        ctl = next(argv for argv in self.calls if argv[0] == "bootctl")
        self.assertIn("--no-variables", ctl)
        self.assertFalse(any(x[0] == "efibootmgr" for x in self.calls))

    def test_detects_live_leak_and_changed_image(self):
        image = self.fixture()
        image.write_bytes(b"stale")
        with self.assertRaisesRegex(d.Stop, "uki"):
            d.write_target(self.root, REQ, PROFILE, "ABCD-0123", FS)
        (self.root / "etc/greetd/gofr.toml").write_text("[initial_session]\n")
        with self.assertRaisesRegex(d.Stop, "live-leak"):
            d.write_target(self.root, REQ, PROFILE, "ABCD-0123", FS)

    def test_success_only_after_dry_run_and_verified_firmware(self):
        work = self.root / "mount"
        work.mkdir()
        @contextlib.contextmanager
        def simulated_mount(*args):
            yield
        with mock.patch.object(d, "verify_media"), mock.patch.object(d, "probe", return_value=PLAN), \
                mock.patch.object(d, "mount", simulated_mount), mock.patch.object(d, "write_target"), \
                mock.patch.object(d.tempfile, "mkdtemp", return_value=str(work)), \
                mock.patch.object(d, "check_partitions", return_value=("ABCD-0123", FS, GUID)), \
                mock.patch.object(Path, "rmdir"):
            d.deploy(REQ, PROFILE, PLAN)
        repart = [c for c in self.calls if c[0] == "systemd-repart"]
        self.assertIn("--dry-run=yes", repart[0])
        self.assertIn("--dry-run=no", repart[1])
        self.assertIn("--empty=require", repart[1])
        self.assertIn("--discard=no", repart[1])
        self.assertEqual(self.events[-1], "done")
        self.assertEqual(self.calls[-1], ("efibootmgr", "--verbose"))

    def test_no_probe_with_unknown_verb(self):
        with self.assertRaisesRegex(d.Stop, "invalid-verb"):
            d.main(["install", "/dev/sda"])
        self.run.assert_not_called()

    def reviewed_request(self):
        public = {k: REQ[k] for k in d.CHOICES}
        with mock.patch.object(d, "verify_media"), mock.patch.object(d, "probe", return_value=PLAN):
            d.review(public, PROFILE, PLAN)
        self.assertEqual(self.events, ["reviewed"])
        self.assertEqual(self.messages[0]["kernel"], PROFILE["kernel"])
        self.assertEqual(self.messages[0]["unpacked"], PROFILE["unpacked_bytes"])
        self.assertIn("--dry-run=yes", self.calls[0])
        self.assertFalse(any("--create" in c or "--dry-run=no" in c for c in self.calls))
        self.assertEqual(d.REVIEW.stat().st_mode & 0o777, 0o600)
        for forbidden in ("person", "password", REQ["secret"], PLAN["serial"]):
            self.assertNotIn(forbidden, d.REVIEW.read_text())
        return dict(REQ, ticket=self.messages[0]["ticket"])

    def test_review_is_read_only_secret_free_and_required_once(self):
        with self.assertRaisesRegex(d.Stop, "invalid-input"):
            d.review(REQ, PROFILE, PLAN)
        self.run.assert_not_called()
        req = self.reviewed_request()
        accepted = req.copy()
        d.consume_review(accepted, PLAN)
        self.assertEqual(accepted, REQ)
        self.assertFalse(d.REVIEW.exists())
        with self.assertRaisesRegex(d.Stop, "new-review"):
            d.consume_review(req, PLAN)

    def test_change_or_expiry_requires_new_review(self):
        req = self.reviewed_request()
        for k, val in (("ticket", "a"*64), ("layout", "us"), ("name", "other_user"),
                       ("zone", "Europe/Berlin"), ("locale", "en_GB.UTF-8")):
            with self.subTest(key=k), self.assertRaisesRegex(d.Stop, "new-review"):
                d.consume_review({**req, k: val}, PLAN)
        now = d.time.monotonic()
        with mock.patch.object(d.time, "monotonic", return_value=now + d.TTL + 1):
            with self.assertRaisesRegex(d.Stop, "new-review"):
                d.consume_review(req, PLAN)
        self.assertFalse(d.WRITE_STARTED)

    def test_no_duplicate_keys_and_bounded_input(self):
        for bad in [b'{"name":"a","name":"b"}', b'{"k":{"k":1,"k":2}}', b"[]", b"",
                    b"x"*4097, b"not JSON", b"\xff"]:
            with self.assertRaisesRegex(d.Stop, "invalid-input"):
                d.checked_json(bad)
        self.assertEqual(d.checked_json(b'{"a":42}'), {"a": 42})

    def test_measurements_are_monotonic_and_end_at_actual_size(self):
        size = 9 * 1024 * 1024 + 1
        d.verify_zeroes(io.BytesIO(bytes(size)), size, reporting=True)
        counts = [p["completed"] for p in self.messages]
        self.assertEqual(counts, sorted(set(counts)))
        self.assertEqual(counts[-1], size)
        self.assertTrue(all(p["total"] == size and p["part"] == "blank" for p in self.messages))

    def test_failure_diagnostics_never_contain_input(self):
        d.RECORDING = True
        for step in d.PHASES:
            d.phase(step)
            if step != "done":
                d.fail("backend")
            trace = json.loads(d.TRACE.read_text())
            self.assertEqual(trace, dict(schema=1, writes_started=step != "checking",
                reason=None if step == "done" else "backend", complete=step == "done", stage=step))
        self.assertEqual(d.TRACE.stat().st_mode & 0o777, 0o644)
        self.assertNotIn(REQ["secret"], repr(self.messages))

    def test_ambiguous_or_changed_firmware_prevents_writes(self):
        for order in ("", "BootOrder: 0001\nBootNext: 0003", "BootOrder: 0001,0001",
                      "BootOrder: 1", "BootOrder: 0001\nBootOrder: 0002"):
            with self.assertRaisesRegex(d.Stop, "firmware"):
                d.firmware_order(order)
        with mock.patch.object(d, "verify_media"), mock.patch.object(d, "probe", return_value=PLAN):
            with self.assertRaisesRegex(d.Stop, "firmware"):
                d.deploy(REQ, dict(PROFILE, boot_order=["0002"]), PLAN)
        self.assertFalse(d.WRITE_STARTED)
        self.assertFalse(any("--dry-run=no" in c or "--create" in c for c in self.calls))
