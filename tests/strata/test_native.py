# SPDX-License-Identifier: MIT
"""No real seat, sockets, PAM, RPM install, GPU, firmware or network access."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock, skipIf
from common import module, SETUP, ROOT
import hashlib
import json
import os
import subprocess

profile = module("native_contract", "scripts/build/contract.py")
audit = module("native_audit", "scripts/build/audit-strata.py")
session = module("native_session", SETUP / "session.py")
diagnose = module("native_diagnose", SETUP / "diagnose.py")


class Scratch(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)


class Selection(Scratch):
    def setUp(self):
        super().setUp()
        self.alpha = profile.choose(profile.read(), profile.KIOSK)
        self.rpm = self.tmp / "shell.rpm"
        self.rpm.write_bytes(b"uninstalled RPM fixture")
        self.sha = hashlib.sha256(self.rpm.read_bytes()).hexdigest()
        self.metadata = ["strata-shell:x86_64", profile.SEAT_ABI + "\n",
                         "/usr/bin/strata-shell\n/usr/bin/strata-settings\n"]

    def choose(self, private=False):
        with mock.patch.object(profile.subprocess, "check_output", side_effect=self.metadata) as call:
            selected = profile.choose(self.alpha, profile.NATIVE, self.rpm, self.sha, private)
        self.assertTrue(all(c.args[0][:2] == ["rpm", "-qp"] for c in call.call_args_list))
        return selected

    def test_native_and_kiosk_are_explicit_reversible_profiles(self):
        for private in (False, True):
            selected = self.choose(private)
            self.assertEqual(selected["desktop"]["backend"], profile.NATIVE)
            self.assertEqual(selected["inputs"]["strata_sha256"], self.sha)
            self.assertEqual(selected["storage"], self.alpha["storage"])
            self.assertEqual(selected["boot"], self.alpha["boot"])
            self.assertEqual(selected["desktop"]["login"], "regreet")
            self.assertEqual(selected["desktop"]["locker"], "swaylock")
            self.assertEqual(profile.choose(selected, profile.KIOSK), self.alpha)
            self.assertEqual(self.alpha["inputs"]["strata_sha256"], profile.ALPHA_PIN)

    def test_weston_free_package_resolution_is_separate_from_authentication(self):
        native = self.choose(True)
        args = profile.dnf_args(native)
        self.assertIn("wlroots", args)
        self.assertIn("greetd", args)
        self.assertIn("greetd-selinux", args)
        self.assertIn("libseat", args)
        self.assertIn("nautilus", args)
        for name in ("cage", "weston", "weston-libs", "gnome-shell", "xwayland"):
            self.assertNotIn(name, args)
        self.assertIn("--exclude=weston*", args)
        self.assertIn("--exclude=xorg-x11-server-X*", args)
        self.assertIn("weston", profile.dnf_args(self.choose(False)))
        native["inputs"]["cage_commit"] = "1" * 40
        with self.assertRaises(ValueError):
            profile.validate(native)

    def test_old_alpha_refused_even_if_backend_field_edited(self):
        self.alpha["desktop"]["backend"] = profile.NATIVE
        with self.assertRaisesRegex(ValueError, "interchanged"):
            profile.validate(self.alpha)

    def test_bad_path_digest_and_metadata_are_rejected(self):
        symlink = self.tmp / "copy"
        symlink.symlink_to(self.rpm)
        for path, expected in [(symlink, self.sha), (Path("relative.rpm"), self.sha),
                               (self.rpm, "a" * 64), (self.rpm, profile.ALPHA_PIN)]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                profile.inspect_native(path, expected)
        for index, wrong in enumerate(["strata-shell:aarch64", "strata-managed-seat = 2",
                                       "/usr/bin/strata-shell"]):
            meta = self.metadata.copy()
            meta[index] = wrong
            with mock.patch.object(profile.subprocess, "check_output", side_effect=meta), \
                 self.assertRaises(ValueError):
                profile.inspect_native(self.rpm, self.sha)

    def test_metadata_only_preview_cannot_mutate_the_profile(self):
        data = self.choose(True)
        dest = self.tmp / "profile.json"
        dest.write_text(json.dumps(self.alpha))
        with mock.patch.object(profile, "ROOT", self.tmp):
            profile.write_profile(data, dest)
            self.assertEqual(profile.read(dest), data)
            (self.tmp / "out").mkdir()
            (self.tmp / "out/strata-prepared.json").touch()
            with self.assertRaisesRegex(ValueError, "Prepared"):
                profile.write_profile(self.alpha, dest)
            self.assertEqual(profile.read(dest), data)

    def test_private_root_rejects_stock_kiosks_or_transitive_weston(self):
        packages = audit.required_packages(True)
        audit.validate_packages(packages, True)
        for name in ("weston", "weston-libs", "libweston-14", "cage", "cage-utils",
                     "xwayland", "gdm", "gnome-session", "xorg-x11-server-Xwayland"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                audit.validate_packages(packages | {name}, True)
        self.assertNotIn("usr/bin/weston", audit.programs(True))
        self.assertIn("usr/libexec/gofr-regreet-cage", audit.programs(True))


class SourceDefault(Scratch):
    def setUp(self):
        super().setUp()
        self.shell = module("shell_input", "scripts/build/shell_input.py")
        self.p = profile.choose(profile.read(), profile.NATIVE)

    def test_source_default_needs_no_alpha_and_only_recovery_uses_weston(self):
        self.assertEqual(self.p["inputs"]["strata_tree"], profile.STRATA_TREE)
        self.assertNotIn("strata_sha256", self.p["inputs"])
        self.assertEqual(self.p["desktop"]["greeter_backend"], profile.CAGE)
        self.assertNotIn("weston", profile.dnf_args(self.p))
        recovery = profile.choose(self.p, profile.KIOSK)
        self.assertEqual(recovery["inputs"]["strata_sha256"], profile.ALPHA_PIN)
        self.assertNotIn("strata_tree", recovery["inputs"])
        self.assertIn("weston", profile.dnf_args(recovery))
        self.assertEqual(profile.choose(recovery, profile.NATIVE), self.p)

    def test_changed_or_dual_source_identity_rejected(self):
        self.p["inputs"]["strata_sha256"] = "1" * 64
        with self.assertRaises(ValueError):
            profile.validate(self.p)
        self.p["inputs"].pop("strata_sha256")
        self.p["inputs"]["strata_tree"] = "1" * 40
        with self.assertRaises(ValueError):
            profile.validate(self.p)

    def test_prepared_rpm_bound_to_source_and_seal(self):
        rpm = self.tmp / self.shell.RPM
        rpm.write_bytes(b"mock shell payload")
        sha = self.shell.digest(rpm)
        (self.tmp / "input.json").write_text(json.dumps(self.shell.pin(self.p)))
        (self.tmp / "SHA256SUMS").write_text(f"{sha}  {rpm.name}\n")
        with mock.patch.dict(self.shell.contract, {"inspect_native": mock.Mock()}):
            self.assertEqual(self.shell.verify(self.p, self.tmp), sha)
            with self.assertRaises(ValueError):
                self.shell.verify(profile.choose(self.p, profile.KIOSK), self.tmp)
            rpm.write_bytes(b"different")
            with self.assertRaises(ValueError):
                self.shell.verify(self.p, self.tmp)

    def test_extract_exact_git_tree_preserves_live_edits_symlinks_and_index(self):
        repo = self.tmp / "repo"
        repo.mkdir()
        def git(*args):
            return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()
        git("init", "-q")
        for name in ("Cargo.toml", "Cargo.lock", "src/native_session.rs", "packaging/build.sh"):
            file = repo / name
            file.parent.mkdir(exist_ok=True)
            file.write_text("stage")
        (repo / "art").symlink_to("Cargo.lock")
        git("add", ".")
        tree = git("write-tree")
        (repo / "Cargo.toml").write_text("uncommitted")
        src = self.shell.extract(repo, tree, self.tmp)
        self.assertEqual((src / "Cargo.toml").read_text(), "stage")
        self.assertEqual((repo / "Cargo.toml").read_text(), "uncommitted")
        self.assertEqual((src / "art").readlink(), Path("Cargo.lock"))
        self.assertEqual(git("write-tree"), tree)


class Managed(Scratch):
    def setUp(self):
        super().setUp()
        self.identity = "gofr-native-" + "a" * 24
        self.receipt = self.tmp / ("gofr-ready-" + self.identity)
        self.env = dict(XDG_RUNTIME_DIR=str(self.tmp), GOFR_NATIVE_ID=self.identity,
                        WAYLAND_DISPLAY="wayland-5", GREETD_SOCK="/run/secret", DISPLAY=":1",
                        WAYLAND_SOCKET="42")
        self.record = dict(live=True, display="wayland-5", outer="", shell_pid=234,
                           backend=session.NATIVE, native_id=self.identity,
                           started=[session.AGENT, "/usr/bin/gofr-installer"])

    def test_native_boot_never_executes_a_parent_compositor(self):
        shell = mock.Mock(pid=234)
        shell.wait.return_value = 0
        shell.poll.return_value = 0
        env = dict(self.env, GOFR_KIOSK_SOCKET="stale")
        with mock.patch.object(session, "native_capable", return_value=True), \
             mock.patch.object(session, "native_started", return_value=True), \
             mock.patch.object(session.subprocess, "Popen", return_value=shell) as spawn:
            self.assertEqual(session.run_session(self.tmp, env, session.NATIVE, True), 0)
        spawn.assert_called_once()
        argv = spawn.call_args.args[0]
        self.assertEqual(argv[0], session.STRATA)
        self.assertIn("--managed-seat", argv)
        self.assertNotIn("--no-input", argv)
        self.assertNotIn("--fullscreen", argv)
        self.assertEqual(argv[-2:], ["--command", session.READY])
        env = spawn.call_args.kwargs["env"]
        for key in ("WAYLAND_DISPLAY", "WAYLAND_SOCKET", "GOFR_KIOSK_SOCKET", "DISPLAY", "GREETD_SOCK"):
            self.assertNotIn(key, env)
        self.assertEqual(env["LIBSEAT_BACKEND"], "logind")
        self.assertNotEqual(env[session.NATIVE_KEY], self.identity)

    def test_missing_abi_or_unrecognized_backend_has_no_fallback(self):
        with mock.patch.object(session, "native_capable", return_value=False), \
             mock.patch.object(session.subprocess, "Popen") as proc:
            self.assertEqual(session.run_session(self.tmp, self.env, session.NATIVE), 1)
            self.assertEqual(session.run_session(self.tmp, self.env, "unknown"), 1)
            proc.assert_not_called()

    def test_abi_rejects_wrong_version_and_timeout(self):
        for output in [mock.Mock(stdout="strata-managed-seat=0"),
                       mock.Mock(stdout="strata-managed-seat=1\nextra"),
                       subprocess.TimeoutExpired("shell", 4)]:
            with mock.patch.object(session.subprocess, "run", side_effect=[output]):
                self.assertFalse(session.native_capable({}))

    def test_unready_timeout_kills_just_the_failed_shell(self):
        shell = mock.Mock(pid=234)
        shell.poll.return_value = None
        shell.wait.side_effect = [subprocess.TimeoutExpired("shell", 6), 0]
        with mock.patch.object(session, "native_capable", return_value=True), \
             mock.patch.object(session, "native_started", return_value=False), \
             mock.patch.object(session.time, "monotonic", side_effect=[0, 61]), \
             mock.patch.object(session.subprocess, "Popen", return_value=shell) as spawn:
            self.assertEqual(session.run_session(self.tmp, self.env, session.NATIVE), 1)
        spawn.assert_called_once()
        shell.terminate.assert_called_once()
        shell.kill.assert_called_once()

    def test_early_zero_exit_does_not_prove_startup(self):
        shell = mock.Mock(pid=234)
        shell.poll.return_value = 0
        shell.wait.return_value = 0
        with mock.patch.object(session, "native_capable", return_value=True), \
             mock.patch.object(session, "native_started", return_value=False), \
             mock.patch.object(session.subprocess, "Popen", return_value=shell):
            self.assertEqual(session.run_session(self.tmp, self.env, session.NATIVE), 1)

    def test_native_callback_starts_correct_app_once_on_strata(self):
        for live in (True, False):
            app = ["/usr/bin/gofr-installer"] if live else ["/usr/bin/gofr-welcome", "--once"]
            agent = mock.Mock(args=[session.AGENT])
            client = mock.Mock(args=app)
            agent.poll.return_value = client.poll.return_value = 0
            with mock.patch.object(session, "socket_owned", return_value=True), \
                 mock.patch.object(session, "probe", return_value=True), \
                 mock.patch.object(session.os, "getppid", return_value=234), \
                 mock.patch.object(session.subprocess, "run"), \
                 mock.patch.object(session.subprocess, "Popen", side_effect=[agent, client]) as proc:
                self.assertEqual(session.ready(self.tmp, self.env, live, session.NATIVE), 0)
                self.assertEqual(session.ready(self.tmp, self.env, live, session.NATIVE), 1)
                self.assertTrue(session.native_started(self.tmp, self.receipt, self.identity, 234, live))
                self.assertEqual(proc.call_count, 2)
                self.assertEqual(proc.call_args.args[0], app)
                env = proc.call_args.kwargs["env"]
                self.assertEqual(env["WAYLAND_DISPLAY"], "wayland-5")
                self.assertEqual(env["XDG_CURRENT_DESKTOP"], "Strata:X-Strata")
                self.assertNotIn("DISPLAY", env)
                self.assertNotIn("GREETD_SOCK", env)
                self.assertFalse(env.get("GOFR_KIOSK_SOCKET"))
                self.assertEqual(diagnose.session_receipt(env, live)["shell_pid"], 234)
            self.receipt.unlink()

    def test_native_rejects_kiosk_or_forged_path(self):
        for changes in ({"GOFR_KIOSK_SOCKET": "gofr-host-7"}, {"GOFR_NATIVE_ID": ""},
                        {"GOFR_NATIVE_ID": "../escape"}, {"XDG_RUNTIME_DIR": "/tmp"}):
            with mock.patch.object(session, "launch") as launch:
                self.assertEqual(session.ready(self.tmp, dict(self.env, **changes), True, session.NATIVE), 1)
                launch.assert_not_called()

    def test_stale_receipts_or_no_live_socket_never_complete_startup(self):
        def started():
            return session.native_started(self.tmp, self.receipt, self.identity, 234, True)
        with mock.patch.object(session, "socket_owned", return_value=True):
            for changes in ({"shell_pid": 2}, {"live": False}, {"native_id": "stale"},
                            {"outer": "gofr-host-99"}, {"started": [session.AGENT]},
                            {"backend": session.KIOSK}):
                self.receipt.write_text(json.dumps(dict(self.record, **changes)))
                self.assertFalse(started())
            self.receipt.unlink()
            self.receipt.symlink_to("/dev/null")
            self.assertFalse(started())
            self.receipt.unlink()
        self.receipt.write_text(json.dumps(self.record))
        self.assertFalse(started())

    def test_diagnostics_require_the_shells_own_primary_and_evdev_fds(self):
        folder = self.tmp / "234/fd"
        folder.mkdir(parents=True)
        exe = folder.parent / "exe"
        exe.symlink_to("/usr/bin/strata-shell")
        (folder / "3").symlink_to("/dev/dri/renderD128")
        (folder / "4").symlink_to("/dev/input/event3")
        self.assertFalse(diagnose.owns_native_devices(234, self.tmp))
        (folder / "5").symlink_to("/dev/dri/card2")
        self.assertTrue(diagnose.owns_native_devices(234, self.tmp))
        exe.unlink()
        exe.symlink_to("/usr/bin/weston")
        self.assertFalse(diagnose.owns_native_devices(234, self.tmp))


class PrivateKiosk(Scratch):
    @skipIf(os.geteuid() == 0, "greeter deliberately refuses root")
    def test_private_launcher_starts_only_cage_and_scrubs_parent_display(self):
        runtime = self.tmp / "run/user" / str(os.geteuid())
        runtime.mkdir(parents=True, mode=0o700)
        result = self.tmp / "result"
        sock = self.tmp / "run/greetd.sock"
        sock.touch()
        script = (SETUP / "greeter-native.sh").read_text()
        for name, command in (("/usr/bin/id", "echo greetd"),
                              ("/usr/libexec/gofr-regreet-cage",
                               'printf "%s\\n" "$@" "<${DISPLAY:-}:${WAYLAND_DISPLAY:-}:$LIBSEAT_BACKEND:$WLR_RENDERER>" > "$RESULT"'),
                              ("/usr/libexec/gofr-regreet-client", "exit 7"),
                              ("/usr/bin/regreet", "exit 6")):
            p = self.tmp / Path(name).name
            p.write_text("#!/bin/sh\nset -eu\n" + command + "\n")
            p.chmod(0o700)
            script = script.replace(name, str(p))
        script = script.replace("/run/", str(self.tmp / "run") + "/")
        script = script.replace("/usr/lib/gofr/live-system", str(self.tmp / "live"))
        # Socket checks remain in production; this fixture has no AF_UNIX.
        script = script.replace("-S ", "-f ")
        fixture = self.tmp / "launch"
        fixture.write_text(script)
        env = dict(PATH=os.defpath, GREETD_SOCK=str(sock), XDG_RUNTIME_DIR=str(runtime),
                   WAYLAND_DISPLAY="wayland-old", DISPLAY=":9", RESULT=str(result))
        p = subprocess.run(["bash", fixture], env=env, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(result.read_text().splitlines(),
                         ["--", str(self.tmp / "gofr-regreet-client"), "<::logind:pixman>"])
        self.assertNotEqual(subprocess.run(["bash", fixture, "--client"], env=env,
                                           capture_output=True).returncode, 0)
        (self.tmp / "live").touch()
        self.assertNotEqual(subprocess.run(["bash", fixture], env=env, capture_output=True).returncode, 0)

    def test_no_xwayland_compile_and_audit_contract(self):
        spec = (ROOT / "packaging/gofr-regreet/gofr-regreet.spec").read_text()
        self.assertIn(profile.CAGE_PIN, spec)
        self.assertIn("have_xwayland = false", spec)
        self.assertIn("CAGE_HAS_XWAYLAND 0", spec)
        self.assertIn("wlr_xwayland|xcb_connect|XOpenDisplay", spec)
        self.assertNotIn("/pam.d/", spec)
        self.assertNotIn("weston", (SETUP / "greeter-native.sh").read_text())
