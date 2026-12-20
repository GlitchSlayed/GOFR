#!/usr/bin/python3 -I
# SPDX-License-Identifier: MIT
"""GOFR live deployment backend. Test policy: a single explicitly tagged blank
virtio disk in a disposable QEMU guest. No erase, real-machine or dual-boot mode.
"""
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import uuid

MEDIA = Path("/run/initramfs/live")
PAYLOAD = MEDIA / "GOFR/target.sqfs"
PROFILE = Path("/usr/lib/gofr/live-system")
DEFS = "/usr/lib/gofr/repart.d"
EFI = Path("/sys/firmware/efi/efivars")
ENV = {"PATH": "/usr/sbin:/usr/bin", "LANG": "C.UTF-8", "HOME": "/root",
       "SYSTEMD_PAGER": "cat", "SYSTEMD_COLORS": "0"}
COLUMN = "NAME,TYPE,SIZE,RM,RO,FSTYPE,PTTYPE,MOUNTPOINTS,SERIAL,MAJ:MIN"
GIB = 1 << 30
RUNTIME = Path("/run/gofr-deploy")
REVIEW = RUNTIME / "review.json"
TRACE = RUNTIME / "last-install.json"
TTL = 20 * 60
# The packaged profile is the same file read by the compositor build and UI.
CONTRACT = (Path("/usr/lib/gofr/strata.json") if Path(__file__).name == "gofr-deploy"
            else Path(__file__).resolve().parents[2] / "profiles/strata.json")
POLICY = json.loads(CONTRACT.read_bytes())
REGION, STORAGE = POLICY["region"], POLICY["storage"]
LOCALES, LAYOUTS, ZONES = (tuple(REGION[k]) for k in ("locales", "layouts", "zones"))
ESP_TYPE = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b"
ROOT_TYPE = "4f68bce3-e8cd-4db1-96e7-fbcaf984b709"
PHASES = ("checking", "partitioning", "copying", "boot", "firmware", "done")
STAGE = None
WRITE_STARTED = False
RECORDING = False


class Stop(Exception):
    pass


def check(ok, reason):
    if not ok:
        raise Stop(reason)


def prepare_runtime():
    RUNTIME.mkdir(mode=0o755, exist_ok=True)
    mode = RUNTIME.lstat()
    check(stat.S_ISDIR(mode.st_mode) and mode.st_uid == 0 and not mode.st_mode & 0o022,
          "live-only")


def save(path, data, mode):
    # Fixed destinations in a root-only-writable volatile directory, never /tmp.
    with tempfile.NamedTemporaryFile(dir=RUNTIME, delete=False) as f:
        name = Path(f.name)
        try:
            os.fchmod(f.fileno(), mode)
            f.write((json.dumps(data, sort_keys=True) + "\n").encode())
            f.flush()
            os.fsync(f.fileno())
            os.replace(name, path)
        finally:
            name.unlink(missing_ok=True)


def checkpoint(stage, reason=None):
    global STAGE, WRITE_STARTED
    check(stage in PHASES, "backend")
    STAGE = stage
    if stage == "partitioning":
        WRITE_STARTED = True
    if RECORDING:
        # No input fields, argv, device identities, account names or passwords in diagnostics.
        save(TRACE, {"schema": 1, "stage": stage, "writes_started": WRITE_STARTED,
                     "reason": reason, "complete": stage == "done" and reason is None}, 0o644)


def fail(reason):
    if RECORDING and STAGE:
        with contextlib.suppress(OSError):
            checkpoint(STAGE, reason)
    emit("error", reason=reason, stage=STAGE, writes_started=WRITE_STARTED)


def run(*args, data=None):
    # Device command output never crosses the privilege boundary.
    result = subprocess.run(args, input=data, env=ENV, cwd="/", text=True,
                            stdin=subprocess.DEVNULL if data is None else None,
                            capture_output=True, check=True)
    return result.stdout.strip()


def emit(event, **fields):
    print(json.dumps({"event": event, **fields}), flush=True)


def phase(stage):
    checkpoint(stage)
    emit(stage)


def progress(kind, completed, total):
    emit("progress", part=kind, completed=completed, total=total)


def checked_json(raw):
    def unique(pairs):
        data = dict(pairs)
        check(len(data) == len(pairs), "invalid-input")
        return data
    check(0 < len(raw) <= 4096, "invalid-input")
    try:
        obj = json.loads(raw, object_pairs_hook=unique)
    except (ValueError, RecursionError, UnicodeError):
        raise Stop("invalid-input") from None
    check(isinstance(obj, dict), "invalid-input")
    return obj


def firmware_order(text):
    lines = [line.partition(":")[2].strip() for line in text.splitlines() if line.startswith("BootOrder:")]
    check(len(lines) == 1 and re.fullmatch(r"[0-9a-fA-F]{4}(,[0-9a-fA-F]{4})*", lines[0])
          and "BootNext:" not in text, "firmware")
    order = lines[0].upper().split(",")
    check(len(order) == len(set(order)), "firmware")
    return order


def initial_firmware():
    text = run("efibootmgr", "--verbose")
    check("GOFR systemd-boot" not in text, "firmware")
    return firmware_order(text)


def eligible(disk):
    """Fail closed on absent keys, opaque media, mounts, partitions or mapper children."""
    name, serial = disk.get("name", ""), disk.get("serial") or ""
    return bool(
        isinstance(name, str) and re.fullmatch(r"vd[a-z]", name)
        and isinstance(serial, str) and re.fullmatch(re.escape(STORAGE["serial_prefix"]) + r"[0-9A-Z]{2,8}", serial)
        and disk.get("type") == "disk" and type(disk.get("size")) is int
        and STORAGE["min_gib"] * GIB <= disk["size"] <= STORAGE["max_gib"] * GIB
        and disk.get("ro") is False and disk.get("rm") is False
        and "fstype" in disk and disk["fstype"] is None
        and "pttype" in disk and disk["pttype"] is None and not disk.get("children")
        and disk.get("mountpoints") in ([], [None])
        and re.fullmatch(r"[0-9]+:[0-9]+", disk.get("maj:min") or "")
    )


CHOICES = {"token", "serial", "name", "locale", "layout", "zone"}


def validate_choices(req, plan):
    check(isinstance(req, dict) and set(req) == CHOICES and all(
        isinstance(value, str) for value in req.values()), "invalid-input")
    check(req["serial"] == plan["serial"] and req["token"] == plan["token"], "changed-drive")
    check(req["locale"] in LOCALES and req["layout"] in LAYOUTS
          and req["zone"] in ZONES, "locale")
    name = req["name"]
    check(isinstance(name, str) and re.fullmatch("[a-z][a-z0-9_]{0,30}", name)
          and name not in ("root", "gofr", "live", "daemon", "nobody"), "username")


def validate_input(req, plan):
    check(isinstance(req, dict) and set(req) == CHOICES | {"secret", "consent"}, "invalid-input")
    validate_choices({k: req[k] for k in CHOICES}, plan)
    check(req["consent"] is True, "consent")
    secret = req["secret"]
    check(isinstance(secret, str) and 12 <= len(secret) <= 128
          and secret.strip() and secret.isprintable() and ":" not in secret, "password")


def review_fingerprint(req):
    return hashlib.sha256(json.dumps({k: req[k] for k in CHOICES}, sort_keys=True).encode()).hexdigest()


def review(req, profile, plan):
    # No password, disk or firmware change. All observations are repeated at deploy.
    validate_choices(req, plan)
    verify_media(profile, req, reporting=False)
    run(*repart(plan["path"], False))
    check(probe(profile) == plan, "changed-drive")
    check(initial_firmware() == profile["boot_order"], "firmware")
    ticket = secrets.token_hex(32)
    save(REVIEW, {"ticket": ticket, "expires": time.monotonic() + TTL,
                  "selection": review_fingerprint(req)}, 0o600)
    emit("reviewed", ticket=ticket, kernel=profile["kernel"], unpacked=profile["unpacked_bytes"])


def consume_review(req, plan):
    ticket = req.pop("ticket", None)
    validate_input(req, plan)
    check(isinstance(ticket, str) and re.fullmatch(r"[a-f0-9]{64}", ticket)
          and REVIEW.is_file() and not REVIEW.is_symlink(), "new-review")
    saved = json.loads(REVIEW.read_bytes())
    check(0 < saved["expires"] - time.monotonic() <= TTL
          and secrets.compare_digest(ticket, saved["ticket"])
          and secrets.compare_digest(review_fingerprint(req), saved["selection"]), "new-review")
    REVIEW.unlink()


def require_rustyuki():
    # Fail before review, partitioning or deployment if an older RPM slipped
    # into the live image. Nothing here builds an image or reads firmware.
    try:
        check("--sysroot" in run("rustyuki", "--help")
              and "--kernel-version" in run("rustyuki", "install", "--help")
              and "--kernel-version" in run("rustyuki", "kernel-update", "--help")
              and "--trial" in run("rustyuki", "activate", "--help"), "uki-cli")
    except (OSError, subprocess.SubprocessError) as err:
        raise Stop("uki-cli") from err


def preflight():
    check(os.geteuid() == 0 and os.environ.get("PKEXEC_UID") == str(pwd.getpwnam("gofr-live").pw_uid),
          "live-only")
    check(PROFILE.is_file() and PROFILE.stat().st_uid == 0 and not PROFILE.stat().st_mode & 0o022,
          "live-only")
    check("gofr.live=1" in Path("/proc/cmdline").read_text().split()
          and MEDIA.is_mount() and os.statvfs(MEDIA).f_flag & os.ST_RDONLY, "live-only")
    check(run("systemd-detect-virt", "--vm") in ("qemu", "kvm"), "vm-only")
    check((EFI / "SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c").read_bytes()[4:] == b"\0",
          "secure-boot")
    for tool in ("systemd-repart", "btrfs", "mount", "umount", "lsblk", "wipefs", "blkid",
                 "udevadm", "bootctl", "rustyuki", "efibootmgr", "unsquashfs", "chroot",
                 "setfiles", "sync", "objcopy", "dracut", "ukify", "mkfs.vfat", "mkfs.btrfs"):
        check(shutil.which(tool, path=ENV["PATH"]), "tools")
    require_rustyuki()
    profile = json.loads(PROFILE.read_bytes())
    profile["boot_order"] = initial_firmware()
    check(profile.get("schema") == 2 and type(profile["unpacked_bytes"]) is int
          and profile["unpacked_bytes"] > 0
          and profile["session"] == "strata" and profile["launcher"] == "/usr/bin/strata-shell"
          and profile["profile_sha256"] == hashlib.sha256(CONTRACT.read_bytes()).hexdigest(),
          "media")
    check(PAYLOAD.is_file() and not PAYLOAD.is_symlink()
          and re.fullmatch(r"[a-f0-9]{64}", profile["sha256"]), "media")
    check(re.fullmatch(r"[0-9A-Za-z][0-9A-Za-z._+~-]{0,126}", profile["kernel"]) and
          re.fullmatch(r"[a-zA-Z0-9._-]+", profile["session"]), "media")
    return profile


def candidate(devices):
    # Fedora's RAM-backed zram swap is reported as TYPE=disk. It cannot be
    # selected, but it must not exclude a single valid virtio test disk.
    whole = [disk for disk in devices if disk.get("type") == "disk" and
             not re.fullmatch(r"zram[0-9]+", disk.get("name") or "")]
    check(len(whole) == 1 and eligible(whole[0]), "no-target")
    return whole[0]


def probe(profile):
    devices = json.loads(run("lsblk", "--json", "--bytes", "--output", COLUMN))["blockdevices"]
    disk = candidate(devices)
    path = "/dev/" + disk["name"]
    sysdev = Path("/sys/class/block") / disk["name"]
    node = os.stat(path, follow_symlinks=False)
    check(stat.S_ISBLK(node.st_mode) and disk["maj:min"] ==
          f"{os.major(node.st_rdev)}:{os.minor(node.st_rdev)}", "changed-drive")
    check("virtio" in str(sysdev.resolve(strict=True)) and not list((sysdev / "holders").iterdir()),
          "no-target")
    check(not json.loads(run("wipefs", "--no-act", "--json", path))["signatures"], "no-target")
    check(disk["size"] >= profile["unpacked_bytes"] + (STORAGE["esp_gib"] + STORAGE["headroom_gib"]) * GIB, "no-space")
    ident = (disk, (sysdev / "diskseq").read_text().strip(),
             Path("/proc/sys/kernel/random/boot_id").read_text().strip(), profile)
    token = hashlib.sha256(json.dumps(ident, sort_keys=True).encode()).hexdigest()
    return {"token": token, "path": path, "serial": disk["serial"], "size": disk["size"]}


def verify_zeroes(stream, size, reporting=False):
    """Signatures alone cannot detect arbitrary data. Require the entire VM disk to be zero."""
    zero = bytes(4 * 1024 * 1024)
    total, last = size, -1
    while size:
        n = min(len(zero), size)
        check(stream.read(n) == zero[:n], "not-blank")
        size -= n
        bucket = (total - size) * 100 // total
        if reporting and bucket > last:
            progress("blank", total - size, total)
            last = bucket
    check(not stream.read(1), "changed-drive")


def verify_blank(plan):
    fd = os.open(plan["path"], os.O_RDONLY | os.O_EXCL | os.O_CLOEXEC | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb", buffering=0) as stream:
        check(stat.S_ISBLK(os.fstat(fd).st_mode), "changed-drive")
        verify_zeroes(stream, plan["size"], reporting=True)


def repart(path, apply):
    return ["systemd-repart", "--empty=require", "--discard=no", "--seed=random",
            "--definitions=" + DEFS, "--dry-run=" + ("no" if apply else "yes"), path]


def verify_media(profile, req, reporting=True):
    with PAYLOAD.open("rb") as f:
        size = os.fstat(f.fileno()).st_size
        check(size > 0, "media")
        hash_state = hashlib.sha256()
        last, count = -1, 0
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            hash_state.update(chunk)
            count += len(chunk)
            bucket = count * 100 // size
            if reporting and bucket > last:
                progress("media", count, size)
                last = bucket
        check(count == size and secrets.compare_digest(hash_state.hexdigest(), profile["sha256"]), "media")
    # Reject an existing account or group before partitioning anything.
    for db in ("passwd", "group"):
        lines = run("unsquashfs", "-cat", str(PAYLOAD), "etc/" + db).splitlines()
        check(lines and not any(x.startswith(req["name"] + ":") for x in lines), "username")


def check_partitions(path):
    run("udevadm", "settle", "--timeout=30")
    tree = json.loads(run("lsblk", "--json", "--bytes", "--paths", "--output",
                          "NAME,TYPE,FSTYPE,UUID,MOUNTPOINTS,SIZE,PARTLABEL,PARTTYPE,PTTYPE", path))["blockdevices"]
    check(len(tree) == 1 and tree[0]["name"] == path and tree[0]["pttype"] == "gpt", "partitions")
    parts = tree[0].get("children", [])
    check(len(parts) == 2, "partitions")
    parts.sort(key=lambda part: part["name"])
    for i, part in enumerate(parts, 1):
        check(part["name"] == path + str(i) and part["type"] == "part"
              and not part.get("children") and part["mountpoints"] in ([], [None])
              and part["fstype"] == ("vfat" if i == 1 else "btrfs")
              and part["partlabel"] == ("GOFR EFI" if i == 1 else "GOFR")
              and (part["parttype"] or "").lower() == (ESP_TYPE if i == 1 else ROOT_TYPE)
              and type(part["size"]) is int
              and (part["size"] == STORAGE["esp_gib"] * GIB if i == 1
                   else part["size"] >= STORAGE["root_min_gib"] * GIB),
              "partitions")
    check(re.fullmatch(r"[a-fA-F0-9]{4}-[a-fA-F0-9]{4}", parts[0]["uuid"]), "partitions")
    guid = str(uuid.UUID(run("blkid", "-s", "PARTUUID", "-o", "value", path + "1")))
    return parts[0]["uuid"], str(uuid.UUID(parts[1]["uuid"])), guid


def write_target(root, req, profile, esp, fs):
    # The payload is composed independently of live settings, accounts and home.
    check(not (root / "usr/lib/gofr/live-system").exists() and
          not (root / "usr/libexec/gofr-deploy").exists() and
          not (root / "usr/bin/gofr-installer").exists() and
          "initial_session" not in (root / "etc/greetd/gofr.toml").read_text(), "live-leak")
    check((root / "usr/lib/modules" / profile["kernel"] / "vmlinuz").is_file(), "kernel")
    (root / "etc/fstab").write_text(
        f"UUID={fs} / btrfs subvol=@,compress=zstd:1 0 0\n"
        f"UUID={fs} /home btrfs subvol=@home,compress=zstd:1 0 0\n"
        f"UUID={esp} /efi vfat umask=0077,shortname=winnt 0 2\n")
    (root / "etc/kernel").mkdir(exist_ok=True)
    (root / "etc/kernel/cmdline").write_text(f"root=UUID={fs} rootflags=subvol=@ rw console=ttyS0,115200n8 console=tty0\n")
    (root / "etc/locale.conf").write_text("LANG=" + req["locale"] + "\n")
    layout = req["layout"]
    (root / "etc/vconsole.conf").write_text("KEYMAP=" + ("uk" if layout == "gb" else layout) + "\n")
    (root / "etc/gofr").mkdir(exist_ok=True)
    (root / "etc/gofr/keyboard").write_text(layout + "\n")
    localtime = root / "etc/localtime"
    localtime.unlink(missing_ok=True)
    localtime.symlink_to("../usr/share/zoneinfo/" + req["zone"])
    check(localtime.is_file(), "locale")
    # The system and Welcome can identify this installation without recording
    # a user name, disk ID, password, UUID or live-session identity.
    (root / "etc/gofr/installation.json").write_text(json.dumps({
        "schema": 1, "variant": "strata", "kernel": profile["kernel"], "storage": "btrfs",
        "initial_route": "systemd-boot", "encryption": False,
        "locale": req["locale"], "layout": layout, "zone": req["zone"]}, sort_keys=True) + "\n")
    (root / "etc/machine-id").write_bytes(b"")
    name = req["name"]
    run("chroot", str(root), "/usr/sbin/useradd", "--create-home", "--groups", "wheel", name)
    run("chroot", str(root), "/usr/sbin/chpasswd", data=name + ":" + req["secret"] + "\n")
    phase("boot")
    run("bootctl", "--root=" + str(root), "--esp-path=/efi", "--no-variables", "install")
    run("rustyuki", "--config", str(root / "etc/rustyuki/config.toml"), "--sysroot", str(root),
        "--backend", "systemd-boot", "install", "--kernel-version", profile["kernel"])
    image = root / "efi/EFI/Linux" / ("linux-" + profile["kernel"] + ".efi")
    m = json.loads(Path(str(image) + ".manifest.json").read_bytes())
    with image.open("rb") as f:
        check(m.get("schema_version") == 1 and m.get("generator") == "rustyuki"
              and m.get("kernel_version") == profile["kernel"]
              and m.get("uki_sha256") == hashlib.file_digest(f, "sha256").hexdigest(), "uki")
    # A valid hash alone doesn't prove the installer embedded the right root.
    run("objcopy", "--dump-section", ".cmdline=" + str(root / "run/gofr-uki-cmdline"),
                  str(image), str(root / "run/gofr-inspect.efi"))
    (root / "run/gofr-inspect.efi").unlink()
    embedded = (root / "run/gofr-uki-cmdline").read_bytes().rstrip(b"\0").decode().split()
    (root / "run/gofr-uki-cmdline").unlink()
    check(embedded == (root / "etc/kernel/cmdline").read_text().split(), "uki")
    check((root / "efi/EFI/systemd/systemd-bootx64.efi").is_file() and
          (root / "efi/EFI/BOOT/BOOTX64.EFI").is_file(), "boot-manager")
    (root / "efi/loader/loader.conf").write_text(
        f"default {image.name}\ntimeout 0\nconsole-mode max\nauto-entries yes\n")
    fc = root / "etc/selinux/targeted/contexts/files/file_contexts"
    run("setfiles", "-F", "-r", str(root), "-e", str(root / "efi"), str(fc), str(root))
    run("sync", "-f", str(root / "efi"))
    run("sync", "-f", str(root))


@contextlib.contextmanager
def mount(source, target, opts):
    run("mount", "-o", opts, source, str(target))
    try:
        yield
    finally:
        run("umount", str(target))


def deploy(req, profile, plan):
    validate_input(req, plan)
    path = plan["path"]
    phase("checking")
    verify_media(profile, req)
    verify_blank(plan)
    run(*repart(path, False))
    check(probe(profile) == plan, "changed-drive")
    check(initial_firmware() == profile["boot_order"], "firmware")
    phase("partitioning")
    run(*repart(path, True))
    esp, fs, guid = check_partitions(path)
    phase("copying")
    # A private mount namespace is torn down even on an unhandled interruption.
    work = Path(tempfile.mkdtemp(prefix="gofr-", dir="/run"))
    try:
        with mount(path + "2", work, "subvolid=5,compress=zstd:1"):
            run("btrfs", "subvolume", "create", str(work / "@"))
            run("btrfs", "subvolume", "create", str(work / "@home"))
        with mount(path + "2", work, "subvol=@,compress=zstd:1"):
            run("unsquashfs", "-no-progress", "-f", "-d", str(work), str(PAYLOAD))
            (work / "home").mkdir(exist_ok=True)
            (work / "efi").mkdir(exist_ok=True)
            with mount(path + "2", work / "home", "subvol=@home,compress=zstd:1"), \
                    mount(path + "1", work / "efi", "umask=0077"):
                write_target(work, req, profile, esp, fs)
    finally:
        # Never recursively remove a mountpoint, even if unmount failed.
        if not work.is_mount():
            work.rmdir()
    check(initial_firmware() == profile["boot_order"], "firmware")
    phase("firmware")
    run("efibootmgr", "--create", "--disk", path, "--part", "1", "--label",
        "GOFR systemd-boot", "--loader", r"\EFI\systemd\systemd-bootx64.efi")
    entries = run("efibootmgr", "--verbose")
    order = firmware_order(entries)
    check(order[1:] == profile["boot_order"], "firmware")
    line = next((s for s in entries.splitlines() if s.upper().startswith("BOOT" + order[0] + "*")), "")
    check("GOFR systemd-boot" in line and f"hd(1,gpt,{guid}," in line.lower()
          and r"\efi\systemd\systemd-bootx64.efi" in line.lower(), "firmware")
    phase("done")


def main(args):
    global RECORDING
    check(args in (["probe"], ["review"], ["install"]), "invalid-verb")
    profile = preflight()
    if args == ["probe"]:
        emit("target", **probe(profile))
        return
    # Serialized review/commit. Never accept device paths or tools from a client.
    req = checked_json(sys.stdin.buffer.read(4097))
    prepare_runtime()
    with (RUNTIME / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Stop("busy") from None
        os.unshare(os.CLONE_NEWNS)
        run("mount", "--make-rprivate", "/")
        plan = probe(profile)
        if args == ["review"]:
            return review(req, profile, plan)
        consume_review(req, plan)
        RECORDING = True
        deploy(req, profile, plan)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except Stop as e:
        fail(str(e))
        sys.exit(2)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        fail("backend")
        sys.exit(1)
