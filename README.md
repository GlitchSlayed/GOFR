# GOFR 45 · Strata

A **development build** of a conventional, writable Fedora remix. The intended
live desktop is fullscreen **Strata Shell** with a custom GTK4/libadwaita/Relm4
installer already open. Closing it leaves the desktop running. Reopen it from
Activities or Welcome. On the installed system Welcome offers a reversible
RustyUKI startup trial instead of an install button.

**This is not a tested release ISO.** The installer can only target a new,
explicitly labelled QEMU disk. The supplied Strata alpha requires a Wayland
host for functional input: Weston DRM kiosk handles the seat behind Strata.
There is no GNOME Shell, GDM, Xorg or Xwayland session in this profile.
Nautilus, Text Editor, Calculator, Loupe, Papers and Ptyxis are intentional.
GTK dependencies can still include X client libraries.

- [Build, try and recover](docs/STRATA-SETUP.md)
- [Roadmap, release gates and upstream issues](docs/ROADMAP.md)
- [Source audit, exact inputs, test matrix and release blockers](docs/STRATA-REPORT.md)
- [Welcome and first-login behavior](src/welcome-flutter/README.md)

Run `make test` for the isolated policy suite. Build applications and RPMs as
a normal user, then compose `make strata-root` and `make iso` only inside a
disposable Fedora 45 builder. Never test the disk helper on a host.

The old multi-profile "netinstall" image was an EFI smoke fixture. Its
`/init` printed a message and powered off. It is now `make smoke-iso`,
not the default ISO or a publishable installer. The old [README](docs/legacy/README.md)
and Workstation workflows are retained as historical context, not current
instructions. No release is published by this branch.
