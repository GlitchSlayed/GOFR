#!/usr/bin/python3 -I
# SPDX-License-Identifier: MIT
"""Native Wayland clients on Strata, hosted on Weston DRM kiosk for seat input.

Two entry points: greetd owns the host and shell; Strata invokes the inner
callback on its own display. A failed compositor never starts a different DE.
"""
from pathlib import Path
import json
import os
import pwd
import re
import signal
import stat
import subprocess
import sys
import time

MARKER = Path("/usr/lib/gofr/live-system")
AGENT = "/usr/libexec/polkit-mate-authentication-agent-1"
READY = "/usr/libexec/gofr-strata-ready"
STRATA = "/usr/bin/strata-shell"
WESTON = "/usr/bin/weston"


def socket_owned(runtime, name):
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", name):
        return False
    try:
        st = (runtime / name).lstat()
        return st.st_uid == os.getuid() and stat.S_ISSOCK(st.st_mode)
    except OSError:
        return False


def probe(env):
    try:
        return subprocess.run(["/usr/bin/wayland-info"], env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=3).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def session_env(environment):
    env = dict(environment, XDG_CURRENT_DESKTOP="Strata:X-Strata", DESKTOP_SESSION="strata",
               XDG_SESSION_DESKTOP="Strata", XDG_SESSION_TYPE="wayland",
               GDK_BACKEND="wayland", QT_QPA_PLATFORM="wayland", LIBSEAT_BACKEND="logind",
               MOZ_ENABLE_WAYLAND="1", SDL_VIDEODRIVER="wayland", STRATA_GOFR_SESSION="1")
    for key in ("WAYLAND_DISPLAY", "WAYLAND_SOCKET", "DISPLAY", "XAUTHORITY", "GREETD_SOCK"):
        env.pop(key, None)
    keyboard = Path("/etc/gofr/keyboard")
    if keyboard.is_file():
        layout = keyboard.read_text().strip()
        if layout in ("us", "gb", "de", "es", "fr"):
            env["XKB_DEFAULT_LAYOUT"] = layout
    env.setdefault("DBUS_SESSION_BUS_ADDRESS", "unix:path=" + env["XDG_RUNTIME_DIR"] + "/bus")
    return env


def launch(env, live):
    # A missing agent or app must not take down a perfectly usable desktop.
    try:
        subprocess.run(["/usr/bin/dbus-update-activation-environment", "--systemd",
                        "WAYLAND_DISPLAY", "XDG_CURRENT_DESKTOP", "XDG_SESSION_TYPE",
                        "XDG_SESSION_DESKTOP", "GDK_BACKEND", "QT_QPA_PLATFORM",
                        "GOFR_KIOSK_SOCKET", "STRATA_GOFR_SESSION"],
                       env=env, check=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        print("Could not import the desktop environment into the user bus.", file=sys.stderr)
    app = ["/usr/bin/gofr-installer"] if live else ["/usr/bin/gofr-welcome", "--once"]
    children = []
    for argv in ([AGENT], app):
        try:
            child = dict(env)
            if argv == [AGENT]:
                child.pop("XDG_ACTIVATION_TOKEN", None)
            children.append(subprocess.Popen(argv, env=child))
        except OSError:
            print("Could not launch " + argv[0], file=sys.stderr)
    return children


def ready(runtime, environment, live):
    """The supplied Strata uses --command EXECUTABLE, not a command string."""
    inner = environment.get("WAYLAND_DISPLAY", "")
    outer = environment.get("GOFR_KIOSK_SOCKET", "")
    if not outer or inner == outer or not socket_owned(runtime, outer):
        return 1
    env = dict(session_env(environment), WAYLAND_DISPLAY=inner)
    for _ in range(120):
        if socket_owned(runtime, inner) and probe(env):
            break
        time.sleep(0.1)
    else:
        print("No ready Strata display. Not launching apps on the host.", file=sys.stderr)
        return 1
    children = launch(env, live)
    receipt = runtime / ("gofr-ready-" + outer)
    try:
        # Evidence of the handshake and spawn, not proof of visible windows.
        with receipt.open("x") as f:
            json.dump({"backend": "weston-drm-kiosk", "display": inner, "outer": outer,
                       "live": live, "started": [c.args[0] for c in children]}, f)
        while socket_owned(runtime, inner) and socket_owned(runtime, outer):
            # Closing Welcome or choosing Try Strata is intentional; never respawn.
            children = [c for c in children if c.poll() is None]
            if not children:
                break
            time.sleep(2)
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
    return 0


def stop(process):
    if process and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=6)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def run_session(runtime, environment):
    env = session_env(environment)
    # The kiosk socket must never become the desktop's activation display.
    outer = f"gofr-host-{os.getpid()}"
    env["GOFR_KIOSK_SOCKET"] = outer
    receipt = runtime / ("gofr-ready-" + outer)
    if (runtime / outer).exists() or os.path.lexists(receipt):
        return 1
    host = subprocess.Popen([WESTON, "--backend=drm", "--no-config", "--idle-time=0",
                             "--shell=kiosk-shell.so", "--socket=" + outer], env=env)
    shell = None

    def end(*unused):
        if shell and shell.poll() is None:
            shell.terminate()
        elif host.poll() is None:
            host.terminate()

    previous = {sig: signal.signal(sig, end) for sig in (signal.SIGTERM, signal.SIGINT)}
    try:
        desktop = dict(env, WAYLAND_DISPLAY=outer)
        deadline = time.monotonic() + 45
        while host.poll() is None and time.monotonic() < deadline:
            if socket_owned(runtime, outer) and probe(desktop):
                break
            time.sleep(0.15)
        else:
            print("Weston DRM kiosk unavailable. Check logind seat and graphics.", file=sys.stderr)
            return 1
        shell = subprocess.Popen([STRATA, "--fullscreen", "--allow-software-rendering",
                                  "--shared-session-bus", "--command", READY], env=desktop)
        deadline = time.monotonic() + 60
        warned = False
        while host.poll() is None and shell.poll() is None:
            if not warned and time.monotonic() >= deadline and not receipt.is_file():
                print("Strata did not report readiness. Try opening GOFR manually.", file=sys.stderr)
                warned = True
            try:
                return shell.wait(timeout=1)
            except subprocess.TimeoutExpired:
                continue
        return shell.returncode if shell.returncode is not None else 1
    finally:
        stop(shell)
        stop(host)
        receipt.unlink(missing_ok=True)
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def main():
    uid = os.getuid()
    live = MARKER.is_file()
    if uid == 0 or live != ("gofr.live=1" in Path("/proc/cmdline").read_text().split()):
        return 1
    account = pwd.getpwuid(uid).pw_name
    if account == "greetd" or live != (account == "gofr-live"):
        return 1
    runtime = Path(os.environ["XDG_RUNTIME_DIR"])
    if runtime != Path(f"/run/user/{uid}") or runtime.is_symlink() or runtime.stat().st_uid != uid:
        return 1
    if sys.argv[0] == READY:
        return ready(runtime, os.environ, live)
    return run_session(runtime, os.environ)


if __name__ == "__main__":
    sys.exit(main())
