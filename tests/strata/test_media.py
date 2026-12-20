# SPDX-License-Identifier: MIT
from pathlib import Path
from unittest import TestCase, mock
from common import ROOT, SETUP, module
import json
import os
import shutil
import stat
import subprocess
import tempfile
import tomllib
import xml.etree.ElementTree as XML

stage = module("stage", "scripts/build/stage-strata.py")
audit = module("audit", "scripts/build/audit-strata.py")
session = module("session", SETUP / "session.py")
diagnose = module("diagnose", SETUP / "diagnose.py")
welcome = module("welcome", "src/welcome-flutter/tool/stage.py")


class Layers(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.bundle = self.base / "bundle"
        for item in welcome.FILES:
            p = self.bundle / item
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"fixture")
        (self.bundle / "gofr-welcome").chmod(0o755)
        self.installer = self.base / "installer"
        self.installer.write_bytes(b"fixture")
        self.installer.chmod(0o755)
        self.out = self.base / "staged"

    def test_stage_and_audit_both_profiles(self):
        stage.stage(self.out, self.bundle, self.installer)
        target = self.out / "target"
        live = self.out / "live"
        self.assertTrue((target / "usr/bin/gofr-welcome").is_file())
        self.assertTrue((target / "etc/kernel/install.d/90-rustyuki.install").is_file())
        self.assertFalse((target / "etc/xdg/autostart/gofr-welcome-once.desktop").exists())
        self.assertTrue((live / "usr/bin/gofr-installer").is_file())
        self.assertFalse((live / "usr/bin/gofr-welcome").exists())
        self.assertFalse((target / "usr/libexec/gofr-deploy").exists())
        for layer in (live, target):
            for p in layer.rglob("*.policy"):
                action = XML.parse(p).find("action")
                path = action.find("annotate").text.lstrip("/")
                self.assertTrue(os.access(layer / path, os.X_OK))
                self.assertEqual(action.find("defaults/allow_any").text, "no")
                self.assertEqual(action.find("defaults/allow_inactive").text, "no")
                active = action.find("defaults/allow_active").text
                self.assertEqual(active, "no" if layer == live else "auth_admin")
        private = json.loads((target / "usr/lib/gofr/strata.json").read_bytes())["desktop"].get(
            "greeter_backend") == "cage-wayland-only"
        for file in audit.programs(private) + ("usr/bin/strata-shell",):
            p = target / file
            if not p.exists():
                p.parent.mkdir(exist_ok=True, parents=True)
                p.touch(mode=0o755)
        for file, content in {
            **({} if private else {"usr/lib64/weston/kiosk-shell.so": "fixture"}),
            "usr/share/xdg-desktop-portal/portals/strata.portal": "[portal]\n",
            "usr/share/xdg-desktop-portal/strata-portals.conf": "[preferred]\n",
            "etc/passwd": "root:x:0:0:root:/root:/bin/bash\n",
            "etc/machine-id": "",
            "etc/rustyuki/config.toml": (SETUP / "config.toml").read_text(),
        }.items():
            p = target / file
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content)
        for name in ("greetd", "greetd-greeter", "swaylock"):
            (target / "usr/lib/pam.d").mkdir(parents=True, exist_ok=True)
            (target / "usr/lib/pam.d" / name).write_text("fixture only")
        audit.validate(target, False, "strata")
        pam = target / "usr/lib/pam.d/swaylock"
        pam.unlink()
        with self.assertRaisesRegex(ValueError, "PAM"):
            audit.validate(target, False, "strata")
        pam.write_text("fixture only")
        self.assertFalse((live / "usr/libexec/gofr-graphical-greeter").exists())
        shell = target / "usr/bin/strata-shell"
        shell.rename(shell.with_name("disabled"))
        with self.assertRaisesRegex(ValueError, "strata-shell"):
            audit.validate(target, False, "strata")
        shell.with_name("disabled").rename(shell)
        shutil.copytree(live, target, dirs_exist_ok=True)
        (target / "usr/lib/gofr/live-system").write_text("{}")
        with (target / "etc/passwd").open("a") as passwd:
            passwd.write("gofr-live:x:1000:1000::/home/gofr-live:/bin/bash\n")
        audit.validate(target, True, "strata")
        with self.assertRaises(ValueError):
            audit.validate(target, False, "strata")
        (target / "usr/bin/Xwayland").touch()
        with self.assertRaisesRegex(ValueError, "Forbidden"):
            audit.validate(target, True, "strata")

    def test_staging_refuses_existing_or_nested_destination_and_links(self):
        for path in (self.base, self.bundle / "child", Path("/")):
            with self.assertRaises(ValueError):
                stage.stage(path, self.bundle, self.installer)
        link = self.base / "symlink"
        link.symlink_to(self.installer)
        with self.assertRaises(ValueError):
            stage.stage(self.out, self.bundle, link)
        self.assertFalse(self.out.exists())

    def test_package_gate_keeps_native_apps_not_desktop_or_server(self):
        audit.validate_packages(audit.REQUIRED | {"libX11", "gtk3", "gtk4", "libadwaita"})
        for blocked in ("gnome-shell", "mutter", "gnome-session-wayland-session", "gdm",
                        "xorg-x11-server-Xwayland", "xorg-x11-server-Xorg", "xwayland",
                        "gofr-welcome", "sway", "rpm-ostree"):
            with self.subTest(blocked=blocked), self.assertRaisesRegex(ValueError, "Forbidden"):
                audit.validate_packages(audit.REQUIRED | {blocked})
        with self.assertRaisesRegex(ValueError, "nautilus"):
            audit.validate_packages(audit.REQUIRED - {"nautilus"})

    def test_greetd_uses_live_autologin_only(self):
        target = tomllib.loads((SETUP / "greetd.toml").read_text())
        live = tomllib.loads((SETUP / "live/greetd.toml").read_text())
        self.assertNotIn("initial_session", target)
        self.assertEqual(target["default_session"], {"user": "greetd",
                         "command": "/usr/libexec/gofr-graphical-greeter"})
        self.assertEqual(live["default_session"], {"user": "greetd",
                         "command": "/usr/bin/agreety --cmd /usr/libexec/gofr-strata-session"})
        self.assertEqual(live["initial_session"]["user"], "gofr-live")
        self.assertEqual(live["initial_session"]["command"], "/usr/libexec/gofr-strata-session")

    def test_constrained_runtime_and_socket_metadata_filter(self):
        env = session.session_env({"DISPLAY": ":4", "WAYLAND_DISPLAY": "old",
                                   "XAUTHORITY": "/tmp/dummy", "GREETD_SOCK": "/run/greetd.sock",
                                   "XDG_RUNTIME_DIR": str(self.base)})
        self.assertEqual(env["GDK_BACKEND"], "wayland")
        self.assertEqual(env["XDG_SESSION_TYPE"], "wayland")
        self.assertNotIn("DISPLAY", env)
        self.assertNotIn("GREETD_SOCK", env)
        self.assertNotIn("XAUTHORITY", env)
        self.assertNotIn("WAYLAND_DISPLAY", env)
        (self.base / "wayland-0.lock").touch()
        # Simulated socket metadata; no actual compositor connection.
        (self.base / "wayland-0").touch()
        (self.base / "wayland-link").symlink_to("wayland-0")
        original = Path.lstat
        def fixture(path):
            if path.name == "wayland-0":
                return mock.Mock(st_uid=os.getuid(), st_mode=stat.S_IFSOCK | 0o600)
            return original(path)
        with mock.patch.object(Path, "lstat", fixture):
            self.assertTrue(session.socket_owned(self.base, "wayland-0"))
            self.assertFalse(session.socket_owned(self.base, "wayland-link"))
            self.assertFalse(session.socket_owned(self.base, "wayland-0.lock"))
            self.assertFalse(session.socket_owned(self.base, "../wayland-0"))

    def test_session_starts_app_once_only_on_inner_socket(self):
        for live in (True, False):
            agent, app = mock.Mock(), mock.Mock()
            agent.args = [session.AGENT]
            app.args = ["/usr/bin/gofr-installer" if live else "/usr/bin/gofr-welcome"]
            app.poll.return_value = 0
            agent.poll.return_value = 0
            env = {"XDG_RUNTIME_DIR": str(self.base), "GOFR_KIOSK_SOCKET": "gofr-host-123",
                   "WAYLAND_DISPLAY": "wayland-4", "XDG_CURRENT_DESKTOP": "Strata:GNOME"}
            with mock.patch.object(session, "socket_owned", return_value=True), \
                    mock.patch.object(session, "probe", return_value=True), \
                    mock.patch.object(session.subprocess, "run", side_effect=OSError("agent unavailable")), \
                    mock.patch.object(session.subprocess, "Popen", side_effect=[agent, app]) as launch:
                self.assertEqual(session.ready(self.base, env, live), 0)
            self.assertEqual(launch.call_count, 2)
            expected = ["/usr/bin/gofr-installer"] if live else ["/usr/bin/gofr-welcome", "--once"]
            self.assertEqual(launch.call_args.args[0], expected)
            self.assertEqual(launch.call_args.kwargs["env"]["WAYLAND_DISPLAY"], "wayland-4")
            self.assertNotIn("GNOME", launch.call_args.kwargs["env"]["XDG_CURRENT_DESKTOP"])
            app.terminate.assert_not_called()
            receipt = self.base / "gofr-ready-gofr-host-123"
            self.assertEqual(json.loads(receipt.read_bytes())["live"], live)
            receipt.unlink()

    def test_never_launch_apps_on_kiosk_socket(self):
        with mock.patch.object(session, "launch") as launch:
            rc = session.ready(self.base, {"GOFR_KIOSK_SOCKET": "same", "WAYLAND_DISPLAY": "same"}, True)
        self.assertEqual(rc, 1)
        launch.assert_not_called()

    def test_failed_host_never_launches_installer_or_substitute(self):
        host = mock.Mock()
        host.poll.return_value = 1
        with mock.patch.object(session.subprocess, "Popen", return_value=host) as process, \
                mock.patch.object(session, "launch") as launch:
            rc = session.run_session(self.base, {"XDG_RUNTIME_DIR": str(self.base)})
        self.assertEqual(rc, 1)
        process.assert_called_once()
        launch.assert_not_called()

    def test_real_strata_cli_and_no_xwayland_switch(self):
        host, shell = mock.Mock(), mock.Mock()
        host.poll.side_effect = [None, None, 0]
        shell.poll.side_effect = [None, 0]
        shell.wait.return_value = 0
        with mock.patch.object(session, "probe", return_value=True), \
                mock.patch.object(session, "socket_owned", return_value=True), \
                mock.patch.object(session.subprocess, "Popen", side_effect=[host, shell]) as process:
            rc = session.run_session(self.base, {"XDG_RUNTIME_DIR": str(self.base)})
        self.assertEqual(rc, 0)
        host_args, shell_args = process.call_args_list
        self.assertIn("--shell=kiosk-shell.so", host_args.args[0])
        self.assertNotIn("--xwayland", host_args.args[0])
        self.assertNotIn("WAYLAND_DISPLAY", host_args.kwargs["env"])
        self.assertEqual(shell_args.args[0], ["/usr/bin/strata-shell", "--fullscreen",
                         "--allow-software-rendering", "--shared-session-bus",
                         "--command", "/usr/libexec/gofr-strata-ready"])
        self.assertTrue(shell_args.kwargs["env"]["WAYLAND_DISPLAY"].startswith("gofr-host-"))

    def test_media_captures_target_before_live_only_operations(self):
        src = (ROOT / "scripts/build/build-strata-live.sh").read_text()
        order = [src.index(s) for s in ('rpm --root "$tree" -q gofr-strata-system', 'mksquashfs "$tree" "$disc/GOFR/target.sqfs"',
                 '"$layers/live/"', "/usr/sbin/useradd", 'mksquashfs "$tree" "$disc/LiveOS/squashfs.img"',
                 '"$tree/usr/bin/rustyuki" --config', 'objcopy --dump-section', "xorriso -as mkisofs")]
        self.assertEqual(order, sorted(order))
        self.assertIn("rd.live.overlay.overlayfs=1 gofr.live=1", src)
        self.assertNotIn("installer-init.c", src)
        self.assertNotIn("gnome-shell", src)
        self.assertNotIn("dd if=", src)
        self.assertNotIn("losetup", src)
        for block in src.split("<<'PY'\n")[1:]:
            compile(block.split("\nPY\n", 1)[0], "inline-profile", "exec")

    def test_upstream_known_answers_include_uki_header_and_complete_payload(self):
        # The RPM and CI test the Rust functions. Recompute their vectors independently here.
        large = b"MZ" + bytes(range(251)) * (2_000_000 // 251) + bytes(range(2_000_000 % 251))
        self.assertEqual(subprocess.check_output(["/usr/bin/sha256sum"], input=large).split()[0],
                         b"dcd3e5826e7592ddd6de128b613200813a8a9f39f1974c7a8193e7bdf3c735da")
        for msg, expected in ((b"", "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"),
                              (b"abc", "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")):
            self.assertEqual(subprocess.check_output(["/usr/bin/sha256sum"], input=msg),
                             (expected + "  -\n").encode())
