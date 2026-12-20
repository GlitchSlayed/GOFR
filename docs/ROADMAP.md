# GOFR 45 Strata roadmap

**Current status: development source, not a boot-tested release.** See the
[refactor report](STRATA-REPORT.md) for current evidence. Native builds,
a graphical live boot, disk deployment, and boot recovery are open gates. The unsigned test profile is for a disposable
file-backed UEFI QEMU guest, never a real disk.

The goal is a writable Fedora system managed by DNF, with Strata as its
Wayland desktop. The GTK4/libadwaita/Relm4 installer remains separate from
the Flutter Welcome tour. Until Strata can take a native seat, the development
image uses a Weston DRM kiosk as its Wayland host, not another desktop
shell. There is no GNOME Shell, GDM or Xwayland session in this profile.

## GOFR delivery gates

Work through these in order. Record actual package versions and test evidence
rather than promoting the EFI smoke test or fixture tests to a release result.

1. **Boot the live desktop** ([GOFR #1](https://github.com/GlitchSlayed/GOFR/issues/1)).
   Build with Fedora 45 from recorded inputs; lock the native installer's
   dependencies; compile and stage the apps. Compose verified media. Boot a
   disposable guest and exercise keyboard, pointer, installer, Welcome,
   Settings and portal behavior with enforcing SELinux.
2. **Install, reboot and recover in a disposable guest**
   ([GOFR #2](https://github.com/GlitchSlayed/GOFR/issues/2)). Confirm clean repeat installations,
   first login, persistent files and correct Btrfs/ESP layout. Validate
   systemd-boot and Direct UKI trials, keep/discard, interrupted boot-policy
   changes, kernel updates, and retention of a known-good boot path.
3. **Meet the release safety gates** ([GOFR #3](https://github.com/GlitchSlayed/GOFR/issues/3)).
   Define supported storage layouts and encryption; validate target identity,
   authorization, payload authenticity, and interruption recovery. Verify the
   signed boot/update chain, native Strata session, supported hardware and an
   offline recovery path before publishing media. Do not promote the unsigned
   VM profile into a hardware installer.

## Upstream work

| Owner | Follow-up | Dependency |
| --- | --- | --- |
| Strata Shell | [Native DRM seat and physical input #36](https://github.com/GlitchSlayed/Strata-Shell/issues/36) | Replaces the temporary Weston host after real seat/hardware validation. |
| Strata Shell | [Wayland session and portal packaging #37](https://github.com/GlitchSlayed/Strata-Shell/issues/37) | Supplies the session identity and portal activation now staged in GOFR. |
| RustyUKI | [Standard UKI manifest digest #37](https://github.com/GlitchSlayed/RustyUKI/issues/37) | Integrated at [2850a300](https://github.com/GlitchSlayed/RustyUKI/commit/2850a3007e6a8cb328d459a3eec74052b55675bd); validate built RPM and guest manifests before release. |
| Strata Auth | Shared-session login and lock | Replace interim ReGreet and Strata's separate locker only after real PAM/logind, input and failure-path tests. |
| Strata Appstore | Optional after a reviewed RPM is available | Keep mutable DNF5 and offline setup independent of Store development. |
| RustyUKI | [Existing boot and kernel-install roadmap #29](https://github.com/GlitchSlayed/RustyUKI/issues/29) | Reuse the upstream tracker for trial and package lifecycle work; GOFR #2 covers integration testing. |

[Build and guest test runbook](STRATA-SETUP.md) ·
[Source audit and current test evidence](STRATA-REPORT.md)
