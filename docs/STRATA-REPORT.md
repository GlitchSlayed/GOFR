# GOFR Strata · integration and boot report

**Verdict: source patch ready for guest bring-up, not a verified bootable release.**
The old ISO could not install an OS. The new source implements the missing
live-root, session, deployment and boot-policy paths. The available build
machine has not produced an ISO or booted the RPM. No host partition, ESP,
firmware setting or account was changed.

**Most important design decision:** use the supplied Strata alpha on a small
Wayland kiosk host for the development build. This is not standalone Strata
DRM. Both the live session and the normal login launch the same Strata shell.
Native Linux apps are clients of Strata, not clients of its display host.
There is no automatic switch to GNOME, an X server, Sway or a demo desktop.

## Exact artifacts inspected

| Input | Evidence |
| --- | --- |
| GOFR-gofr-strata-welcome.zip | 80 files; Git archive comment `e5c0cb470fbbe3a5105682f9416edbae4e5be988`; SHA-256 `dc0d789c445069559802f83d4858d1e263612544dfafcb6d2bb1d2c2e048980f` |
| Strata-Shell-main.zip | 54,028,383 bytes; archive comment `2c5a7763f91e4a858dec3b9597275b1d4a4447b9`; SHA-256 `7b12735cd7b69b0648a9103c751702863ac5acb1ab8bfe69c1fa4de6a5f8c8f7` |
| strata-shell-0.1.0-alpha.1-fc45.x86_64.rpm | 43,909,396 bytes; header `strata-shell 0.1.0~alpha.1-1.fc45 x86_64`; SHA-256 `a844ab0c6e13b62ff4b04b732f7490591419145cb49c1d39a1420d611f5d4365` |
| RustyUKI | GOFR's [pinned upstream commit](https://github.com/GlitchSlayed/RustyUKI/commit/f63f10fc6a563fa927b000f54ae667c5d34486da), version 0.2.0. Source inspection, not execution of a downloaded RPM. |

Both ZIPs passed the archive integrity test. Git archive comments identify their
reported snapshots, not a verification of the current remote HEAD. The Strata
source archive was read selectively, without following bundled icon links.
The RPM header and its 13,778-member zstd/CPIO payload were inspected without
running scriptlets, installing packages or executing the binaries. The RPM and
source match the interfaces used here; this is not a reproducible-build proof.

## What was actually broken in GOFR

| Finding in the supplied snapshot | Change |
| --- | --- |
| `scripts/build/build-iso.sh` generated a tiny C `/init` that printed a success banner, made a power-off syscall and never started Anaconda, a desktop or a package transaction. Different command lines did not turn it into an installer. | Isolate as `make smoke-iso`. The default `make iso` now builds a separate live root and offline target, a real dracut live initramfs and a RustyUKI-built boot image. |
| `scripts/test/test-iso-boot.sh` recognized this banner as success. The old release workflow could publish both that image and a GNOME Workstation build. | The smoke test can only select legacy fixtures. Active CI runs isolated checks and defines a separate native build job. No automatic release or privileged old workflow. The historical workflows are retained under `docs/legacy/` with disabled extensions. |
| The Workstation script selected GNOME/GDM and ran ukify directly, producing a differently named EFI image, not the managed versioned artifact expected by a RustyUKI chooser. | The Strata branch uses greetd, a single session and pinned RustyUKI for both images. The old release and workstation aliases refuse to publish unverified outputs. |
| The older Welcome package and the new Flutter bundle both owned `/usr/bin/gofr-welcome`; the older package was a session selector, not this tour. | Build only four GOFR distribution RPMs on the new path. Stage the actual Flutter bundle and GTK installer separately. Reject the conflicting package. |
| RPM selection could trust stale sibling files or treat a failed HTTP download as a file. | Separate build directory, exact input digests, queried RPM metadata and an explicit corrected RustyUKI capability. No automatic download of the old binary. |
| A generic first-login autostart file cannot guarantee launch on this Strata version. | Call the startup client once from Strata's own display callback. Do not copy the live account, installer or its permissive VM-only authorization to the installed root. |

The historical scripts are retained for comparison; calling them directly is
not the new Strata build. The old release pipeline has not been repurposed to
publish an untested image.

## StrataShell: what the actual RPM can and cannot do

**Blocker for standalone KMS: physical input and seat management.**
In the uploaded sources, `src/main.rs:165–174` needs an existing Wayland
display unless `--kms CARD CONNECTOR` is supplied. Native mode opens a DRM card,
acquires DRM master and requests atomic capability in `src/kms/native.rs:58–82`.
The upstream guide, `docs/RUNNING.md:74–92`, calls out active-connector,
physical-input and seat-switching limitations. The selected Smithay features
in `Cargo.toml` lack the libinput and session/libseat backends. The live
production call forwarding input is the winit arm in
`src/output_session.rs:709–710`; `src/input.rs:2166` discards relative
pointer motion. Finding a DRM card or drawing a frame is not proof a user can
type a password, drag a window or click Install.

**Implemented development route.** greetd starts the wrapper on the local seat.
[Weston](https://wayland.pages.freedesktop.org/weston/toc/running-weston.html)
uses DRM, logind and an isolated kiosk shell, not a second desktop with a
panel or applications. The Fedora [Weston package](https://packages.fedoraproject.org/pkgs/weston/weston/fedora-45.html)
contains that kiosk module. Strata runs with:

```text
/usr/bin/strata-shell --fullscreen --allow-software-rendering --shared-session-bus --command /usr/libexec/gofr-strata-ready
```

These flags are in the supplied source and binary. The inner callback requires
a Wayland handshake on a display different from the host. The installer can
be closed and reopened without the kiosk or shell exiting. A shell failure
returns to the greeter; it does not start a replacement DE. The host adds a
composition boundary. There are no latency, accelerated-rendering, multi-GPU
or battery-life results here.

**Session and portal gaps.** The RPM ships `/usr/bin/strata-shell`,
`/usr/bin/strata-settings`, Settings' app entry, `strata.portal` and
`strata-portals.conf`. It does not supply a display-manager session entry
or the service needed to activate the Settings portal on the shared bus.
The GOFR layer supplies both. It invokes Strata's existing
`--appearance-portal` implementation, not a replacement settings service.
`src/startup.rs` reads the user's autostart directory, which explains why
relying on `/etc/xdg/autostart` alone is not enough.

**Desktop identity.** The current RPM advertises `Strata:GNOME` to
shell-launched programs (`src/shell.rs:3324` and private-session code in
`src/app_session.rs`). This is metadata, not a running GNOME session.
GOFR explicitly uses `Strata:X-Strata` for its startup apps. A small **optional
source patch** is included at
`packaging/strata-shell/0001-gofr-desktop-names.patch`. It changes the shell's
child and private-bus desktop names only if `STRATA_GOFR_SESSION=1`, which
the wrapper sets. It applies to the supplied Shell ZIP, not to a binary:

```sh
git -C /path/to/Strata-Shell apply --check /absolute/path/to/GOFR/packaging/strata-shell/0001-gofr-desktop-names.patch
git -C /path/to/Strata-Shell apply /absolute/path/to/GOFR/packaging/strata-shell/0001-gofr-desktop-names.patch
```

Rebuild and review a replacement RPM before opting into a changed digest via
`STRATA_SHA256`. The supplied RPM has not been modified. The source patch
does not add native input support.

**No GNOME desktop or X server is different from no GNOME or X libraries.**
The profile explicitly excludes GNOME Shell, Mutter, GNOME Session, GDM,
Xorg and Xwayland servers and checks the RPM list and session paths. Weston
does not receive `--xwayland`. Its [library package](https://packages.fedoraproject.org/pkgs/weston/weston-libs/fedora-45.html)
can include a dormant Xwayland module, not the server. The two owner-supplied
binaries do not directly link libX11; their ELF dependencies include GBM,
xkbcommon, GLib and GTK4/libadwaita for Settings. The RPM needs glibc symbols
up to GLIBC_2.43. The supplied Welcome runner uses GTK3, whose [Fedora package](https://packages.fedoraproject.org/pkgs/gtk3/gtk3/fedora-45.html)
depends on libX11 as well as Wayland. A literal zero-libX11 build would need
a different toolkit build or runner and a separate dependency audit.
[Nautilus](https://packages.fedoraproject.org/pkgs/nautilus/nautilus/fedora-45.html),
Text Editor, Calculator, Loupe, Papers, Ptyxis, GVfs, GTK portals and desktop
schemas are deliberately included. Native display/input and file-picker behavior
still need to be tested in the VM.

**What would retire Weston:** integrate logind/libseat acquisition and pause/
resume for DRM and input, use libinput with hotplug, implement relative pointer
motion without double-applying nested events, handle initial modesetting and
connector selection, and test VT switches, suspend, keyboard layouts, touch,
lock/unlock and unplug/replug. These need compositor work and real seat
testing. No broad permissions on `/dev/input` or root compositor workaround.

## RustyUKI: integration findings

1. **The field named SHA-256 was not SHA-256.** The pinned
   [inspection function](https://github.com/GlitchSlayed/RustyUKI/blob/f63f10fc/src/build/inspect.rs)
   constructs a 64-character value from Rust's DefaultHasher and file size.
   A real SHA-256 verifier rejects it. The checked main-branch source had the
   same implementation. This patch rebuilds the pinned source using Fedora's
   absolute-path `sha256sum`, with file bytes on stdin, output validation and
   two known-answer unit tests. The image and installer independently recompute
   the digest using Python. An unpatched RPM is not silently accepted. The
   separate upstream command-line fingerprint is not treated as a security
   proof. The live build inspects the embedded kernel, dracut module and
   command line; the installer checks its own UUID command line.
2. **The CLI differs by verb.** [Source](https://github.com/GlitchSlayed/RustyUKI/blob/f63f10fc/src/cli.rs)
   uses `activate --trial` for an existing UKI and `generate --boot-once`
   for a new one. GOFR checks for both, matches manifests to the current
   kernel, checks the mounted ESP's GPT identifier and EFI path, refuses
   foreign one-shots, duplicate routes and unmanaged images, and never
   elevates a read-only Welcome status request.
3. **BootNext and loader entries are different controls.** The
   [direct backend](https://github.com/GlitchSlayed/RustyUKI/blob/f63f10fc/src/backend/direct.rs)
   registers a firmware entry. The [manager backend](https://github.com/GlitchSlayed/RustyUKI/blob/f63f10fc/src/backend/systemd_boot.rs)
   selects a loader entry and can call `bootctl update`. Merely selecting an
   entry cannot route a machine booting the UKI directly back through the
   manager. GOFR explicitly arms the manager's BootNext where needed. A
   manager update may touch bootloader files even for a trial. Unexpected
   ordering or another override stops the operation for review.
4. **No silent default changes on a healthy-looking login.** A persisted
   journal precedes the operation. Keep requires a changed boot ID, matching
   entry and UKI, unchanged configuration, the selected manager image when
   appropriate, a healthy system and another user-confirmed authorization.
   A compensating rollback is attempted for recognized changes. Firmware,
   ESP and configuration writes cannot be one atomic transaction. Power
   loss or unrelated edits require inspection; use a snapshot.
5. **Kernel updates:** the [packaged hook](https://github.com/GlitchSlayed/RustyUKI/blob/f63f10fc/packaging/90-rustyuki.install)
   uses plain generate and can return success after recording a failure.
   The new profile shadows it under `/etc/kernel/install.d`, checks the
   existing versioned default, requests a one-time trial for a new version,
   preserves older entries and reports errors. Do not infer kernel health
   from an RPM exit code. Failed or removed images are not automatically
   pruned; keep modules for recovery and monitor the 4 GiB ESP. This is not
   an automatic crash watchdog, saved-Windows preference or unbounded fallback
   system. The firmware picker remains necessary in direct mode.

## Installer and UX

The installer is a separate Relm4/GTK4/libadwaita app. The existing Flutter
Welcome fork remains a tour, not a privileged installer. The guided sequence
takes inspiration from [Vanilla OS](https://github.com/Vanilla-OS/vanilla-installer/blob/main/recipe.json)
and the [elementary installer](https://github.com/elementary/installer/wiki):
try the desktop first, group regional choices, show a plain review before
writes, and separate UI from the system operation. The local
[Yaru](https://github.com/ubuntu/yaru)-inspired palette uses orange and
aubergine with a high-contrast opt-out. No immutable root, A/B deployment,
Albius recipe or copied graphical assets.

The installer runs only in the live image, with a matching local active user,
an unsigned UEFI QEMU/KVM guest and one tagged virtual disk. It checks
signatures, mounts, partitions, holders, disk sequence, available space,
the entire disk for zero bytes and the payload digest, then repeats the
identity check after a [systemd-repart](https://www.freedesktop.org/software/systemd/man/latest/systemd-repart.html)
dry-run. It demands a typed serial before writing. Passwords go through
stdin, not argv or log messages. This reduces accidental writes; it is not
a sandbox against a malicious guest administrator or hostile media. Neither
an inline digest nor the test PolicyKit rule authenticates a malicious ISO.
Storage is unencrypted and a failed install is not transactional.

## Validation record

| Area | Evidence from this run |
| --- | --- |
| GOFR patch | Checked against the original archive contents, including executable modes. Clean application and reverse-check are the delivery gates. |
| Boot policy | 18 Python tests: simulated route changes, exact EFI identity, trial failure, cancellation, manager return, retained Windows order, new kernels, rollback and digest mismatch. |
| Deployment | 12 Python tests: fixture-only disk and account policy, zero/read-length tests, zram handling, payload mismatch, changed destination, dry-run ordering, command construction and offline target filesystem files. No real device opened. |
| Session/media | 11 Python tests: disjoint layers, guest login profiles, package exclusion, simulated socket ownership, correct nested invocation, no host-display fallback, inline profile syntax and checksum utility output. |
| Existing Welcome | 4 original Python staging tests passed. New Flutter widget tests are included but have not run. |
| Static integration | ZIP integrity, RPM header/payload and ELF review, Bash syntax, workflow YAML parse, known digest vectors for coreutils, RustyUKI source replacement and separate Strata source patch application/reversal. |
| Native execution | **Not run.** This environment lacks Cargo/rustc, Flutter/Dart, GTK4/libadwaita development packages, RPM/DNF5, Weston, dracut, UKI/ISO tooling, QEMU and OVMF. The native test stopped at missing Cargo. Package downloads were unavailable here. The media builder correctly rejected this non-Fedora environment. The printed QEMU plan is not a boot. |
| Release acceptance | **Open.** Resolve Fedora packages, compile both apps and the corrected RustyUKI package, boot live media, verify input and GTK/Flutter drawing, test installation twice, reboot both routes and simulate power/interruption in disposable guest snapshots. Validate SELinux, portal activation, networking and audio before wider testing. |

See [the build and test runbook](STRATA-SETUP.md) for the commands. The next
useful result is a real display and input test in the disposable UEFI guest,
not a larger mocked-test count.
