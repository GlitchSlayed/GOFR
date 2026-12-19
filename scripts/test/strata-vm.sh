#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# A new file-backed disk and a private OVMF variable store. No host disks, USB
# passthrough, networking, folders or privileged access.
set -euo pipefail
cd "$(dirname "$0")/../.."
umask 077
mode="${1:---plan}"
case "$mode" in
  --live|--installed|--plan) ;;
  *) echo 'Usage: strata-vm.sh --plan|--live|--installed' >&2; exit 2 ;;
esac
[[ $# -le 1 && ! -L out && ! -L out/strata-vm ]] || exit 2
iso=out/gofr-45-strata-live-x86_64.iso
vm=out/strata-vm
disk="$vm/test.qcow2"
vars="$vm/OVMF_VARS.fd"
code=/usr/share/edk2/ovmf/OVMF_CODE.fd
template=/usr/share/edk2/ovmf/OVMF_VARS.fd
if [[ ! -f $code || ! -f $template ]]; then
    code=/usr/share/OVMF/OVMF_CODE_4M.fd
    template=/usr/share/OVMF/OVMF_VARS_4M.fd
fi
media=()
if [[ $mode != --installed ]]; then
    media=(-drive "file=$iso,media=cdrom,format=raw,readonly=on" -boot once=d)
fi
args=(-machine q35,accel=kvm:tcg -cpu max -m 8192 -smp 4 -nic none -no-reboot
      -vga none -device virtio-vga -device qemu-xhci -device usb-tablet
      -drive "if=pflash,format=raw,readonly=on,file=$code"
      -drive "if=pflash,format=raw,file=$vars"
      -drive "if=none,format=qcow2,id=test,file=$disk"
      -device virtio-blk-pci,drive=test,serial=GOFR-TEST-01
      -monitor none -serial "file:$vm/serial.log")
if [[ $mode == --plan ]]; then
    printf 'Guest plan only (not a boot): '
    printf '%q ' qemu-system-x86_64 "${args[@]}" "${media[@]}"
    printf '\n'
    exit 0
fi
[[ $EUID != 0 ]] || { echo 'Never run the test VM as root.' >&2; exit 2; }
command -v qemu-system-x86_64 >/dev/null
command -v qemu-img >/dev/null
[[ -f $code && -f $template ]] || { echo 'Install matching OVMF CODE and VARS images.' >&2; exit 2; }
if [[ $mode == --live ]]; then
    [[ -f $iso && ! -L $iso && ! -e $vm ]] || { echo 'Use a fresh output tree and verified ISO.' >&2; exit 2; }
    (cd out && sha256sum -c "$(basename "$iso").sha256")
    mkdir "$vm"
    cp "$template" "$vars"
    qemu-img create -f qcow2 "$disk" 48G
else
    [[ -f $disk && -f $vars && ! -L $disk && ! -L $vars && ! -L $vm/serial.log ]] || exit 2
    qemu-img info --output=json -f qcow2 "$disk" | python3 -c '
import json, sys
d = json.load(sys.stdin)
if "backing-filename" in d or d["virtual-size"] != (48 << 30):
    raise SystemExit("unexpected guest storage")
'
fi
exec qemu-system-x86_64 "${args[@]}" "${media[@]}"
