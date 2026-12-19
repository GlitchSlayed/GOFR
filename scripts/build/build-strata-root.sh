#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Dedicated disposable Fedora 45 build VM only. Never install packages on /.
set -euo pipefail
cd "$(dirname "$0")/../.."
fail() { echo "Strata root: $*" >&2; exit 2; }
[[ $EUID == 0 && -f /etc/fedora-release && $(rpm -E %fedora) == 45 && $(uname -m) == x86_64 ]] &&
    systemd-detect-virt --quiet --vm || fail 'use a disposable Fedora 45 x86_64 build VM'
: "${STRATA_RPM:?Supply the StrataShell RPM}"
: "${RUSTYUKI_RPM:?Supply the audited RustyUKI RPM}"
# Exact owner-provided 0.1.0~alpha.1-1.fc45 artifact; review updates before opting in.
: "${STRATA_SHA256:=a844ab0c6e13b62ff4b04b732f7490591419145cb49c1d39a1420d611f5d4365}"
: "${RUSTYUKI_SHA256:?Provide a trusted RustyUKI RPM digest}"
verify() {
    [[ -f "$1" && ! -L "$1" && "$2" =~ ^[a-f0-9]{64}$ ]] || fail 'invalid RPM input'
    [[ $(sha256sum < "$1" | cut -d' ' -f1) == "$2" ]] || fail "digest mismatch for $1"
    rpm -qp --qf '%{NAME}-%{VERSION}-%{RELEASE}.%{ARCH}\n' "$1"
}
verify "$STRATA_RPM" "$STRATA_SHA256"
[[ $(rpm -qp --qf '%{NAME}:%{ARCH}' "$STRATA_RPM") == strata-shell:x86_64 ]] ||
    fail 'expected an x86_64 strata-shell RPM'
for file in /usr/bin/strata-shell /usr/bin/strata-settings \
    /usr/share/xdg-desktop-portal/strata-portals.conf \
    /usr/share/xdg-desktop-portal/portals/strata.portal; do
    rpm -qpl "$STRATA_RPM" | grep -Fx "$file" >/dev/null || fail "Strata RPM lacks $file"
done
verify "$RUSTYUKI_RPM" "$RUSTYUKI_SHA256"
[[ $(rpm -qp --qf '%{NAME}:%{VERSION}' "$RUSTYUKI_RPM") == rustyuki:0.2.0 ]] ||
    fail 'select the reviewed 0.2.0 GOFR rebuild'
rpm -qp --provides "$RUSTYUKI_RPM" | grep -Fx 'gofr-rustyuki-sha256 = 1' >/dev/null ||
    fail 'use make strata-rustyuki; the stock f63f10fc RPM does not emit SHA-256'
root="$PWD/out/strata-root"
[[ ! -e $root && ! -L $root && ! -L out ]] || fail 'use a fresh local output tree'
shopt -s nullglob
rpms=()
for name in gofr-release gofr-defaults gofr-boot gofr-rustyuki-integration; do
    candidates=(out/rpms/"$name"-[0-9]*.noarch.rpm)
    (( ${#candidates[@]} == 1 )) || fail "need exactly one locally built $name RPM in out/rpms"
    [[ $(rpm -qp --qf '%{NAME}' "${candidates[0]}") == "$name" ]] || fail "invalid $name RPM"
    rpms+=("${candidates[0]}")
done
case "${STRATA_KERNEL:-fedora}" in
  fedora) kernel=(kernel-core kernel-modules kernel-modules-extra) ;;
  cachyos) kernel=(kernel-cachyos) ;; # requires a signed repo configured in this builder
  *) fail 'STRATA_KERNEL must be fedora or cachyos' ;;
esac
# Keep automatic kernel-install hooks from trying to activate an incomplete ESP.
mkdir -p "$root/etc/kernel/install.d" "$root/run"
printf 'layout=none\n' > "$root/etc/kernel/install.conf"
ln -s /dev/null "$root/etc/kernel/install.d/90-rustyuki.install"
# No Workstation group, display manager fallback or weak-dependency desktop.
# Local RPMs are trusted build inputs, network repos retain signature checking.
dnf5 --installroot="$root" --use-host-config --releasever=45 -y \
    --setopt=install_weak_deps=False --setopt=gpgcheck=1 \
    --exclude='gnome-shell*,gnome-session*,gdm,gdm-*,mutter,mutter-*,gnome-initial-setup' \
    --exclude='xorg-x11-server-X*,xorg-x11-xinit,xwayland,xwayland-*,rpm-ostree' \
    install @core "${kernel[@]}" linux-firmware dnf5 systemd systemd-pam systemd-udev \
    greetd greetd-selinux weston weston-libs libseat libinput mate-polkit NetworkManager NetworkManager-wifi wpa_supplicant \
    systemd-boot-unsigned systemd-ukify dracut dracut-live efibootmgr util-linux \
    gtk3 gtk4 libadwaita polkit python3 wayland-utils mesa-dri-drivers mesa-vulkan-drivers \
    mesa-libEGL libglvnd-glx libglvnd-egl libxkbcommon xkeyboard-config \
    pipewire pipewire-pulseaudio wireplumber alsa-sof-firmware \
    binutils btrfs-progs dosfstools squashfs-tools shadow-utils sudo \
    selinux-policy-targeted policycoreutils dbus-broker dbus-daemon dbus-tools tzdata \
    glibc-langpack-{en,de,fr,es} google-noto-sans-fonts google-noto-color-emoji-fonts \
    dconf gsettings-desktop-schemas adwaita-icon-theme yaru-icon-theme yaru-gtk{3,4}-theme \
    xdg-user-dirs xdg-desktop-portal xdg-desktop-portal-gtk \
    nautilus gvfs gnome-text-editor gnome-calculator loupe papers ptyxis \
    "${rpms[@]}" "$RUSTYUKI_RPM" "$STRATA_RPM"
dnf5 --installroot="$root" --use-host-config --releasever=45 clean all
rm -f "$root/etc/kernel/install.conf" "$root/etc/kernel/install.d/90-rustyuki.install"
# Disable expansion into a different desktop profile; logins have only one session.
install -Dm0644 src/strata-setup/config.toml "$root/etc/rustyuki/config.toml"
install -Dm0644 /dev/null "$root/etc/fstab"
install -Dm0644 /dev/null "$root/etc/machine-id"
install -Dm0644 /dev/null "$root/etc/kernel/cmdline"
echo gofr > "$root/etc/hostname"
# Preserve Fedora's vendor ID for DNF's releasever and distribution tools.
cat > "$root/etc/os-release.gofr" <<'EOF'
NAME="GOFR"
PRETTY_NAME="GOFR 45 (Strata)"
VERSION_ID=45
ID=gofr
ID_LIKE=fedora
VARIANT="Strata"
VARIANT_ID=strata
EOF
ln -sfn os-release.gofr "$root/etc/os-release"
systemctl --root="$root" set-default graphical.target
systemctl --root="$root" enable greetd.service NetworkManager.service
systemctl --root="$root" mask sshd.service sshd.socket
# Expose the kernel hook rather than assuming the package includes it.
[[ -x $root/usr/lib/kernel/install.d/90-rustyuki.install ]] || fail 'missing kernel-install hook'
rpm --root "$root" -qa --qf '%{NAME}-%{VERSION}-%{RELEASE}.%{ARCH}\n' | LC_ALL=C sort > out/strata-packages.txt
printf 'RustyUKI %s\nStrataShell %s\n' "$RUSTYUKI_SHA256" "$STRATA_SHA256" > out/strata-inputs.txt
echo 'Offline target populated; no installation media or firmware variables written.'
