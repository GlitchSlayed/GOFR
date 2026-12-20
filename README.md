# GOFR 45 · Strata

A writable Fedora 45 workstation for x86-64 UEFI. One development profile,
two roots, one Strata session. DNF owns the installed system. There is no
immutable deployment or image-based update service.

**This is source for a disposable QEMU guest, not a tested release ISO.**
Installation is gated to a single, explicitly tagged, zero-filled virtual
disk. Do not use physical drives, passthrough, reusable firmware or production data.

| Where you are | What starts | What persists |
| --- | --- | --- |
| Live ISO | Strata Shell and the Yaru-styled GTK4/libadwaita/Relm4 installer. Close it to explore; reopen it from Activities or Welcome. | Temporary overlay only, until you explicitly confirm installation. |
| Installed guest | Text login via greetd, then the same Strata Shell and the Flutter Welcome tour. | Writable Btrfs `@` and `@home`, normal RPM database, no live user or installer. |
| Later logins | Welcome only until finished, or when a RustyUKI trial needs attention. | Default systemd-boot until a verified one-time trial is explicitly kept. Direct UKI is optional. |

Strata runs fullscreen on Weston DRM kiosk because the supplied Strata
alpha lacks a complete standalone input/seat path. Weston is the host
compositor, not a substitute desktop. GOFR does not start GNOME Shell,
GNOME Session, GDM, Xorg or Xwayland. Native GNOME applications including
Nautilus, Text Editor, Calculator, Loupe, Papers and Ptyxis are intentional.
Toolkit dependencies may include X client libraries.

```sh
make plan     # inspect the reviewed profile
make test     # isolated policy and packaging tests; no VM or disk access
make doctor   # report what's missing; does not install anything
```

- [Build, boot, install and recover](docs/STRATA-SETUP.md)
- [Build, session and transaction boundaries](docs/ARCHITECTURE.md)
- [Main-branch refactor report and verification limits](docs/STRATA-REPORT.md)
- [Roadmap and upstream issues](docs/ROADMAP.md)
- [Welcome sources and redistribution terms](src/welcome-flutter/UPSTREAM.md)

The obsolete banner-only ISO, Workstation/Sway kickstarts, vendored boot
blobs, release scripts and old GTK selector are no longer alternate build
paths. They remain in Git history at `6bfb0006`. No target publishes a release.
