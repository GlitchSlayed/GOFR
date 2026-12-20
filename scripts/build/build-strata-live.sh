#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# An actual live desktop has a dracut live root, not the netinstall smoke init.
set -euo pipefail
cd "$(dirname "$0")/../.."
source_root="$PWD/out/strata-root"
layers="$PWD/out/strata-layers"
launcher=/usr/bin/strata-shell
session=strata
iso="$PWD/out/gofr-45-strata-live-x86_64.iso"
fail() { echo "Strata media: $*" >&2; exit 2; }
[[ $EUID == 0 && -f /etc/fedora-release && $(rpm -E %fedora) == 45 && $(uname -m) == x86_64 ]] && systemd-detect-virt --quiet --vm ||
    fail 'use a disposable Fedora build VM'
python3 -IB scripts/build/prepare.py verify
[[ ! -e $iso && ! -L $iso && ! -L $iso.sha256 && ! -L out && ! -L $source_root && ! -L $layers ]] || fail 'use a fresh output path'
[[ -x $source_root$launcher && -x $source_root/usr/bin/strata-settings ]] ||
    fail 'missing the StrataShell RPM; no substitute shell'
[[ -f $layers/target/usr/share/wayland-sessions/strata.desktop ]] ||
    fail 'missing the GOFR session definition, not shipped by the supplied RPM'
[[ -f $layers/target/usr/libexec/gofr-boot-choice && -x $layers/live/usr/bin/gofr-installer ]] ||
    fail 'stage the two app layers first'
[[ -x $source_root/usr/bin/gofr-welcome && ! -e $source_root/etc/xdg/autostart/io.github.glitchslayed.gofr-welcome.desktop ]] ||
    fail 'missing staged Welcome or conflicting autostart'
[[ ! -e $source_root/usr/lib/gofr/live-system && ! -e $source_root/usr/libexec/gofr-deploy &&
   ! -e $source_root/ostree && ! -e $source_root/sysroot/ostree ]] || fail 'need a clean traditional root'
[[ ! -s $source_root/etc/machine-id && ! -s $source_root/etc/fstab ]] || fail 'use a freshly composed target'
[[ ! -d $source_root/home || -z $(ls -A "$source_root/home") ]] || fail 'do not ship a personal home directory'
! grep -q '^gofr-live:' "$source_root/etc/passwd" || fail 'live account must not be in the target'
for tool in mksquashfs dracut ukify mcopy mmd mkfs.vfat xorriso setfiles openssl rsync rpm lsinitrd objcopy; do
    command -v "$tool" >/dev/null || fail "missing $tool"
done
for path in usr/bin/{rustyuki,wayland-info,pkexec,bootctl,dbus-update-activation-environment} \
    usr/lib/systemd/boot/efi/{linuxx64.efi.stub,systemd-bootx64.efi} \
    etc/selinux/targeted/contexts/files/file_contexts etc/rustyuki/config.toml; do
    [[ -s $source_root/$path ]] || fail "missing $path"
done
shopt -s nullglob
kernels=("$source_root"/usr/lib/modules/*/vmlinuz)
(( ${#kernels[@]} == 1 )) || fail 'provide exactly one kernel with modules'
kernel="${kernels[0]}"
version="$(basename "$(dirname "$kernel")")"
[[ $version =~ ^[0-9a-zA-Z._+~-]+$ ]] || fail 'unsafe kernel release'
work="$(mktemp -d "$PWD/out/.strata-XXXXXXXX")"
trap 'rm -rf -- "$work"' EXIT
tree="$work/root"
disc="$work/disc"
mkdir -p "$tree" "$disc/LiveOS" "$disc/GOFR" "$disc/images"
rsync -aHAXx --numeric-ids "$source_root/" "$tree/"
# All installed apps and policies belong to the one DNF-owned GOFR package.
rpm --root "$tree" -q gofr-strata-system >/dev/null
cmp profiles/strata.json "$tree/usr/lib/gofr/strata.json"
cmp src/strata-setup/config.toml "$tree/etc/rustyuki/config.toml"
mkdir -p "$tree/usr/lib/gofr"
python3 scripts/build/audit-strata.py "$tree" --session "$session"
# This target is captured BEFORE the live user, password policy, installer and
# boot-time command line are added. Never install the running overlay.
setfiles -F -r "$tree" "$tree/etc/selinux/targeted/contexts/files/file_contexts" "$tree"
unpacked="$(du --apparent-size -sb "$tree" | cut -f1)"
mksquashfs "$tree" "$disc/GOFR/target.sqfs" -noappend -comp zstd -no-progress
sum="$(sha256sum "$disc/GOFR/target.sqfs" | cut -d' ' -f1)"
rsync -aHAX --chown=root:root "$layers/live/" "$tree/"
profile_sum="$(sha256sum profiles/strata.json | cut -d' ' -f1)"
printf '{"schema":2,"profile_sha256":"%s","sha256":"%s","unpacked_bytes":%s,"kernel":"%s","launcher":"%s","session":"%s"}\n' \
     "$profile_sum" "$sum" "$unpacked" "$version" "$launcher" "$session" > "$tree/usr/lib/gofr/live-system"
# No reused/default password, no wheel or sudo. The VM helper has its own small policy.
chroot "$tree" /usr/sbin/useradd --create-home --shell /bin/bash gofr-live
printf 'gofr-live:%s\n' "$(openssl rand -hex 24)" | chroot "$tree" /usr/sbin/chpasswd
python3 scripts/build/audit-strata.py "$tree" --session "$session" --live
# The live copy must never auto-confirm a previous trial.
ln -sf /dev/null "$tree/etc/systemd/system/rustyuki-boot-confirm.service"
ln -sf /dev/null "$tree/etc/systemd/system/systemd-boot-update.service"
setfiles -F -r "$tree" "$tree/etc/selinux/targeted/contexts/files/file_contexts" "$tree"
mksquashfs "$tree" "$disc/LiveOS/squashfs.img" -noappend -comp zstd -no-progress
# Both media and installed systems use the same reviewed RustyUKI binary.
# Only change the isolated working tree after packing both payloads. An
# ordinary directory acts as its offline ESP. No NVRAM access or loop mount.
label=GOFR_STRATA_45
cmdline="root=live:CDLABEL=$label rd.live.image rd.live.overlay.overlayfs=1 gofr.live=1 rw console=ttyS0,115200n8 console=tty0"
printf '%s\n' "$cmdline" > "$tree/etc/kernel/cmdline"
mkdir -p "$tree/efi"
[[ -z $(ls -A "$tree/efi") ]] || fail 'staging ESP must be empty'
efi="$tree/usr/lib/systemd/boot/efi"
python3 - "$tree" "$work/live.toml" <<'PY'
import json
from pathlib import Path
import sys
root = Path(sys.argv[1])
text = Path("src/strata-setup/config.toml").read_text()
old = 'extra_args = ["--no-hostonly", "--add", "btrfs systemd", "--omit", "dmsquash-live"]'
args = ["--no-hostonly", "--add", "dmsquash-live systemd", "--add-drivers",
        "overlay squashfs isofs virtio_blk virtio_pci virtio_gpu sr_mod"]
if text.count(old) != 1:
    raise SystemExit("Unexpected config: review the live dracut profile")
text = text.replace(old, "extra_args = " + json.dumps(args))
stub = root / "usr/lib/systemd/boot/efi/linuxx64.efi.stub"
text = text.replace("extra_args = []", "extra_args = " + json.dumps(["--stub", str(stub)]))
Path(sys.argv[2]).write_text(text)
PY
"$tree/usr/bin/rustyuki" --config "$work/live.toml" --sysroot "$tree" \
    --backend systemd-boot install --kernel-version "$version"
image="linux-$version.efi"
uki="$tree/efi/EFI/Linux/$image"
python3 - "$uki" "$version" <<'PY'
import json, hashlib, sys
from pathlib import Path
image = Path(sys.argv[1])
m = json.loads(Path(str(image) + ".manifest.json").read_bytes())
with image.open("rb") as fh:
    digest = hashlib.file_digest(fh, "sha256").hexdigest()
if not (m.get("generator") == "rustyuki" and m.get("schema_version") == 1 and
        m.get("kernel_version") == sys.argv[2] and m.get("uki_sha256") == digest):
    raise SystemExit("Wrong or unverified live image")
PY
objcopy --dump-section ".cmdline=$work/live.cmdline" --dump-section ".initrd=$work/live.img" \
    --dump-section ".linux=$work/kernel" "$uki" "$work/inspected.efi"
cmp "$kernel" "$work/kernel" || fail 'wrong kernel in live UKI'
[[ $(tr -d '\000' < "$work/live.cmdline") == "$cmdline" ]] || fail 'unexpected live command line'
lsinitrd -m "$work/live.img" > "$work/live.modules"
grep -q 'dmsquash-live' "$work/live.modules" || fail 'missing live root dracut module'
# Scale the FAT boot partition with the generated UKI rather than a 128 MiB constant.
fat="$disc/images/efiboot.img"
truncate -s "$(( $(stat -c %s "$uki") / 1048576 + 96 ))M" "$fat"
mkfs.vfat -F 32 -n GOFR_LIVE "$fat"
mmd -i "$fat" ::EFI ::EFI/BOOT ::EFI/Linux ::loader
mcopy -i "$fat" "$efi/systemd-bootx64.efi" ::EFI/BOOT/BOOTX64.EFI
mcopy -i "$fat" "$uki" "::EFI/Linux/$image"
mcopy -i "$fat" "$uki.manifest.json" "::EFI/Linux/$image.manifest.json"
printf 'default %s\ntimeout 0\nauto-entries no\n' "$image" > "$work/loader.conf"
mcopy -i "$fat" "$work/loader.conf" ::loader/loader.conf
xorriso -as mkisofs -iso-level 3 -R -J -V "$label" \
    -e images/efiboot.img -no-emul-boot \
    -o "$work/live.iso" "$disc"
xorriso -indev "$work/live.iso" -report_el_torito plain > "$work/catalog"
grep -q UEFI "$work/catalog" || fail 'missing EFI El Torito boot entry'
mv -n "$work/live.iso" "$iso"
(cd out && sha256sum "$(basename "$iso")" > "$(basename "$iso").sha256")
echo "Created $iso (unsigned; disposable UEFI VM testing only)"
