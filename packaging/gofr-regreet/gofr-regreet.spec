Name:           gofr-regreet
Version:        0.5.0
Release:        2%{?dist}
Summary:        ReGreet graphical login for GOFR's greetd profile
%if 0%{?_gofr_native_greeter}
License:        GPL-3.0-or-later AND MIT
Source2:        cage-0.3.1.tar.gz
BuildRequires:  binutils
BuildRequires:  meson
BuildRequires:  ninja-build
BuildRequires:  pkgconfig(wlroots-0.20)
BuildRequires:  pkgconfig(wayland-server)
BuildRequires:  pkgconfig(wayland-protocols)
BuildRequires:  pkgconfig(xkbcommon)
BuildRequires:  wayland-devel
Provides:       gofr-regreet-cage-no-x = 1
%else
License:        GPL-3.0-or-later
%endif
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
%if 0%{?_gofr_native_greeter}
Private greeter-only Cage source: b7b774ac957b6d8c7b39f0dcb9ebe19de3e8a45d.
%endif
Native Wayland greeter using Fedora greetd's PAM and IPC. This is not a
session locker and does not install PAM files or replace the login unit.

%prep
%setup -q -n ReGreet-0.5.0
%if 0%{?_gofr_native_greeter}
tar -xzf %{SOURCE2}
# Pin the one upstream detection site. Refuse drift. wlroots' own optional
# support must not turn on Xwayland in this kiosk binary.
cd cage-0.3.1
test "$(grep -c '^have_xwayland = ' meson.build)" = 1
grep -Fx "have_xwayland = wlroots.get_variable(pkgconfig: 'have_xwayland', internal: 'have_xwayland') == 'true'" meson.build
sed -i 's/^have_xwayland = .*/have_xwayland = false/' meson.build
%endif

%build
export SESSION_DIRS=/usr/share/wayland-sessions
export STATE_DIR=/var/lib/greetd/gofr-regreet
export LOG_DIR=/var/lib/greetd/gofr-regreet
cargo build --frozen --release
%if 0%{?_gofr_native_greeter}
meson setup cage-build cage-0.3.1 --wrap-mode=nofallback --buildtype=release -Dman-pages=disabled
meson compile -C cage-build
%endif

%check
%if 0%{?_gofr_native_greeter}
grep -Fx '#define CAGE_HAS_XWAYLAND 0' cage-build/config.h
readelf --dyn-syms --wide cage-build/cage > cage-symbols.txt
grep -F 'wlr_backend_' cage-symbols.txt
if grep -iE 'wlr_xwayland|xcb_connect|XOpenDisplay' cage-symbols.txt; then exit 1; fi
%endif
test "$(target/release/regreet --version)" = "regreet %{version}"
target/release/regreet --help | grep -F -- '--log-level'
target/release/regreet --help | grep -F -- '--config'
grep -aqF /usr/share/wayland-sessions target/release/regreet
grep -aqF /var/lib/greetd/gofr-regreet/state.toml target/release/regreet

%install
%if 0%{?_gofr_native_greeter}
install -Dm0755 cage-build/cage %{buildroot}%{_libexecdir}/gofr-regreet-cage
cp cage-0.3.1/LICENSE LICENSE.cage
%endif
install -Dm0755 target/release/regreet %{buildroot}%{_bindir}/regreet
install -Dm0644 %{SOURCE1} %{buildroot}%{_tmpfilesdir}/gofr-regreet.conf

%files
%if 0%{?_gofr_native_greeter}
%license LICENSE.cage
%{_libexecdir}/gofr-regreet-cage
%endif
%license LICENSE
%{_bindir}/regreet
%{_tmpfilesdir}/gofr-regreet.conf
