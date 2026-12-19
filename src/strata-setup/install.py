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
LOCALES = ("en_US.UTF-8", "en_GB.UTF-8", "de_DE.UTF-8", "es_ES.UTF-8", "fr_FR.UTF-8")
LAYOUTS = ("us", "gb", "de", "es", "fr")
ZONES = ("UTC", "America/New_York", "America/Chicago", "America/Denver",
         "America/Los_Angeles", "Europe/London", "Europe/Berlin",
         "Asia/Kolkata", "Asia/Tokyo", "Australia/Sydney")


class Stop(Exception):
    pass


def check(ok, reason):
    if not ok:
        raise Stop(reason)


def run(*args, data=None):
    # Discard diagnostics rather than exposing secrets or driver output in the UI.
    result = subprocess.run(args, input=data, env=ENV, cwd="/", text=True,
                            stdin=subprocess.DEVNULL if data is None else None,
                            capture_output=True, check=True)
    return result.stdout.strip()


def emit(event, **fields):
    print(json.dumps({"event": event, **fields}), flush=True)


def eligible(disk):
    """Fail closed on absent keys, opaque media, mounts, partitions or mapper children."""
    name, serial = disk.get("name", ""), disk.get("serial") or ""
    return bool(
        isinstance(name, str) and re.fullmatch(r"vd[a-z]", name)
        and isinstance(serial, str) and re.fullmatch(r"GOFR-TEST-[0-9A-Z]{2,8}", serial)
        and disk.get("type") == "disk" and type(disk.get("size")) is int
        and 32 * GIB <= disk["size"] <= 512 * GIB
        and disk.get("ro") is False and disk.get("rm") is False
        and "fstype" in disk and disk["fstype"] is None
        and "pttype" in disk and disk["pttype"] is None and not disk.get("children")
        and disk.get("mountpoints") in ([], [None])
        and re.fullmatch(r"[0-9]+:[0-9]+", disk.get("maj:min") or "")
    )


def validate_input(req, plan):
    check(isinstance(req, dict) and set(req) == {"token", "serial", "name", "secret",
          "locale", "layout", "zone", "consent"}, "invalid-input")
    check(req["consent"] is True and req["serial"] == plan["serial"]
          and req["token"] == plan["token"], "changed-drive")
    name = req["name"]
    check(isinstance(name, str) and re.fullmatch("[a-z][a-z0-9_]{0,30}", name)
          and name not in ("root", "gofr", "live", "daemon", "nobody"), "username")
    secret = req["secret"]
    check(isinstance(secret, str) and 12 <= len(secret) <= 128
          and secret.strip() and secret.isprintable() and ":" not in secret, "password")
    check(req["locale"] in LOCALES and req["layout"] in LAYOUTS
          and req["zone"] in ZONES, "locale")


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
    fw = run("efibootmgr", "--verbose")
    check("BootNext:" not in fw and "GOFR systemd-boot" not in fw, "firmware")
    profile = json.loads(PROFILE.read_bytes())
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
    check(disk["size"] >= profile["unpacked_bytes"] + 10 * GIB, "no-space")
    ident = (disk, (sysdev / "diskseq").read_text().strip(),
             Path("/proc/sys/kernel/random/boot_id").read_text().strip(), profile["sha256"])
    token = hashlib.sha256(json.dumps(ident, sort_keys=True).encode()).hexdigest()
    return {"token": token, "path": path, "serial": disk["serial"], "size": disk["size"]}


def verify_zeroes(stream, size):
    """Signatures alone cannot detect arbitrary data. Require the entire VM disk to be zero."""
    zero = bytes(4 * 1024 * 1024)
    while size:
        n = min(len(zero), size)
        check(stream.read(n) == zero[:n], "not-blank")
        size -= n
    check(not stream.read(1), "changed-drive")


def verify_blank(plan):
    fd = os.open(plan["path"], os.O_RDONLY | os.O_EXCL | os.O_CLOEXEC | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb", buffering=0) as stream:
        check(stat.S_ISBLK(os.fstat(fd).st_mode), "changed-drive")
        verify_zeroes(stream, plan["size"])


def repart(path, apply):
    return ["systemd-repart", "--empty=require", "--discard=no", "--seed=random",
            "--definitions=" + DEFS, "--dry-run=" + ("no" if apply else "yes"), path]


def verify_media(profile, req):
    with PAYLOAD.open("rb") as f:
        check(secrets.compare_digest(hashlib.file_digest(f, "sha256").hexdigest(),
                                     profile["sha256"]), "media")
    # Reject an existing account or group before partitioning anything.
    for db in ("passwd", "group"):
        lines = run("unsquashfs", "-cat", str(PAYLOAD), "etc/" + db).splitlines()
        check(lines and not any(x.startswith(req["name"] + ":") for x in lines), "username")


def check_partitions(path):
    run("udevadm", "settle", "--timeout=30")
    tree = json.loads(run("lsblk", "--json", "--paths", "--output",
                          "NAME,TYPE,FSTYPE,UUID,MOUNTPOINTS", path))["blockdevices"]
    check(len(tree) == 1 and tree[0]["name"] == path, "partitions")
    parts = tree[0].get("children", [])
    check(len(parts) == 2, "partitions")
    parts.sort(key=lambda part: part["name"])
    for i, part in enumerate(parts, 1):
        check(part["name"] == path + str(i) and part["type"] == "part"
              and not part.get("children") and part["mountpoints"] in ([], [None])
              and part["fstype"] == ("vfat" if i == 1 else "btrfs"), "partitions")
    check(re.fullmatch(r"[a-fA-F0-9]{4}-[a-fA-F0-9]{4}", parts[0]["uuid"]), "partitions")
    guid = str(uuid.UUID(run("blkid", "-s", "PARTUUID", "-o", "value", path + "1")))
    return parts[0]["uuid"], str(uuid.UUID(parts[1]["uuid"])), guid


def write_target(root, req, profile, esp, fs):
    # The payload is composed independently of live settings, accounts and home.
    check(not (root / "usr/lib/gofr/live-system").exists() and
          not (root / "usr/libexec/gofr-deploy").exists() and
          not (root / "usr/bin/gofr-installer").exists() and
          "initial_session" not in (root / "etc/greetd/config.toml").read_text(), "live-leak")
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
    (root / "etc/machine-id").write_bytes(b"")
    name = req["name"]
    run("chroot", str(root), "/usr/sbin/useradd", "--create-home", "--groups", "wheel", name)
    run("chroot", str(root), "/usr/sbin/chpasswd", data=name + ":" + req["secret"] + "\n")
    emit("boot")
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
    emit("checking")
    verify_media(profile, req)
    verify_blank(plan)
    run(*repart(path, False))
    check(probe(profile) == plan, "changed-drive")
    emit("partitioning")
    run(*repart(path, True))
    esp, fs, guid = check_partitions(path)
    emit("copying")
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
    emit("firmware")
    run("efibootmgr", "--create", "--disk", path, "--part", "1", "--label",
        "GOFR systemd-boot", "--loader", r"\EFI\systemd\systemd-bootx64.efi")
    entries = run("efibootmgr", "--verbose")
    order = re.search(r"^BootOrder: *([0-9a-f]{4})(?:,|$)", entries, re.I | re.M)
    check(order, "firmware")
    line = next((s for s in entries.splitlines() if s.startswith("Boot" + order[1] + "*")), "")
    check("GOFR systemd-boot" in line and f"hd(1,gpt,{guid}," in line.lower()
          and r"\efi\systemd\systemd-bootx64.efi" in line.lower(), "firmware")
    emit("done")


def main(args):
    check(args in (["probe"], ["install"]), "invalid-verb")
    profile = preflight()
    if args == ["probe"]:
        emit("target", **probe(profile))
        return
    # No shell, path, executable or partition arguments cross the privilege boundary.
    request = sys.stdin.buffer.read(4097)
    check(0 < len(request) <= 4096, "invalid-input")
    req = json.loads(request)
    with open("/run/gofr-deploy.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        os.unshare(os.CLONE_NEWNS)
        run("mount", "--make-rprivate", "/")
        deploy(req, profile, probe(profile))


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except Stop as e:
        emit("error", reason=str(e))
        sys.exit(2)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        emit("error", reason="backend")
        sys.exit(1)
