#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# A new file-backed disk and a private OVMF variable store. No host disks, USB
# passthrough, networking, folders or privileged access.
set -euo pipefail
cd "$(dirname "$0")/../.."
umask 077
mode="${1:---plan}"
case "$mode" in
  --live|--installed|--plan|--plan-installed|--doctor) ;;
  *) echo 'Usage: strata-vm.sh --doctor|--plan|--plan-installed|--live|--installed' >&2; exit 2 ;;
esac
[[ $# -le 1 && ! -L out && ! -L out/strata-vm ]] || exit 2
iso=out/gofr-45-strata-live-x86_64.iso
vm=out/strata-vm
disk="$vm/test.qcow2"
vars="$vm/OVMF_VARS.fd"
code=/usr/share/edk2/ovmf/OVMF_CODE.fd
template=/usr/share/edk2/ovmf/OVMF_VARS.fd
if [[ ! -f $code || ! -s $code || ! -f $template || ! -s $template ]]; then
    code=/usr/share/OVMF/OVMF_CODE_4M.fd
    template=/usr/share/OVMF/OVMF_VARS_4M.fd
fi
ready() {
    local tool result=0
    for tool in qemu-system-x86_64 qemu-img sha256sum python3 cmp mktemp stat cut; do
        if ! command -v "$tool" >/dev/null; then
            echo "Missing guest host tool: $tool" >&2
            result=1
        fi
    done
    if [[ ! -f $code || ! -s $code || ! -f $template || ! -s $template ]]; then
        echo 'Install matching nonempty OVMF CODE and VARS images.' >&2
        result=1
    fi
    return "$result"
}
if [[ $mode == --doctor ]]; then
    ready
    echo "Guest host tools found. Firmware: $code and $template. No VM started."
    exit 0
fi
media=()
if [[ $mode == --live || $mode == --plan ]]; then
    media=(-drive "file=$iso,media=cdrom,format=raw,readonly=on" -boot once=d)
fi
args=(-machine q35,accel=kvm:tcg -cpu max -m 8192 -smp 4 -nic none -no-reboot
      -vga none -device virtio-vga -device qemu-xhci -device usb-tablet
      -drive "if=pflash,format=raw,readonly=on,file=$code"
      -drive "if=pflash,format=raw,file=$vars"
      -drive "if=none,format=qcow2,id=test,file=$disk"
      -device virtio-blk-pci,drive=test,serial=GOFR-TEST-01
      -monitor none)
if [[ $mode == --plan || $mode == --plan-installed ]]; then
    printf 'Guest plan only (not a boot): '
    printf '%q ' qemu-system-x86_64 "${args[@]}" -serial "file:$vm/serial-XXXXXX.log" "${media[@]}"
    printf '\n'
    exit 0
fi
[[ $EUID != 0 ]] || { echo 'Never run the test VM as root.' >&2; exit 2; }
ready
# Keep this private firmware image paired with the exact CODE used on
# installation. Never reuse variables after an unnoticed OVMF upgrade.
fingerprint="$(sha256sum < "$code" | cut -d' ' -f1)"
if [[ $mode == --live ]]; then
    [[ -f $iso && -s $iso && ! -L $iso && ! -e $vm &&
       -f $iso.sha256 && ! -L $iso.sha256 ]] ||
        { echo 'Use a fresh output tree and verified ISO.' >&2; exit 2; }
    # Compare exactly one line with the fixed image name. Do not let a
    # sidecar select a different file to check.
    (cd out && sha256sum "$(basename "$iso")") | cmp -s - "$iso.sha256" ||
        { echo 'The GOFR ISO does not match its checksum.' >&2; exit 2; }
    mkdir "$vm"
    cp "$template" "$vars"
    printf '%s\n' "$fingerprint" > "$vm/firmware.sha256"
    qemu-img create -f qcow2 "$disk" 48G
else
    [[ -f $disk && -s $disk && -f $vars && -s $vars && ! -L $disk && ! -L $vars &&
       -f $vm/firmware.sha256 && ! -L $vm/firmware.sha256 &&
       $(<"$vm/firmware.sha256") == "$fingerprint" &&
       $(stat -c %s "$vars") == $(stat -Lc %s "$template") ]] ||
        { echo 'Missing or mismatched guest storage or firmware. Do not reset VARS.' >&2; exit 2; }
    qemu-img info --output=json -f qcow2 "$disk" | python3 -c '
import json, sys
d = json.load(sys.stdin)
if d.get("format") != "qcow2" or "backing-filename" in d or d["virtual-size"] != (48 << 30):
    raise SystemExit("unexpected guest storage")
'
fi
serial="$(mktemp "$vm/serial-XXXXXX.log")"
echo "Guest serial log: $serial"
exec qemu-system-x86_64 "${args[@]}" -serial "file:$serial" "${media[@]}"
