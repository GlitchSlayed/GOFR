#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Build a mutable target in a new offline root. This never targets the host's RPM database.
set -euo pipefail
cd "$(dirname "$0")/../.."
umask 022
fail() { echo "Strata root: $*" >&2; exit 2; }
[[ $EUID == 0 && -f /etc/fedora-release && $(rpm -E %fedora) == 45 && $(uname -m) == x86_64 ]] &&
    systemd-detect-virt --quiet --vm || fail 'use a disposable Fedora 45 x86_64 build VM'
[[ ${STRATA_KERNEL:-fedora} == fedora && -z ${STRATA_SHA256:-} && -z ${RUSTYUKI_RPM:-} ]] ||
    fail 'legacy overrides are not supported; review profiles/strata.json instead'
[[ ! -L out && ! -e out/strata-root && ! -L out/strata-root ]] || fail 'use a fresh output tree'
python3 -IB scripts/build/contract.py check
python3 -IB scripts/build/prepare.py verify
# Root consumes only the sealed package, never a caller-supplied source
# checkout or RPM outside the prepared inputs.
STRATA_RPM="$PWD/out/strata-shell/strata-shell.rpm"
strata_pin="$(python3 -IB scripts/build/shell_input.py verify)"
[[ $(sha256sum < "$STRATA_RPM" | cut -d' ' -f1) == "$strata_pin" ]] || fail 'Strata Shell digest mismatch'
[[ $(rpm -qp --qf '%{NAME}:%{ARCH}' "$STRATA_RPM") == strata-shell:x86_64 ]] || fail 'invalid Strata Shell RPM'
backend="$(python3 -IB scripts/build/contract.py backend)"
if [[ $backend == strata-managed-kms ]]; then
    rpm -qp --provides "$STRATA_RPM" | grep -Fx 'strata-managed-seat = 1' >/dev/null ||
        fail 'native selection requires a managed-seat Strata RPM'
fi
for file in /usr/bin/strata-shell /usr/bin/strata-settings \
    /usr/share/xdg-desktop-portal/strata-portals.conf \
    /usr/share/xdg-desktop-portal/portals/strata.portal; do
    rpm -qpl "$STRATA_RPM" | grep -Fx "$file" >/dev/null || fail "Strata RPM lacks $file"
done
shopt -s nullglob
rusty=("$PWD"/out/strata-rustyuki/rustyuki-0.2.0-3.gofr1*.x86_64.rpm)
regreet=("$PWD"/out/gofr-regreet/gofr-regreet-0.5.0-*.x86_64.rpm)
system=("$PWD"/out/strata-system/gofr-strata-system-45.2.0-*.x86_64.rpm)
(( ${#rusty[@]} == 1 && ${#system[@]} == 1 && ${#regreet[@]} == 1 )) || fail 'expected one audited local RPM per component'
[[ $(rpm -qp --qf '%{NAME}:%{VERSION}' "${rusty[0]}") == rustyuki:0.2.0 ]] || fail 'unexpected UKI package'
rpm -qp --provides "${rusty[0]}" | grep -Fx 'gofr-rustyuki-sha256 = 1' >/dev/null || fail 'missing SHA-256 support'
rpm -qp --provides "${rusty[0]}" | grep -Fx 'gofr-rustyuki-kernel-update = 1' >/dev/null || fail 'missing guarded kernel update'
[[ $(rpm -qp --qf '%{NAME}:%{VERSION}' "${regreet[0]}") == gofr-regreet:0.5.0 ]] || fail 'unexpected local ReGreet package'
[[ $(rpm -qp --qf '%{NAME}:%{VERSION}' "${system[0]}") == gofr-strata-system:45.2.0 ]] || fail 'unexpected system package'
greeter="$(python3 -IB scripts/build/contract.py greeter)"
if [[ $greeter == cage-wayland-only ]]; then
    rpm -qp --provides "${regreet[0]}" | grep -Fx 'gofr-regreet-cage-no-x = 1' >/dev/null ||
        fail 'native greeter package lacks the reviewed private kiosk'
fi
work="$(mktemp -d "$PWD/out/.new-installroot-XXXXXXXX")"
root="$work/root"
mkdir -p "$root/etc/kernel/install.d" "$root/run"
install -Dm0644 src/strata-setup/90-gofr-kernel.conf "$root/etc/kernel/install.conf.d/99-gofr-compose.conf"
ln -s /dev/null "$root/etc/kernel/install.d/90-rustyuki.install"
# Build the package list as an argv array. No sourcing/eval of profile contents.
python3 -IB scripts/build/contract.py dnf > "$work/dnf.args"
mapfile -t args < "$work/dnf.args"
dnf=(dnf5 "--installroot=$root" --use-host-config --releasever=45 -y
     --setopt=install_weak_deps=False --setopt=gpgcheck=1)
"${dnf[@]}" "${args[@]}" "${rusty[0]}" "${regreet[0]}" "$STRATA_RPM"
# Kernel scripts must not activate firmware while composing. Only after the main
# transaction finishes does DNF install the reviewed GOFR policy and UI.
unlink "$root/etc/kernel/install.d/90-rustyuki.install"
unlink "$root/etc/kernel/install.conf.d/99-gofr-compose.conf"
"${dnf[@]}" --disable-repo='*' install "${system[0]}"
"${dnf[@]}" clean all
cmp "$root/usr/lib/gofr/strata.json" profiles/strata.json
cmp "$root/etc/rustyuki/config.toml" src/strata-setup/config.toml
[[ -x $root/etc/kernel/install.d/90-rustyuki.install && -x $root/usr/lib/kernel/install.d/90-rustyuki.install ]] ||
    fail 'required hooks unavailable'
install -Dm0644 /dev/null "$root/etc/fstab"
install -Dm0644 /dev/null "$root/etc/machine-id"
install -Dm0644 /dev/null "$root/etc/kernel/cmdline"
echo gofr > "$root/etc/hostname"
ln -sfn os-release.gofr "$root/etc/os-release"
systemctl --root="$root" set-default graphical.target
systemctl --root="$root" enable greetd.service gofr-boot-observe.service NetworkManager.service
systemctl --root="$root" mask sshd.service sshd.socket
# Preserve the desktop policy explicitly without blacklisting device support.
systemctl --root="$root" disable NetworkManager-wait-online.service
if [[ -f $root/usr/lib/systemd/system/ModemManager.service ]]; then
    systemctl --root="$root" disable ModemManager.service
fi
python3 -IB scripts/build/audit-strata.py "$root" --session strata
rpm --root "$root" -qa --qf '%{NAME}-%{VERSION}-%{RELEASE}.%{ARCH}\n' | LC_ALL=C sort > "$work/packages"
printf 'Strata Shell %s\nDesktop %s\n' "$strata_pin" "$backend" > "$work/inputs"
printf 'Strata input %s\n' "$(python3 -IB scripts/build/contract.py strata)" >> "$work/inputs"
printf 'RustyUKI %s\n' "$(python3 -IB scripts/build/contract.py rustyuki)" >> "$work/inputs"
printf 'ReGreet %s\n' "$(python3 -IB scripts/build/contract.py regreet)" >> "$work/inputs"
if [[ $greeter == cage-wayland-only ]]; then
    printf 'Greeter Cage %s\n' "$(python3 -IB scripts/build/contract.py cage)" >> "$work/inputs"
fi
sha256sum "${rusty[0]}" "${system[0]}" "${regreet[0]}" profiles/strata.json >> "$work/inputs"
mv -T "$work/packages" out/strata-packages.txt
mv -T "$work/inputs" out/strata-inputs.txt
mv -T "$root" out/strata-root
unlink "$work/dnf.args"
rmdir "$work"
echo 'Target prepared. No installation media or firmware variables written.'
