# Changelog

All notable changes to the GOFR (Glitchy's Opinionated Fedora Remix) project are documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/), and releases adhere to Fedora major version alignment with incremental build releases (`<FEDORA_MAJOR>.<INCREMENT>`).

---

## [Unreleased] · Strata development profile

- Replace the parallel legacy builds with one writable Fedora 45 profile,
  separate prepared user artifacts from privileged VM composition, and record
  source and package identities.
- Package the installed Strata session and Flutter Welcome separately from the
  temporary installer overlay. Keep Fedora's greetd configuration untouched.
- Add a single-use installer review, measured read progress and explicit
  recovery states. Gate RustyUKI promotion on the observed running boot.
- Pin upstream RustyUKI 2850a300 for SHA-256 and guarded kernel updates.
  Remove the GOFR digest rewrite; keep independent image verification and
  the Welcome trial journal. Reject an old live CLI before disk review.
- Split builder and guest prerequisites, preserve per-boot serial output
  and check the OVMF pairing on restart. The Store remains optional.
- Use ReGreet in a dedicated native Weston kiosk on installed boots while
  Strata Auth is in development. Retain Fedora PAM and live autologin.
  Include Fedora swaylock for Strata's existing manual lock action, with
  guest validation still required.
- Retire the old kickstarts, static EFI inputs, Python GTK selector and release
  scripts. Earlier entries below describe historical builds, not current support.
  See [the current report](docs/STRATA-REPORT.md) and [runbook](docs/STRATA-SETUP.md).

## [45.4] - 2026-11-10

### Added
- **Libadwaita Welcome & UKI Selector Application (`gofr-welcome`):**
  - Modern GTK 4 / Libadwaita onboarding application (`src/welcome/gofr-welcome`) featuring an architecture overview and interactive graphical UKI backend selection.
  - Automatically records the user's choice to `/tmp/gofr-boot-backend` and hooks into Kickstart (`%post --nochroot`) to configure the target system's `/etc/rustyuki/config.toml` before initial UKI generation.
  - Packaged into official RPM `gofr-welcome` with desktop entry and live-environment autostart support.
- **Instant systemd-boot with 3-Second Failure Recovery Window:**
  - Configured `timeout 0` in `loader.conf` so healthy boots execute immediately with zero seconds countdown.
  - Upstream `RustyUKI` now automatically arms `bootctl set-timeout-oneshot 3` during kernel update trial boots, ensuring an interactive 3-second recovery window is visible if an updated kernel fails or hangs.
  - Clears one-shot timeout upon confirmation (`rustyuki confirm`).
- **Multi-Tiered Fallback Architecture Documentation:**
  - Added comprehensive fallback cascade specifications to `docs/BOOT.md` and `docs/ARCHITECTURE.md`:
    - Direct UKI: Latest UKI (`BootNext`) → Previous UKI (`BootOrder[0]`) → `systemd-boot` emergency rescue menu → UEFI Fallback / GRUB.
    - systemd-boot: Instant default UKI (`timeout 0`) → 3s trial recovery window → Automatic `.prev.efi` fallback → Interactive boot menu (<kbd>Space</kbd>/<kbd>Esc</kbd>) → Fallback bootloader.
- **Upstream RustyUKI Packaging:**
  - Updated integration to consume RustyUKI `0.2.0` (commit `f63f10f`, tag `rpm-nightly-20261110-f63f10fc`).

---

## [45.3] - 2026-11-10

### Fixed & Upstream Alignments
- **Direct UKI Partition Discovery (`util-linux` 2.40+ compatibility):**
  - Resolved `lsblk: unknown column: PARTNUM` failure on modern Fedora systems by querying `PARTN`, falling back to `PARTNUM`, and extracting trailing partition digits via regex in `RustyUKI/src/backend/direct.rs`.
  - Added whole-disk parent device node resolution when inspecting unpartitioned or raw loop devices.
- **`ukify` OS-Release Formatting (`.osrel` PE section integrity):**
  - Resolved `systemd-boot` / `bootctl status` `Bad message` parsing errors by automatically prefixing the `--os-release` file path with `@` (`@{os_release}`) during UKI PE assembly in `RustyUKI/src/build/ukify.rs`.
- **Kernel Install Hook Compatibility:**
  - Added `--kernel` as a first-class alias for `--kernel-version` (`-k`) in the `rustyuki` CLI argument parser.
  - Aligned `/usr/lib/kernel/install.d/90-rustyuki.install` to use canonical `--kernel-version`.
- **Configuration Resolution & Offline Sysroot Safety:**
  - Added fallback search path order (`/etc/rustyuki/config.toml` before `/etc/uki/uki.conf`) in `AppConfig::load()`.
  - Normalized empty `sysroot = ""` configuration values to `None`, preventing accidental invocation of offline sysroot staging modes during live runtime.
  - Removed host dependency on `/usr/bin/which` in `RustyUKI/src/backend/direct.rs` by directly querying `efibootmgr --version` and well-known executable paths.
- **First-Boot SELinux Initialization:**
  - Configured staged raw disk images with `SELINUX=permissive` and `touch /.autorelabel` to ensure unhindered systemd PID 1 startup and clean filesystem relabeling on initial boot before enforcement.

### Added
- **Libadwaita Welcome & UKI Selector (`gofr-welcome`):**
  - Added modern Libadwaita / GTK 4 welcome application (`gofr-welcome`) featuring an architecture overview page and an interactive UKI bootloader selection page (`systemd-boot` vs. `direct`).
  - Automatically records the user's graphical choice to `/tmp/gofr-boot-backend` and hooks into Kickstart (`%post --nochroot`) to configure the target system's `/etc/rustyuki/config.toml` before initial UKI generation.
  - Packaged into official RPM `gofr-welcome` with desktop entry and autostart support in live environments.
- **Dual Console Kernel Output:**
  - Included `console=tty0 console=ttyS0` in the default workstation kernel commandline template to ensure full visibility during both headless virtual machine debugging and physical display usage.
- **Bootloader Backend Documentation:**
  - Comprehensive documentation in `docs/RUSTYUKI_INTEGRATION.md` and `docs/BOOT.md` detailing architecture, tradeoffs, NVRAM entry lifecycles, and rollback behavior for both Direct UKI (`backend = "direct"`) and `systemd-boot` (`backend = "systemd-boot"`).
- **Automated Changelog Integration:**
  - Release pipeline automatically incorporates version-specific changelog notes and verification checksums into GitHub Releases.

### Verified
- **Live QEMU/KVM Virtual Machine Lifecycle:**
  - Verified full boot sequence under UEFI OVMF firmware.
  - Verified Direct UKI (`backend = "direct"`): initial UKI generation, NVRAM `Boot000X` creation, trial boot via `BootNext`, kernel update simulation (7.3.3 -> 7.3.4), `.prev.efi` fallback retention, and `rustyuki confirm` promotion.
  - Verified `systemd-boot` (`backend = "systemd-boot"`): BLS Type #2 auto-discovery, clean `bootctl status` without error, kernel update simulation (7.3.4 -> 7.3.5), and rollback slot restoration.

---

## [45.2] - 2026-11-09

### Added
- **Automated Workstation Image Release Pipeline:**
  - Added GitHub Actions workflow (`release.yml`) for automated builds of full Fedora Workstation images (GNOME + CachyOS kernel).
  - Multipart chunking (`.part00`, `.part01`) of QCOW2 images to respect GitHub Releases 2.0 GiB file upload ceiling.
- **Netinstall Hybrid UEFI ISO:**
  - Lightweight (< 1 GiB) bootable ISO streaming packages live from upstream mirrors with custom preset selections.

---

## [45.1] - 2026-11-05

### Added
- **Initial Baseline Release:**
  - Core GOFR RPM packaging suite (`gofr-release`, `gofr-defaults`, `gofr-boot`, `gofr-rustyuki-integration`).
  - Integration with RustyUKI v0.2.0 for BLS Type #2 UKI management.
  - CachyOS kernel with x86-64-v3 optimizations and Btrfs subvolume layout (`@` and `@home`).
