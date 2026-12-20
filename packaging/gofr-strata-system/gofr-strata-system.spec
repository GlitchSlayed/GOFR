Name:           gofr-strata-system
Version:        45.2.0
Release:        4%{?dist}
Summary:        GOFR's installed Strata session, Welcome and boot policy
License:        MIT AND GPL-3.0-only
URL:            https://github.com/GlitchSlayed/GOFR
Source0:        gofr-strata-system-45.2.0.tar.gz
ExclusiveArch:  x86_64
Requires:       fedora-release
Requires:       python3 >= 3.12
Requires:       gofr-rustyuki-sha256 = 1
Requires:       gofr-rustyuki-kernel-update = 1
Requires:       strata-shell
%if 0%{?_gofr_managed_seat}
Requires:       strata-managed-seat = 1
%endif
Requires:       greetd
%if 0%{?_gofr_native_greeter}
Requires:       gofr-regreet-cage-no-x = 1
%else
Requires:       weston
%endif
Requires:       gofr-regreet = 0.5.0
Requires:       swaylock
Requires:       gtk3
Requires:       libadwaita
Requires:       polkit
Requires:       /usr/bin/bootctl
Requires:       /usr/bin/efibootmgr
Conflicts:      gofr-welcome
Conflicts:      gofr-rustyuki-integration
Conflicts:      gofr-boot
# The Flutter engine is a private, prebuilt library within this development
# package. Do not export its SONAME as a public distribution dependency.
%global __provides_exclude_from ^%{_libexecdir}/gofr-welcome/.*$
%global __requires_exclude ^libflutter_linux_gtk[.]so.*$
%global debug_package %{nil}
%global __brp_strip %{nil}
%global __brp_strip_static_archive %{nil}

%description
Prebuilt developer payload from the reviewed system layer. The live installer,
live account and VM-only PolicyKit rule are deliberately not in this package.
This is a local development build, not a distributable source RPM.

%prep
%setup -q

%build
# The Flutter SDK and native checks run as the unprivileged build user before staging.

%install
mkdir -p %{buildroot}
cp -a layer/. %{buildroot}/

%check
test -x %{buildroot}/usr/libexec/gofr-welcome/gofr-welcome
test -x %{buildroot}/usr/libexec/gofr-boot-choice
test -x %{buildroot}/usr/libexec/gofr-graphical-greeter
test ! -e %{buildroot}/usr/bin/gofr-installer
test ! -e %{buildroot}/usr/libexec/gofr-deploy

%files -f files.list

%changelog
* Sun Dec 20 2026 GOFR contributors <noreply@localhost> - 45.2.0-4
- Add a gated direct Strata desktop for a pinned managed-seat build.

* Sun Dec 20 2026 GOFR contributors <noreply@localhost> - 45.2.0-3
- Stage graphical login with a separate session-lock helper.

* Sun Dec 20 2026 GOFR contributors <noreply@localhost> - 45.2.0-2
- Require guarded kernel trials and include the post-boot checks.

* Sat Dec 19 2026 GOFR contributors <noreply@localhost> - 45.2.0-1
- One DNF-owned Strata profile, independent of the disposable live overlay.
