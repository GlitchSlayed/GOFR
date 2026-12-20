Name:           gofr-regreet
Version:        0.5.0
Release:        1%{?dist}
Summary:        ReGreet graphical login for GOFR's greetd profile
License:        GPL-3.0-or-later
URL:            https://github.com/rharish101/ReGreet
Source0:        ReGreet-0.5.0.tar.gz
Source1:        gofr-regreet.tmpfiles
BuildRequires:  cargo
BuildRequires:  rust
BuildRequires:  gcc
BuildRequires:  systemd-rpm-macros
BuildRequires:  pkgconfig(gtk4) >= 4.16
BuildRequires:  pkgconfig(gstreamer-1.0)
BuildRequires:  pkgconfig(pango)
BuildRequires:  pkgconfig(librsvg-2.0)
BuildRequires:  pkgconfig(libseccomp)
Requires:       greetd
Requires:       adwaita-icon-theme
Requires:       accountsservice
ExclusiveArch:  x86_64

%description
GOFR development build of 290e6f8d65b7034c5b63bc950a20bcf8277ebe5f.
Native Wayland greeter using Fedora greetd's PAM and IPC. This is not a
session locker and does not install PAM files or replace the login unit.

%prep
%setup -q -n ReGreet-0.5.0

%build
export SESSION_DIRS=/usr/share/wayland-sessions
export STATE_DIR=/var/lib/greetd/gofr-regreet
export LOG_DIR=/var/lib/greetd/gofr-regreet
cargo build --frozen --release

%check
test "$(target/release/regreet --version)" = "regreet %{version}"
target/release/regreet --help | grep -F -- '--log-level'
target/release/regreet --help | grep -F -- '--config'
grep -aqF /usr/share/wayland-sessions target/release/regreet
grep -aqF /var/lib/greetd/gofr-regreet/state.toml target/release/regreet

%install
install -Dm0755 target/release/regreet %{buildroot}%{_bindir}/regreet
install -Dm0644 %{SOURCE1} %{buildroot}%{_tmpfilesdir}/gofr-regreet.conf

%files
%license LICENSE
%{_bindir}/regreet
%{_tmpfilesdir}/gofr-regreet.conf
