#!/usr/bin/python3 -I
# SPDX-License-Identifier: MIT
"""Two deliberately separate session paths, selected by the packaged profile.

Native Strata owns its seat. The older alpha can run in the explicit nested
profile only; a failure never invokes another compositor or bypasses greetd.
"""
from pathlib import Path
import json
import os
import pwd
import re
import signal
import secrets
import stat
import subprocess
import sys
import time

MARKER = Path("/usr/lib/gofr/live-system")
AGENT = "/usr/libexec/polkit-mate-authentication-agent-1"
READY = "/usr/libexec/gofr-strata-ready"
STRATA = "/usr/bin/strata-shell"
WESTON = "/usr/bin/weston"
PROFILE = Path("/usr/lib/gofr/strata.json")
NATIVE = "strata-managed-kms"
KIOSK = "weston-drm-kiosk"
NATIVE_KEY = "GOFR_NATIVE_ID"
NATIVE_ID = re.compile(r"gofr-native-[a-f0-9]{24}")


def configured_backend():
    st = PROFILE.lstat()
    if st.st_uid != 0 or st.st_mode & 0o022 or not stat.S_ISREG(st.st_mode):
        raise ValueError("Unsafe desktop profile")
    value = json.loads(PROFILE.read_bytes())["desktop"]["backend"]
    if value not in (KIOSK, NATIVE):
        raise ValueError("Unrecognized desktop backend")
    return value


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
    # A lingering user manager can retain the previous login's environment.
    for name in ("GOFR_KIOSK_SOCKET", NATIVE_KEY, "STRATA_PROFILE_KMS_TEST",
                 "STRATA_PROFILE_KMS_FRAMES", "STRATA_PROFILE_KMS_GLES"):
        env.pop(name, None)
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
                        "GOFR_KIOSK_SOCKET", NATIVE_KEY, "STRATA_GOFR_SESSION"],
                       env={"GOFR_KIOSK_SOCKET": "", NATIVE_KEY: "", **env}, check=True, timeout=10)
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


def ready(runtime, environment, live, backend=KIOSK):
    """Strata starts this executable with its own WAYLAND_DISPLAY."""
    if environment.get("XDG_RUNTIME_DIR") != str(runtime):
        return 1
    inner = environment.get("WAYLAND_DISPLAY", "")
    outer = environment.get("GOFR_KIOSK_SOCKET", "")
    identity = environment.get(NATIVE_KEY, "")
    env = dict(session_env(environment), WAYLAND_DISPLAY=inner)
    if backend == NATIVE:
        if outer or not NATIVE_ID.fullmatch(identity):
            return 1
        env[NATIVE_KEY] = identity
    elif backend == KIOSK:
        if (identity or not re.fullmatch(r"gofr-host-[0-9]+", outer)
                or inner == outer or not socket_owned(runtime, outer)):
            return 1
        env["GOFR_KIOSK_SOCKET"] = outer
        identity = outer
    else:
        return 1
    receipt = runtime / ("gofr-ready-" + identity)
    if os.path.lexists(receipt):
        return 1
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        if socket_owned(runtime, inner) and probe(env):
            break
        time.sleep(0.1)
    else:
        print("Strata did not answer Wayland. No apps launched.", file=sys.stderr)
        return 1
    children = launch(env, live)
    try:
        # Local diagnostic evidence only, never an authorization credential.
        record = {"backend": backend, "display": inner, "outer": outer,
                  "live": live, "started": [c.args[0] for c in children]}
        if backend == NATIVE:
            record.update(native_id=identity, shell_pid=os.getppid())
        with receipt.open("x") as f:
            json.dump(record, f)
        while socket_owned(runtime, inner) and (not outer or socket_owned(runtime, outer)):
            children = [c for c in children if c.poll() is None]
            if not children:
                break
            time.sleep(2)
    finally:
        for child in children:
            stop(child)
    return 0


def stop(process):
    if process and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=6)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def native_capable(env):
    try:
        result = subprocess.run([STRATA, "--native-seat-info"], env=env, timeout=4,
                                text=True, capture_output=True, check=True)
        return result.stdout.strip() == "strata-managed-seat=1"
    except (OSError, subprocess.SubprocessError):
        return False


def native_started(runtime, receipt, identity, shell_pid, live):
    try:
        st = receipt.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_size > 4096:
            return False
        record = json.loads(receipt.read_bytes())
        app = "/usr/bin/gofr-installer" if live else "/usr/bin/gofr-welcome"
        return (isinstance(record, dict) and record.get("backend") == NATIVE
                and record.get("native_id") == identity and record.get("shell_pid") == shell_pid
                and record.get("outer") == "" and record.get("live") is live
                and isinstance(record.get("display"), str)
                and socket_owned(runtime, record["display"])
                and isinstance(record.get("started"), list) and app in record["started"])
    except (OSError, ValueError):
        return False


def run_native(runtime, env, live):
    if not native_capable(env):
        print("Strata lacks the managed-seat ABI. Rebuild the pinned shell.", file=sys.stderr)
        return 1
    identity = "gofr-native-" + secrets.token_hex(12)
    receipt = runtime / ("gofr-ready-" + identity)
    if os.path.lexists(receipt):
        return 1
    shell = None
    interrupted = False

    def end(*unused):
        nonlocal interrupted
        interrupted = True

    previous = {sig: signal.signal(sig, end) for sig in (signal.SIGTERM, signal.SIGINT)}
    try:
        # The optional software path is for the disposable guest. Strata
        # still owns real KMS through logind and never nests under Weston.
        shell = subprocess.Popen([STRATA, "--managed-seat", "--allow-software-rendering",
                                  "--shared-session-bus", "--command", READY],
                                 env={**env, NATIVE_KEY: identity})
        deadline = time.monotonic() + 60
        started = False
        while not interrupted:
            if not started:
                started = native_started(runtime, receipt, identity, shell.pid, live)
                if not started and time.monotonic() >= deadline:
                    print("Native Strata startup failed. Returning to greetd.", file=sys.stderr)
                    return 1
            try:
                code = shell.wait(timeout=1 if started else 0.2)
                return code if started else (code or 1)
            except subprocess.TimeoutExpired:
                pass
        return 1
    finally:
        stop(shell)
        receipt.unlink(missing_ok=True)
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def run_session(runtime, environment, backend=KIOSK, live=False):
    env = session_env(environment)
    if backend == NATIVE:
        return run_native(runtime, env, live)
    if backend != KIOSK:
        return 1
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
    try:
        backend = configured_backend()
        if sys.argv[0] == READY:
            return ready(runtime, os.environ, live, backend)
        return run_session(runtime, os.environ, backend, live)
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
        print("GOFR session failed: " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
