#!/usr/bin/python3 -I
# SPDX-License-Identifier: MIT
"""Trial a managed GOFR route, then commit it only after a verified reboot.

Installed root-owned as /usr/libexec/gofr-boot-choice. The public status verb
uses the configured route, pending record and a root-owned per-boot observation.
It never mounts the ESP or runs firmware tools as the desktop user.
"""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import sys
import tempfile
import tomllib

SD, DIRECT = "systemd-boot", "direct"
MANAGER = r"\EFI\systemd\systemd-bootx64.efi"
CONFIG = Path("/etc/rustyuki/config.toml")
STATE = Path("/var/lib/gofr-boot-choice")
PENDING = STATE / "pending.json"
OBSERVED = Path("/run/gofr-boot-observe/route.json")
BOOT_ID = Path("/proc/sys/kernel/random/boot_id")
EFI = Path("/sys/firmware/efi/efivars")
ESP = Path("/efi")
LIVE = Path("/usr/lib/gofr/live-system")
ENV = {"PATH": "/usr/sbin:/usr/bin", "LANG": "C", "HOME": "/root",
       "SYSTEMD_PAGER": "cat", "SYSTEMD_COLORS": "0"}
RUSTY, EFIBOOT, BOOTCTL = "/usr/bin/rustyuki", "/usr/bin/efibootmgr", "/usr/bin/bootctl"


class Refused(Exception):
    pass


def check(condition, reason):
    if not condition:
        raise Refused(reason)


def call(*argv):
    build = "kernel-update" in argv and "--kernel-version" in argv
    return subprocess.run(argv, check=True, env=ENV, cwd="/", timeout=1800 if build else 75,
                          stdin=subprocess.DEVNULL, capture_output=True, text=True).stdout.strip()


def digest(path):
    with path.open("rb") as fp:
        return hashlib.file_digest(fp, "sha256").hexdigest()


def sync_parent(path):
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic(path, data, *, preserve=False):
    # Root-owned parent; never use a predictable /tmp selection file.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as fp:
        name = Path(fp.name)
        try:
            if preserve:
                info = path.stat()
                os.fchown(fp.fileno(), info.st_uid, info.st_gid)
                os.fchmod(fp.fileno(), stat.S_IMODE(info.st_mode))
                for attr in os.listxattr(path):
                    os.setxattr(name, attr, os.getxattr(path, attr))
            else:
                os.fchmod(fp.fileno(), 0o644)
            fp.write(data)
            fp.flush()
            os.fsync(fp.fileno())
            os.replace(name, path)
            sync_parent(path)
        finally:
            name.unlink(missing_ok=True)


def trusted(path, directory=False):
    info = path.lstat()
    check((stat.S_ISDIR if directory else stat.S_ISREG)(info.st_mode)
          and info.st_uid == 0 and not info.st_mode & 0o022, "unsafe-file")


def live():
    return LIVE.exists() or any(x in Path("/proc/cmdline").read_text().split()
                                for x in ("rd.live.image", "rd.live.image=1", "gofr.live=1"))


def config(data):
    c = tomllib.loads(data.decode("utf-8"))
    b = c.get("bootloader", {})
    u = c.get("uki", {})
    check(b.get("backend") in (DIRECT, SD) and b.get("keep_backup", True) is True
          and b.get("trial_boot", True) is True, "invalid-config")
    check(u.get("esp_path") == "/efi" and u.get("output_dir") == "/efi/EFI/Linux"
          and "sysroot" not in u, "invalid-layout")
    return b["backend"]


def replace_backend(data, target):
    check(target in (SD, DIRECT), "invalid-backend")
    old = config(data)
    lines = data.decode().splitlines(keepends=True)
    active = False
    count = 0
    for i, line in enumerate(lines):
        if line.lstrip().startswith("["):
            active = bool(re.fullmatch(r"\s*\[bootloader\]\s*(?:#.*)?", line.rstrip()))
        if active:
            lines[i], n = re.subn(
                r"""^([ \t]*backend[ \t]*=[ \t]*["'])""" + re.escape(old) +
                r"""(["'][ \t]*(?:\#.*)?)(?=\r?\n?$)""",
                lambda m: m[1] + target + m[2], line)
            count += n
    result = "".join(lines).encode()
    check(count == 1 and config(result) == target, "ambiguous-config")
    expected = tomllib.loads(data.decode())
    expected["bootloader"]["backend"] = target
    check(tomllib.loads(result.decode()) == expected, "ambiguous-config")
    return result


def parse_fw(text):
    def field(key, required=True):
        lines = re.findall(r"^" + key + r":\s*([0-9a-fA-F,]+)\s*$", text, re.M)
        check(len(lines) == 1 or (not required and not lines), "firmware-state")
        return lines[0].upper() if lines else None
    current = field("BootCurrent")
    order = field("BootOrder").split(",")
    once = field("BootNext", False)
    check(all(re.fullmatch("[A-F0-9]{4}", n) for n in order + [current] + ([once] if once else []))
          and len(order) == len(set(order)), "firmware-state")
    entries = {}
    for line in text.splitlines():
        m = re.match(r"Boot([A-Fa-f0-9]{4})\*\s+(.*)", line)
        if m:
            check(m[1].upper() not in entries, "duplicate-entry")
            entries[m[1].upper()] = m[2]
    check(current in entries and all(n in entries for n in order), "firmware-state")
    return {"current": current, "order": order, "once": once, "entries": entries}


def firmware():
    return parse_fw(call(EFIBOOT, "--verbose"))


def match_entries(fw, guid, version):
    # Verify the same ESP and executable, not just the label RustyUKI reuses.
    paths = {SD: MANAGER, DIRECT: rf"\EFI\Linux\linux-{version}.efi"}
    ids = {}
    for num, value in fw["entries"].items():
        # efibootmgr can render File(\EFI\...) or a bare \EFI\... path.
        paths_found = list(re.finditer(
            r"HD\(\d+,GPT,([0-9a-f-]+),[^)]*\)/(?:\\?File\(([^)]+)\)|(\\EFI\\[^\s]+\.efi)(?=\s|$))",
            value, re.I))
        matched_direct = False
        for key, name in paths.items():
            if len(paths_found) != 1:
                continue
            match = paths_found[0]
            partition, path = match[1], match[2] or match[3]
            if partition.lower() == guid.lower() and path.lower() == name.lower():
                check(key not in ids, "duplicate-entry")
                ids[key] = num
                matched_direct = key == DIRECT
        label = value[:paths_found[0].start()].strip() if paths_found else value.split("\t", 1)[0].strip()
        if label == f"Linux UKI {version}":
            check(matched_direct, "foreign-entry")
        if matched_direct:
            check(label == f"Linux UKI {version}", "foreign-entry")
    check(SD in ids, "manager-missing")
    return ids


def efi_value(name):
    matches = list(EFI.glob(name + "-*"))
    check(len(matches) <= 1, "ambiguous-variable")
    if not matches:
        return None
    return matches[0].read_bytes()[4:].decode("utf-16-le").rstrip("\0")


def inspect(version=None):
    trusted(CONFIG.parent, True)
    trusted(CONFIG)
    data = CONFIG.read_bytes()
    config(data)
    check(EFI.is_dir() and ESP.is_mount() and not ESP.is_symlink(), "uefi-required")
    check(call("/usr/bin/findmnt", "-nro", "FSTYPE", "--mountpoint", "/efi") == "vfat",
          "invalid-layout")
    guid = call("/usr/bin/findmnt", "-nro", "PARTUUID", "--mountpoint", "/efi")
    check(re.fullmatch(r"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}", guid),
          "invalid-layout")
    kernel = os.uname().release if version is None else version
    check(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9~+._-]{0,126}", kernel), "kernel")
    image = ESP / f"EFI/Linux/linux-{kernel}.efi"
    manifest = Path(str(image) + ".manifest.json")
    check(image.is_file() and manifest.is_file() and (ESP / "EFI/systemd/systemd-bootx64.efi").is_file(),
          "unmanaged")
    m = json.loads(manifest.read_bytes())
    sha = digest(image)
    check(m.get("schema_version") == 1 and m.get("generator") == "rustyuki" and
          m.get("kernel_version") == kernel and m.get("uki_sha256") == sha, "unmanaged")
    check((EFI / "SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c").read_bytes()[4:] == b"\0",
          "secure-boot")
    check("--trial" in call(RUSTY, "activate", "--help")
          and "--kernel-version" in call(RUSTY, "kernel-update", "--help"), "unsupported-cli")
    return data, {"kernel": kernel, "sha": sha, "guid": guid,
                  "cfg": hashlib.sha256(data).hexdigest()}


def journal(record):
    atomic(PENDING, (json.dumps(record, sort_keys=True) + "\n").encode())


def read_pending():
    trusted(PENDING)
    return json.loads(PENDING.read_bytes())


def clear():
    PENDING.unlink()
    sync_parent(PENDING)


def trial(target, new_kernel=None):
    """A routing change reuses the running UKI. An update tests only a new version."""
    check(not PENDING.exists(), "pending")
    data, running = inspect()
    old = config(data)
    update = new_kernel is not None
    if update:
        check(target == old and new_kernel != running["kernel"] and
              re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9~+._-]{0,126}", new_kernel), "kernel")
        image = ESP / f"EFI/Linux/linux-{new_kernel}.efi"
        # Upstream independently uses no-replace writes. Refuse an existing
        # backup or dangling link before even creating a Welcome journal.
        for artifact in (image, image.with_suffix(".prev.efi"), Path(str(image) + ".manifest.json")):
            check(not os.path.lexists(artifact), "existing")
        trusted(Path("/usr/lib/modules") / new_kernel / "vmlinuz")
    else:
        check(target != old, "unchanged")
        replace_backend(data, target)  # check editability before arming
    fw = firmware()
    ids = match_entries(fw, running["guid"], running["kernel"])
    check(fw["once"] is None and efi_value("LoaderEntryOneShot") is None
          and efi_value("LoaderConfigTimeoutOneShot") is None, "foreign-oneshot")
    check(ids.get(old) == fw["current"] == fw["order"][0], "unexpected-default")
    version = new_kernel if update else running["kernel"]
    if update:
        ids = match_entries(fw, running["guid"], version)
        check(DIRECT not in ids, "foreign-entry")
    loader_default = efi_value("LoaderEntryDefault")
    if old == SD:
        expected = "linux-" + running["kernel"] + ".efi"
        check(efi_value("LoaderEntrySelected") == expected, "unexpected-default")
        # A wildcard could select the new image even if the user rejects it.
        if update:
            check((loader_default or loader_file_default()) == expected, "unpinned-default")
    record = {"id": secrets.token_hex(16), "target": target, "identity": dict(running, kernel=version),
              "order": fw["order"], "boot": BOOT_ID.read_text().strip(),
              "entry": ids.get(target), "phase": "preparing", "update": update,
              "loader_default": loader_default}
    journal(record)
    if update:
        # kernel-update does a second known-good check after dracut and never
        # changes the permanent default. It arms exactly once; no activate here.
        call(RUSTY, "--backend", target, "kernel-update", "--kernel-version", version)
        checked, identity = inspect(version)
        check(checked == data and identity["guid"] == running["guid"], "changed")
        record["identity"] = identity
    else:
        call(RUSTY, "--backend", target, "activate", "--kernel-version", version, "--trial")
    after = firmware()
    ids = match_entries(after, running["guid"], version)
    check(target in ids and after["order"] == fw["order"] and
          after["current"] == fw["current"] and
          efi_value("LoaderEntryDefault") == loader_default, "firmware-changed")
    if target == SD:
        check(after["once"] is None and efi_value("LoaderEntryOneShot") ==
              "linux-" + version + ".efi", "trial-failed")
        # A loader selection alone does not route direct firmware boots to the manager.
        if not update:
            call(EFIBOOT, "--bootnext", ids[SD])
    if update:
        # The guarded update sets neither the loader timeout nor an extra
        # loader selector for a direct boot. Those belong to somebody else.
        check(efi_value("LoaderConfigTimeoutOneShot") is None and
              (target == SD or efi_value("LoaderEntryOneShot") is None), "foreign-oneshot")
    final = firmware()
    expected_next = None if update and target == SD else ids[target]
    check(final["once"] == expected_next and final["order"] == fw["order"], "trial-failed")
    journal(dict(record, entry=ids[target], phase="armed"))
    return "armed"


def loader_file_default():
    lines = (ESP / "loader/loader.conf").read_text().splitlines()
    defaults = [line.split()[1] for line in lines if line.split()[:1] == ["default"]
                and len(line.split()) == 2]
    return defaults[0] if len(defaults) == 1 else None


def confirm():
    record = read_pending()
    check(record["phase"] == "armed" and record["boot"] != BOOT_ID.read_text().strip(),
          "restart-first")
    data, identity = inspect()
    check(identity == record["identity"], "changed")
    fw = firmware()
    target = record["target"]
    ids = match_entries(fw, identity["guid"], identity["kernel"])
    check(fw["once"] is None and fw["order"] == record["order"] and
          fw["current"] == record["entry"] == ids.get(target), "wrong-boot")
    if target == SD:
        check(efi_value("LoaderEntrySelected") == "linux-" + identity["kernel"] + ".efi",
              "wrong-boot")
    check(efi_value("LoaderEntryOneShot") is None and efi_value("LoaderConfigTimeoutOneShot") is None,
          "foreign-oneshot")
    check(healthy(), "unhealthy")
    updated = data if record["update"] else replace_backend(data, target)
    check(efi_value("LoaderEntryDefault") == record["loader_default"], "changed")
    default = "linux-" + identity["kernel"] + ".efi"
    order = [fw["current"]] + [n for n in fw["order"] if n != fw["current"]]
    check(CONFIG.read_bytes() == data and firmware() == fw, "changed")
    journal(dict(record, phase="promoting"))
    try:
        # Keep Windows and every other pre-existing entry in their relative order.
        call(RUSTY, "--backend", target, "confirm")
        if target == SD:
            call(BOOTCTL, "set-default", default)
            check(efi_value("LoaderEntryDefault") == default, "changed")
            if order != fw["order"]:
                call(EFIBOOT, "--bootorder", ",".join(order))
        check(firmware()["order"] == order and CONFIG.read_bytes() == data, "changed")
        if updated != data:
            atomic(CONFIG, updated, preserve=True)
        check(CONFIG.read_bytes() == updated, "config-not-saved")
    except Exception:
        # Restore only our own known changes, never overwrite unrelated firmware edits.
        if order != record["order"] and firmware()["order"] == order:
            call(EFIBOOT, "--bootorder", ",".join(record["order"]))
        if target == SD and efi_value("LoaderEntryDefault") == default:
            call(BOOTCTL, "set-default", record["loader_default"] or "")
        if updated != data and CONFIG.read_bytes() == updated:
            atomic(CONFIG, data, preserve=True)
        journal(record)
        raise
    clear()
    return "saved"


def abandon():
    record = read_pending()
    target, ident = record["target"], record["identity"]
    fw = firmware()
    check(fw["order"] == record["order"] and record["phase"] != "promoting", "check-recovery")
    check(efi_value("LoaderEntryDefault") == record["loader_default"], "check-recovery")
    # Check all ownership BEFORE clearing any one-shot. Never cancel the next
    # boot scheduled by another tool while a trial happened to be pending.
    one = efi_value("LoaderEntryOneShot")
    timeout = efi_value("LoaderConfigTimeoutOneShot")
    if fw["once"] or one or timeout:
        check(record["boot"] == BOOT_ID.read_text().strip(), "foreign-oneshot")
    if fw["once"]:
        check(not (record["update"] and target == SD), "foreign-oneshot")
        ids = match_entries(fw, ident["guid"], ident["kernel"])
        check(ids.get(target) == fw["once"] and record["entry"] in (None, fw["once"]),
              "foreign-oneshot")
    check(one is None or (target == SD and one == "linux-" + ident["kernel"] + ".efi"),
          "foreign-oneshot")
    check(timeout is None or (not record["update"] and one and timeout == "3"),
          "foreign-oneshot")
    check(firmware() == fw and efi_value("LoaderEntryOneShot") == one
          and efi_value("LoaderConfigTimeoutOneShot") == timeout, "changed")
    if fw["once"]:
        call(EFIBOOT, "--delete-bootnext")
    if one:
        call(BOOTCTL, "set-oneshot", "")
        if timeout:
            call(BOOTCTL, "set-timeout-oneshot", "")
    after = firmware()
    check(efi_value("LoaderEntryOneShot") is None and efi_value("LoaderConfigTimeoutOneShot") is None
          and after["once"] is None and after["order"] == record["order"], "check-recovery")
    clear()
    return "discarded"


def fingerprint(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()


def running_kernel():
    return os.uname().release


def healthy():
    try:
        health = subprocess.run(["/usr/bin/systemctl", "is-system-running"], check=False, env=ENV,
                                cwd="/", timeout=5, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True)
        return health.returncode == 0 and health.stdout.strip() == "running"
    except (OSError, subprocess.SubprocessError):
        return False


def observe():
    """Privileged read of current UEFI route, not an authorization to keep it."""
    trusted(OBSERVED.parent, True)
    data, identity = inspect()
    fw = firmware()
    ids = match_entries(fw, identity["guid"], identity["kernel"])
    route = next((key for key, entry in ids.items() if entry == fw["current"]), None)
    check(route is not None, "wrong-boot")
    if route == SD:
        check(efi_value("LoaderEntrySelected") == "linux-" + identity["kernel"] + ".efi",
              "wrong-boot")
    # No serial, device path, raw EFI values, EFI payloads or command line in /run.
    record = {"boot": BOOT_ID.read_text().strip(), "route": route, "kernel": identity["kernel"],
              "identity": fingerprint(identity), "entry": fw["current"],
              "order": fingerprint(fw["order"]), "loader": fingerprint(efi_value("LoaderEntryDefault")),
              "clean": fw["once"] is None and efi_value("LoaderEntryOneShot") is None
                       and efi_value("LoaderConfigTimeoutOneShot") is None}
    check(CONFIG.read_bytes() == data and firmware() == fw, "changed")
    atomic(OBSERVED, (json.dumps(record, sort_keys=True) + "\n").encode())
    return {"result": "observed"}


def observation(boot):
    try:
        trusted(OBSERVED.parent, True)
        trusted(OBSERVED)
        seen = json.loads(OBSERVED.read_bytes())
        check(seen["boot"] == boot and seen["kernel"] == running_kernel()
              and seen["route"] in (DIRECT, SD), "not-ready")
        return seen
    except (OSError, TypeError, KeyError, ValueError, Refused):
        return None


def snapshot():
    """The revision binds the user's dialog to one boot and one exact trial.

    This is optimistic concurrency control, not permission. Mutation also
    requires authorization, the transaction lock and live firmware rechecks.
    """
    trusted(CONFIG.parent, True)
    trusted(CONFIG)
    data = CONFIG.read_bytes()
    boot = BOOT_ID.read_text().strip()
    seen = observation(boot)
    rec = read_pending() if PENDING.exists() else None
    rev = fingerprint([hashlib.sha256(data).hexdigest(), boot, rec, seen])
    return config(data), boot, seen, rec, rev


def status():
    current, boot, seen, rec, revision = snapshot()
    active = seen["route"] if seen else None
    out = {"backend": current, "active": active, "running_kernel": running_kernel(),
           "revision": revision, "ready": False, "can_trial": False, "reason": None}
    if rec is None:
        if not seen:
            out["reason"] = "unobserved"
        elif active != current:
            out["reason"] = "wrong-boot"
        elif not seen.get("clean"):
            out["reason"] = "foreign-oneshot"
        elif not healthy():
            out["reason"] = "unhealthy"
        else:
            out["can_trial"] = True
        return out
    ident = rec["identity"]
    out.update(pending=rec["target"], rebooted=rec["boot"] != boot, phase=rec["phase"],
               kernel=ident["kernel"] if rec["update"] else None)
    if rec["phase"] != "armed":
        out["reason"] = "interrupted"
    elif not out["rebooted"]:
        out["reason"] = "restart-first"
    elif not seen:
        out["reason"] = "unobserved"
    elif (active != rec["target"] or seen["entry"] != rec["entry"]
          or seen["kernel"] != ident["kernel"]):
        out["reason"] = "wrong-boot"
    elif (seen["identity"] != fingerprint(ident) or seen["order"] != fingerprint(rec["order"])
          or seen["loader"] != fingerprint(rec["loader_default"]) or not seen["clean"]
          or digest(CONFIG) != ident["cfg"]):
        out["reason"] = "changed"
    elif not healthy():
        out["reason"] = "unhealthy"
    else:
        out["ready"] = True
    return out


def main(args):
    check(not live(), "live")
    if args == ["status"]:
        return status()
    check(os.geteuid() == 0, "auth")
    internal = "PKEXEC_UID" not in os.environ
    if args == ["observe"] and internal:
        return observe()
    kernel_add = len(args) == 2 and args[0] == "kernel-add" and internal
    change = (len(args) == 3 and args[:2] in (["trial", DIRECT], ["trial", SD])) or (
              len(args) == 2 and args[0] in ("confirm", "discard"))
    check(kernel_add or (change and re.fullmatch(r"[a-f0-9]{64}", args[-1])), "invalid-verb")
    STATE.mkdir(mode=0o755, exist_ok=True)
    trusted(STATE, True)
    with (STATE / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Refused("busy") from None
        if kernel_add:
            return {"result": trial(config(CONFIG.read_bytes()), args[1])}
        view = status()
        check(secrets.compare_digest(view["revision"], args[-1]), "stale")
        if args[0] == "trial":
            check(view["can_trial"], view["reason"] or "pending")
            return {"result": trial(args[1])}
        check("pending" in view, "stale")
        if args[0] == "confirm":
            check(view["ready"], view["reason"] or "not-ready")
            return {"result": confirm()}
        return {"result": abandon()}


if __name__ == "__main__":
    try:
        print(json.dumps(main(sys.argv[1:])))
    except Refused as exc:
        print(json.dumps({"error": str(exc)}))
        sys.exit(2)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        print(json.dumps({"error": "check-recovery" if PENDING.exists() else "not-ready"}))
        sys.exit(1)
