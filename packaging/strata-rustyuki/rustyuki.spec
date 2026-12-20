Name:           rustyuki
Version:        0.2.0
Release:        3.gofr1%{?dist}
Summary:        RustyUKI for GOFR with guarded kernel trials
License:        MIT
URL:            https://github.com/GlitchSlayed/RustyUKI
Source0:        rustyuki-0.2.0.tar.gz
Source1:        config.toml
Source2:        verify-rustyuki.sh
BuildRequires:  cargo
BuildRequires:  rust
BuildRequires:  gcc
BuildRequires:  systemd-rpm-macros
BuildRequires:  bash
BuildRequires:  /usr/bin/sha256sum
Requires:       /usr/bin/sha256sum
Requires:       systemd-boot
Requires:       systemd-ukify
Requires:       util-linux
Requires:       dracut
Requires:       efibootmgr
Provides:       gofr-rustyuki-sha256 = 1
Provides:       gofr-rustyuki-kernel-update = 1
ExclusiveArch:  x86_64

%description
GOFR development build of 2850a3007e6a8cb328d459a3eec74052b55675bd.
Upstream computes SHA-256 and supplies the guarded kernel-update operation.
No scriptlet triggers a boot change or enables automatic confirmation.

%prep
%setup -q

%build
cargo build --frozen --release

%check
bash %{SOURCE2}

%install
install -Dm0755 target/release/rustyuki %{buildroot}%{_bindir}/rustyuki
install -Dm0644 %{SOURCE1} %{buildroot}%{_sysconfdir}/rustyuki/config.toml
install -Dm0755 packaging/90-rustyuki.install %{buildroot}%{_prefix}/lib/kernel/install.d/90-rustyuki.install
install -Dm0644 packaging/rustyuki-boot-confirm.service %{buildroot}%{_unitdir}/rustyuki-boot-confirm.service

%files
%license LICENSE
%{_bindir}/rustyuki
%config(noreplace) %{_sysconfdir}/rustyuki/config.toml
%{_prefix}/lib/kernel/install.d/90-rustyuki.install
%{_unitdir}/rustyuki-boot-confirm.service

%changelog
* Sun Dec 20 2026 GOFR contributors <noreply@localhost> - 0.2.0-3.gofr1
- Use upstream manifest SHA-256 and the non-overwriting kernel-update command.

* Sat Dec 19 2026 GOFR contributors <noreply@localhost> - 0.2.0-2.gofr1
- Verify actual artifact SHA-256 before accepting new images.
