# GOFR Strata · main refactor and RustyUKI integration report

**Revision note:** This report describes the original alpha and ReGreet
checkpoints. The [new native default](NATIVE-SESSION.md) implements
the Strata seat integration and builds the pinned Shell source. The alpha findings
below still apply to the unchanged stock binary. They are not evidence
for or against the new runtime path. The native release gate remains open.

**Source and isolated tests, not a boot-tested distribution.** The application
patch targets the uploaded main snapshot. No user disk, firmware, credential,
account or remote repository was changed. Use [the runbook](STRATA-SETUP.md)
for application, rollback and guest tests.

## Input identity and provenance

- Main archive `GOFR-main(1).zip`, 335,422 bytes. Archive commit
  `6bfb0006da1dd3975ae11e41d5663b97c3893035`; SHA-256
  `ee9a8ecd4ba6230840cad8892826734ec6878e81590068c537dcf0d1846692a9`.
  The archive passed integrity checks. Its reconstructed **Git tree hash**
  (not a commit) is `356028df08c10d57fd45805153cac1826c5ca815`.
  This is an archive base, not an assertion about a later remote tip.
- The prior integration audit recorded Strata Shell source
  `2c5a7763f91e4a858dec3b9597275b1d4a4447b9` and the owner-supplied
  `strata-shell-0.1.0-alpha.1-fc45.x86_64.rpm`, SHA-256
  `a844ab0c6e13b62ff4b04b732f7490591419145cb49c1d39a1420d611f5d4365`.
  The source and RPM present the interfaces below. This is not a proof that
  the binary was built reproducibly from that source.
- [RustyUKI 0.2.0](https://github.com/GlitchSlayed/RustyUKI/commit/2850a3007e6a8cb328d459a3eec74052b55675bd)
  is pinned by commit, not just its unchanged version string. The new upstream
  code provides real SHA-256 and guarded kernel updates. The old local
  digest replacement is deleted; GOFR still independently hashes the UKIs.
  Neither the old nightly RPM nor a floating latest branch is substituted.

## What changed and why

The supplied main already contained the first Strata integration, as well as
older incompatible build paths. It was worth keeping the two real applications,
the narrow VM-only deployment policy, the known upstream interfaces and the
failure tests. It was not worth preserving multiple ways to create different
artifacts under the same product name.

| Previous risk | New behavior |
| --- | --- |
| Old banner-only EFI image, GNOME Workstation/Sway kickstarts, prebuilt EFI files and release scripts coexisted with Strata. | One Make graph and one reviewed profile. Obsolete paths are removed, not hidden behind more targets. Their exact sources stay in Git history. CI is read-only and does not publish. |
| Multiple sources of package and boot defaults, including a second Welcome executable. | Native apps plus GOFR's installed session and Flutter Welcome are staged once. A local installed-layer RPM owns the GOFR files. The live installer and its authorization are never in that package. |
| A new RPM owning Fedora's existing greetd config would collide. | A [greetd configuration override](https://man.archlinux.org/man/greetd.1.en) selects a separate GOFR file. The [Fedora greetd package](https://packages.fedoraproject.org/pkgs/greetd/greetd/fedora-45.html) retains its config, binary, PAM and service. |
| Multiple kernel handlers might emit competing entries. | A dedicated [kernel-install](https://raw.githubusercontent.com/systemd/systemd/v262/man/kernel-install.xml) layout and generator settings select RustyUKI. Its explicit update hook remains visible, reports failure and does not delete older images. Verify the resolved Fedora hooks during guest testing. |
| The earlier review page was a local summary, not a verified install plan. | Media hash, user/group collision, partition dry-run, target and firmware checks precede a short-lived, single-use review. No password goes to review. The commit repeats potentially stale checks before writes and verifies GPT, filesystems, UKI and boot order. |
| A reboot alone could make Keep visible even after fallback. | A parallel read-only service records managed route evidence. Welcome shows default, actual route, running kernel, pending route and why Keep is unavailable. A stale dialog cannot accept or discard a different trial. |
| Partial failures and recovery were hard to interpret. | Measured byte progress during checks, a redacted volatile installer record, no blind retry after possible writes, refreshable boot status and an opt-in local session report in Welcome. |

**Deliberate reductions.** This profile uses the stock Fedora kernel. The
old CachyOS switch, third-party repo presets, automatic login-shell changes,
alternate desktop builds and historical release jobs are not supported here.
Interactive zoxide and optional Starship integration do not replace system
commands. Review a separate signed kernel/repository policy before adding
another profile. The supplied main roadmap and upstream issue links remain.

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

Rebuild and review a replacement RPM before updating its digest in
`profiles/strata.json`. The supplied RPM has not been modified. The source patch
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

## Interim graphical login and lock

The [Fedora 45 greetd package](https://packages.fedoraproject.org/pkgs/greetd/greetd/fedora-45.html)
owns the service, `greetd` account and PAM services. The profile does not
overwrite them or add an auth stack. No ReGreet package was found in the
Fedora 45 catalog, so the build uses upstream
[0.5.0 at 290e6f8](https://github.com/rharish101/ReGreet/commit/290e6f8d65b7034c5b63bc950a20bcf8277ebe5f)
with Cargo's lockfile and a local RPM. The package limits enumeration to
`/usr/share/wayland-sessions`; the audited image has only Strata there.
A separate pre-login Weston kiosk runs it as greetd. Weston 15 has a
[watched autolaunch section](https://github.com/wayland-mirror/weston/blob/15.0/man/weston.ini.man)
to exit with the greeter and release KMS/input. The user session has new
ownership and sockets. The live config bytes and installer authorization
are unchanged.

The uploaded Shell source at 2c5a7763 creates a private connection for its
existing swaylock action. The exact RPM's executable also contains
`swaylock`, `WAYLAND_SOCKET` and `ext_session_lock_manager_v1`. The
matching source keeps the lock state after a confirmed locker disconnect
and retries the helper; that is source evidence, not proof on a guest
display. Include the stock [Fedora swaylock RPM](https://packages.fedoraproject.org/pkgs/swaylock/swaylock/fedora-45.html)
with its native PAM service, not the Sway desktop. There is no automatic
lock, custom overlay, or ReGreet-based unlocking in GOFR. Real login,
seat teardown, logout, nested lock, locker failure and unlock still need
interactive validation in an enforcing guest.

## WIP boundaries

The builder verified the exact uploaded Shell RPM digest against the profile.
This is evidence of input identity, not a native seat test. A newer Shell must
be re-audited before changing the pin or removing Weston. Strata Appstore is
not a build, install, session or first-login dependency. GOFR requires the
DNF5 package and executable, keeps the root writable, and ships no placeholder
Store launcher. Revisit integration once a reviewed build is available.

## RustyUKI: integration findings

1. **Manifest fix upstream.** The pinned
   [inspection function](https://github.com/GlitchSlayed/RustyUKI/blob/2850a3007e6a8cb328d459a3eec74052b55675bd/src/build/inspect.rs)
   rewinds the image and uses `/usr/bin/sha256sum`. GOFR no longer edits
   Rust source. Its RPM check and read-only CI job require upstream tests
   for known answers, a multi-megabyte artifact, direct UEFI and manager
   trials. The installed-layer RPM requires both capability markers; an
   older 0.2.0 package is not interchangeable. The media builder and installer
   still compare the full payload with independent Python SHA-256 checks.
   A digest detects inconsistency; it does not authenticate unsigned media.
2. **Three distinct [CLI operations](https://github.com/GlitchSlayed/RustyUKI/blob/2850a3007e6a8cb328d459a3eec74052b55675bd/src/cli.rs).**
   Offline `install` prepares the live or target image; `activate --trial`
   changes routes for a known image; `kernel-update --kernel-version`
   builds and arms a new one. The installer probes the required options
   before review or writes. Live boot preference changes remain disabled.
   GOFR verifies the versioned default, ESP, executable and manifest, and
   refuses duplicate or existing targets, backups and foreign one-shots.
3. **BootNext and loader entries are different controls.** The
   [direct backend](https://github.com/GlitchSlayed/RustyUKI/blob/2850a3007e6a8cb328d459a3eec74052b55675bd/src/backend/direct.rs)
   registers a firmware entry. The [manager backend](https://github.com/GlitchSlayed/RustyUKI/blob/2850a3007e6a8cb328d459a3eec74052b55675bd/src/backend/systemd_boot.rs)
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
5. **Kernel updates:** the [guarded operation](https://github.com/GlitchSlayed/RustyUKI/blob/2850a3007e6a8cb328d459a3eec74052b55675bd/src/kernel_update.rs)
   rechecks the persistent choice before and after building, then uses
   BootNext for direct UEFI or `bootctl set-oneshot` for systemd-boot.
   It does not update the manager or request an extra timeout. GOFR keeps
   its [downstream hook](https://github.com/GlitchSlayed/RustyUKI/blob/2850a3007e6a8cb328d459a3eec74052b55675bd/docs/kernel-hook.md)
   in `/etc/kernel/install.d` for Welcome's journal and route checks.
   Only one hook runs. The per-version failure marker and an interrupted
   journal need inspection: an image can exist without being armed. Do
   not run a second activation or reconcile blindly. Removal does not
   automatically prune EFI images. Keep recovery modules and monitor
   the 4 GiB ESP. There is no crash watchdog, saved Windows preference or
   automatic recovery from a hang. A direct boot bypasses the manager.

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

## Verification and open gates

| Area | Evidence |
| --- | --- |
| Main patch | Native Git binary diff, including file modes and reversible deletion of the old EFI blobs. Check, apply and reverse against a clean copy of the supplied main archive, not the older Welcome branch. |
| Boot policy | 30 isolated tests, including manager ↔ direct, preserved foreign boot order, kernel updates, stale dialogs, fallback, unobserved boots, unhealthy systems, cancellation and rollback. Firmware is simulated. |
| Deployment | 18 isolated tests cover strict requests, replay/expiry, disk eligibility, complete zero scan, partition geometry, firmware drift, redaction, package identity, offline configuration and ordering. Disk and firmware commands are mocked. |
| Session and media | 11 tests covering launcher/display boundaries, live-only assets and account, package policy, fixture staging, failed host, checksum utilities and media ordering. |
| Build contracts | 10 tests for invalid profiles, extra partitions, DNF arguments, deterministic staged tar payload, ownership, stale inputs, XDG validation and systemd unit parsing in a disposable root with fixture programs. |
| Builder and guest readiness | 11 fixture tests: independent host checks, local commit and RPM identity, old CLI refusal, receipt validation, packaging gate and two launch paths. Cargo, RustyUKI and QEMU are test doubles here. |
| Graphical login | 6 fixture tests: separate launcher/display, bad account, missing runtime or IPC, Wayland-only session registry, lock dependency and pinned source. Test doubles verify wiring, not authentication or lock security. |
| Existing Welcome staging | 4 tests. Total **90 passing offline checks** in this environment. Bash syntax and CI YAML were checked separately. Both QEMU plans were inspected. The fixture restart is not a boot. |
| Native build and boot | **Not verified.** This environment lacks Cargo/rustc, Flutter/Dart, GTK4 and libadwaita development files, Fedora RPM/DNF5, the live media toolchain and QEMU/OVMF. The native target stopped at missing Cargo. Git transport could not fetch a full RustyUKI checkout here. The immutable upstream source and tests were inspected, not compiled or run. No installable RPM, ISO, actual guest login, lock security, graphics, disk deployment or boot timing is claimed. |

### What still has to happen

1. Build on Fedora 45, retain and review Cargo.lock, resolve the signed Fedora
   package set and run the native Rust and Flutter tests. Inspect actual RPM
   ownership, ELF requirements and the effective kernel-install layout.
2. Boot in a fresh file-backed OVMF guest, exercise keyboard and pointer,
   verify a painted GTK installer and Welcome, close/reopen, use Settings,
   Files, portals and terminal. Check SELinux enforcing and audio/network
   separately. A process or successful display handshake alone is insufficient.
3. Install twice into different new guest disks. Verify persistent files,
   Btrfs mounts, enrolled EFI paths, and both route trials including failed
   starts, discard, keep, restart interruption and a real kernel update.
   Snapshot disk and firmware together before fault testing.
4. Before any hardware release, close the [roadmap gates](ROADMAP.md):
   standalone input, signed media/updates and Secure Boot, real storage
   authorization and recovery, encryption and supported hardware. Do not
   remove the VM fence to simulate completion.
