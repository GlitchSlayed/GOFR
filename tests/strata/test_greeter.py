# SPDX-License-Identifier: MIT
"""Verify startup boundaries with fake clients, never real auth, Weston or a VT."""
from configparser import ConfigParser
from pathlib import Path
from unittest import TestCase, skipIf
from common import ROOT, SETUP, module
import os
import subprocess
import tempfile
import tomllib

contract = module("contract", "scripts/build/contract.py")


class Login(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.runtime = self.base / "run/user" / str(os.geteuid())
        self.runtime.mkdir(parents=True, mode=0o700)
        self.sock = self.base / "run/greetd.sock"
        self.sock.touch()
        self.live = self.base / "live-system"
        self.result = self.base / "result"
        self.mock("id", "echo greetd")
        self.mock("weston", 'printf "%s\\n" "weston" "$@" "<${DISPLAY:-}:${WAYLAND_DISPLAY:-}:$LIBSEAT_BACKEND>" > "$RESULT"')
        self.mock("regreet", 'printf "%s\\n" "regreet" "$@" "$GDK_BACKEND:$GSK_RENDERER" > "$RESULT"')
        self.mock("gofr-regreet-client", "false")  # Weston config watches this installed path
        self.script = self.base / "launch"
        source = (SETUP / "greeter.sh").read_text()
        for key, path in {
            "/usr/bin/id": self.base / "id",
            "/usr/bin/weston": self.base / "weston",
            "/usr/bin/regreet": self.base / "regreet",
            "/usr/libexec/gofr-regreet-client": self.base / "gofr-regreet-client",
            "/usr/lib/gofr/live-system": self.live,
            "/run/": self.base / "run/",
        }.items():
            substitute = str(path)
            if key == "/run/":
                substitute += "/"
            source = source.replace(key, substitute)
        # The sandbox disallows creating AF_UNIX sockets. Substitute plain
        # fixture files for socket metadata, not for the checks themselves.
        self.assertIn("-S $GREETD_SOCK", source)
        self.assertIn("-S $XDG_RUNTIME_DIR/$WAYLAND_DISPLAY", source)
        self.script.write_text(source.replace("-S ", "-f "))
        self.env = dict(PATH=os.defpath, GREETD_SOCK=str(self.sock),
                        XDG_RUNTIME_DIR=str(self.runtime), DISPLAY=":0",
                        WAYLAND_DISPLAY="wayland-inherited", WAYLAND_SOCKET="9",
                        RESULT=str(self.result))

    def mock(self, name, body):
        p = self.base / name
        p.write_text("#!/bin/sh\nset -eu\n" + body + "\n")
        p.chmod(0o755)

    def run_fixture(self, *args, **env):
        return subprocess.run(["bash", self.script, *args], env=dict(self.env, **env),
                              capture_output=True, text=True)

    @skipIf(os.geteuid() == 0, "the launcher refuses root even in fixtures")
    def test_seat_start_is_one_clean_weston_kiosk(self):
        p = self.run_fixture()
        self.assertEqual(p.returncode, 0, p.stderr)
        ran = self.result.read_text().splitlines()
        self.assertEqual(ran[:3], ["weston", "--backend=drm", "--renderer=pixman"])
        self.assertEqual(ran[3], "--config=/etc/greetd/gofr-greeter.ini")
        self.assertRegex(ran[4], r"^--socket=gofr-greeter-[0-9]+$")
        self.assertEqual(ran[5], "<::logind>")

    @skipIf(os.geteuid() == 0, "the launcher refuses root even in fixtures")
    def test_wrong_account_and_live_never_exec_greeter(self):
        self.live.touch()
        self.assertIn("installed system only", self.run_fixture().stderr)
        self.live.unlink()
        self.mock("id", "echo installer-user")
        self.assertIn("Fedora greeter account", self.run_fixture().stderr)
        self.assertFalse(self.result.exists())

    @skipIf(os.geteuid() == 0, "the launcher refuses root even in fixtures")
    def test_missing_pam_runtime_or_ipc_never_exec_greeter(self):
        self.assertIn("private PAM runtime", self.run_fixture(XDG_RUNTIME_DIR="not-a-runtime").stderr)
        self.assertIn("IPC unavailable", self.run_fixture(GREETD_SOCK="/tmp/fake.sock").stderr)
        self.assertFalse(self.result.exists())

    @skipIf(os.geteuid() == 0, "the launcher refuses root even in fixtures")
    def test_client_uses_only_matching_greeter_socket(self):
        (self.runtime / "wayland-inherited").touch()
        (self.runtime / "gofr-greeter-123").touch()
        self.assertIn("private greeter Wayland", self.run_fixture("--client").stderr)
        self.assertFalse(self.result.exists())
        p = self.run_fixture("--client", WAYLAND_DISPLAY="gofr-greeter-123")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.result.read_text().splitlines(),
                         ["regreet", "--config", "/etc/greetd/gofr-regreet.toml", "--log-level",
                          "off", "wayland:cairo"])

    def test_autolaunch_releases_seat_and_only_strata_is_enumerated(self):
        ini = ConfigParser()
        ini.read(SETUP / "gofr-greeter.ini")
        self.assertEqual(dict(ini["core"]), {"shell": "kiosk-shell.so", "idle-time": "0", "xwayland": "false"})
        self.assertEqual(dict(ini["autolaunch"]), {"path": "/usr/libexec/gofr-regreet-client", "watch": "true"})
        spec = (ROOT / "packaging/gofr-regreet/gofr-regreet.spec").read_text()
        self.assertIn("export SESSION_DIRS=/usr/share/wayland-sessions\n", spec)
        self.assertNotIn("/pam.d/", spec)
        self.assertNotIn("%post", spec)
        self.assertIn("Exec=/usr/libexec/gofr-strata-session", (SETUP / "strata.desktop").read_text())
        config = tomllib.loads((SETUP / "gofr-regreet.toml").read_text())
        self.assertEqual(config["commands"]["x11_prefix"], ["/usr/bin/false"])
        self.assertFalse(config["skip_selection"])
        self.assertEqual(config["env"], {"XDG_SESSION_TYPE": "wayland"})

    def test_packaging_keeps_upstream_pin_fedora_auth_and_separate_lock(self):
        profile = contract.read()
        self.assertIn("swaylock", contract.dnf_args(profile))
        self.assertNotIn("sway", contract.dnf_args(profile))
        profile["inputs"]["regreet_commit"] = "0" * 40
        with self.assertRaisesRegex(ValueError, "ReGreet source pins"):
            contract.gate(profile)
        local = ROOT / "packaging/gofr-regreet/gofr-regreet.tmpfiles"
        self.assertEqual(local.read_text().splitlines()[-1],
                         "d /var/lib/greetd/gofr-regreet 0700 greetd greetd -")
        self.assertNotIn("swaylock", (SETUP / "greeter.sh").read_text())
        self.assertNotIn("swaylock", (SETUP / "session.py").read_text())
