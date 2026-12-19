Name:           rustyuki
Version:        0.2.0
Release:        2.gofr1%{?dist}
Summary:        RustyUKI for GOFR with interoperable SHA-256 manifests
License:        MIT
URL:            https://github.com/GlitchSlayed/RustyUKI
Source0:        rustyuki-0.2.0.tar.gz
Source1:        digest.rs
Source2:        apply-digest.py
Source3:        config.toml
BuildRequires:  cargo
BuildRequires:  rust
BuildRequires:  gcc
BuildRequires:  systemd-rpm-macros
BuildRequires:  python3
BuildRequires:  /usr/bin/sha256sum
Requires:       /usr/bin/sha256sum
Requires:       systemd-boot
Requires:       systemd-ukify
Requires:       util-linux
Requires:       dracut
Requires:       efibootmgr
Provides:       gofr-rustyuki-sha256 = 1
ExclusiveArch:  x86_64

%description
GOFR development build of f63f10fc6a563fa927b000f54ae667c5d34486da.
The manifest digest is computed by coreutils, not Rust's DefaultHasher.
No scriptlet triggers a boot change or enables automatic confirmation.

%prep
%setup -q
python3 %{SOURCE2} src/build/inspect.rs %{SOURCE1}

%build
cargo build --frozen --release

%check
cargo test --frozen --release --lib gofr_digest_tests
target/release/rustyuki activate --help | grep -F -- '--trial'
target/release/rustyuki generate --help | grep -F -- '--boot-once'
target/release/rustyuki --backend systemd-boot install --help | grep -F -- '--kernel-version'

%install
install -Dm0755 target/release/rustyuki %{buildroot}%{_bindir}/rustyuki
install -Dm0644 %{SOURCE3} %{buildroot}%{_sysconfdir}/rustyuki/config.toml
install -Dm0755 packaging/90-rustyuki.install %{buildroot}%{_prefix}/lib/kernel/install.d/90-rustyuki.install
install -Dm0644 packaging/rustyuki-boot-confirm.service %{buildroot}%{_unitdir}/rustyuki-boot-confirm.service

%files
%license LICENSE
%{_bindir}/rustyuki
%config(noreplace) %{_sysconfdir}/rustyuki/config.toml
%{_prefix}/lib/kernel/install.d/90-rustyuki.install
%{_unitdir}/rustyuki-boot-confirm.service

%changelog
* Sat Dec 19 2026 GOFR contributors <noreply@localhost> - 0.2.0-2.gofr1
- Verify actual artifact SHA-256 before accepting new images.
