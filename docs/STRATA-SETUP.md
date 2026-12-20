# Build and test GOFR Strata

Use two guests: an isolated, disposable Fedora 45 x86-64 **builder**, and
the separate file-backed UEFI **test guest**. No raw devices. The test guest
has Secure Boot disabled and unencrypted storage. See the [roadmap](ROADMAP.md)
and [report](STRATA-REPORT.md) before attempting a release.

## Review the patch

The expected source archive is GOFR main at
`6bfb0006da1dd3975ae11e41d5663b97c3893035`. Apply to a clean checkout of
that revision. The patch includes the removal of obsolete build paths and
embedded EFI binaries. Do not apply the old Welcome-branch patch first.

**Choose one file.** The commands below use the cumulative main patch. If
you have already applied `GOFR-main-ReGreet.patch` exactly, use
`GOFR-ReGreet-to-native-default-r6.patch` instead in both the apply and reverse
commands. The expected previous index tree (`git write-tree`) is
`11cc10df5c783b32b78361f8a126dcc14a126d52`. Do not apply the incremental
patch on top of the new cumulative one. Keep patch files outside the worktree
or supply their full paths.

```sh
git status --short
git rev-parse HEAD
git apply --check --index GOFR-main-6bfb0006-native-default-r6.patch
git apply --index GOFR-main-6bfb0006-native-default-r6.patch
git diff --cached --check
git diff --cached --stat
make plan
make test
```

No local commits are required to test it. To back out the patch while its
staged changes remain unmodified, first run
`git apply --reverse --check --index GOFR-main-6bfb0006-native-default-r6.patch`,
then use the same command without `--check`. If the check fails, do not
force it or discard your own changes.

## Inputs

Use a dedicated local filesystem, SELinux and xattrs, at least 8 GiB of RAM
and generous free space (plan for 60 GiB or more). Use stock signed Fedora
45 repositories; don't mix in Workstation, Cloud Base or third-party kernel
overrides. These packages are a starting list, not a verified DNF resolution:

```sh
sudo dnf5 install git make gcc gcc-c++ python3 rust cargo rpm-build systemd-rpm-macros \
  pkgconf-pkg-config gtk3-devel gtk4-devel libadwaita-devel clang cmake ninja-build \
  meson 'pkgconfig(wlroots-0.20)' wayland-devel wayland-protocols-devel libxkbcommon-devel \
  libseat-devel libinput-devel systemd-devel libdrm-devel mesa-libgbm-devel libglvnd-devel \
  tar zip unzip xz curl binutils rsync diffutils desktop-file-utils \
  dracut dracut-live systemd-ukify systemd-boot-unsigned mtools dosfstools \
  squashfs-tools xorriso policycoreutils openssl \
  gstreamer1-devel pango-devel librsvg2-devel libseccomp-devel
```

Use the Linux Flutter SDK **3.50.3** on PATH. The CI workflow checks the
SDK archive digest. Supply the reviewed [Strata Shell](https://github.com/GlitchSlayed/Strata-Shell)
r3 Git tree from the [native build instructions](NATIVE-SESSION.md) and a local [RustyUKI](https://github.com/GlitchSlayed/RustyUKI) Git
checkout containing `2850a3007e6a8cb328d459a3eec74052b55675bd`.
The source tree is checked against `profiles/strata.json`. Do not set an arbitrary
hash in the environment. Review any input change as a source change.

Fedora provides greetd and swaylock. GOFR builds its own ReGreet
RPM from the [upstream 0.5.0 commit](https://github.com/rharish101/ReGreet/commit/290e6f8d65b7034c5b63bc950a20bcf8277ebe5f),
not an unofficial Fedora binary or another distro's package. Clone the
official ReGreet repository locally with that commit available. ReGreet needs
GTK 4.16 or newer. The installer still uses its own Yaru styling.

## Build

The checked-in profile builds native Strata and a private Cage for ReGreet.
Follow [the pinned Shell source instructions](NATIVE-SESSION.md) first.

From a fresh checkout with no prepared output, as a normal build user:

```sh
umask 022
unset STRATA_RPM
export STRATA_SRC=/absolute/path/to/Strata-Shell
export CAGE_SRC=/absolute/path/to/cage
export RUSTYUKI_SRC=/absolute/path/to/RustyUKI
export REGREET_SRC=/absolute/path/to/ReGreet
make doctor
make prepare
make verify-prepared
(cd out/strata-shell && sha256sum -c SHA256SUMS)
(cd out/strata-rustyuki && sha256sum -c SHA256SUMS)
(cd out/strata-system && sha256sum -c SHA256SUMS)
(cd out/gofr-regreet && sha256sum -c SHA256SUMS)
```

`make doctor` checks builder tools, the exact Shell tree and all upstream
source commits, without fetching or requiring QEMU. It is not a dependency solver.
`make doctor-guest` instead checks only the machine used to run the test VM.
The first preparation needs upstream Cargo sources and Flutter dependencies.
RustyUKI is archived from the pinned commit, vendored with its lockfile and
built frozen. RPM checks and CI require the upstream digest and guarded trial
tests by name, plus the exact CLI options and update hook.

`prepare` runs the offline suite, native and widget
tests, stages both app layers, produces local developer RPMs and records source
and output fingerprints. The installer has no reviewed Cargo.lock yet. The
first Cargo test resolves it; the release build uses `--locked` and the receipt
includes it. Review and keep the resolved lock before any distribution.
The Flutter lock is enforced. A source or file mode change after preparation
invalidates the receipt. Do not reuse an output directory or reseal stale files.

Only inside the same dedicated disposable builder:

```sh
sudo make compose
(cd out && sha256sum -c gofr-45-strata-live-x86_64.iso.sha256)
```

`make iso` is the same compose operation, not a second step. Keep
`out/strata-packages.txt`, `out/strata-inputs.txt`, `out/strata-prepared.json`
and the ISO checksum together. The receipt detects accidental mixing, not a
malicious builder. There is no automatic upload or release.

For design work, run `cargo run --manifest-path src/installer/Cargo.toml -- --preview`
on a Wayland desktop. The preview uses sample data, never calls the
privileged backend, and accepts the sample serial `GOFR-TEST-01` at review.
Use made-up credentials. The live app automatically enters preview when its
image marker is missing; the helper additionally enforces the actual VM,
boot parameters, user, firmware and disk conditions.

## How it boots

1. The compose snapshots the **installed** root first. It has a standard
   RPM database, DNF, Strata, the Flutter Welcome bundle, native desktop
   applications, the guarded kernel hook and the future-boot helper. It
   contains no user profile, installer executable or live authorization.
2. A separate live layer adds a random-password, non-wheel `gofr-live`
   account, greetd initial login, installer, deployment helper, partition
   definitions and active-local-user PolicyKit rule. A profile audit checks
   each root; the installer never clones a dirty live overlay.
3. RustyUKI runs in offline sysroot mode against a staging ESP. Its dracut
   profile includes dmsquash-live. The build inspects the UKI kernel, initrd,
   command line and SHA-256 manifest, then places it on a dynamically sized
   FAT EFI El Torito image with systemd-boot. The read-only live lower layer
   gets a temporary writable overlay. This is *not* the installed OS model.
4. greetd starts the **same** session wrapper for both profiles. On the stock alpha only, Weston
   runs with DRM, libseat/logind, no user config, a private host socket and
   kiosk-shell only. Strata runs fullscreen on top. Native builds start Strata directly on DRM. Its own `--command`
   callback verifies a private display (distinct from the host when nested) with
   `wayland-info`, imports the display into the shared user bus, starts
   a PolicyKit agent and opens exactly one startup client. The desktop is
   owned by the session, not by either app. No fallback into a different DE.
5. The installer uses a private mount namespace and creates a 4 GiB ESP
   and a writable Btrfs filesystem with `@` and `@home`. It creates your
   account and an explicit UUID command line. The new image is built inside
   the target via RustyUKI, not by copying the live kernel command line.
   SELinux labels and both EFI paths are checked before firmware registration.
   No live account, permanent autologin or display manager profile is copied.

## Guest acceptance procedure

On a graphical Linux test workstation with QEMU, qemu-img and matching
non-Secure-Boot OVMF CODE/VARS files, put the ISO and its sidecar in `out/`.
Run as a normal user. The script uses fixed file-backed storage, an 8 GiB
guest and a fresh, writable copy of the firmware variable store. It does not
pass through physical devices or host folders. Network is off by default.

```sh
make doctor-guest
./scripts/test/strata-vm.sh --plan            # live boot plan, no files
./scripts/test/strata-vm.sh --plan-installed  # same storage, no ISO
make test-iso                           # new VM, never reuse another qcow2
# After installation and guest shutdown:
make test-installed                     # same private VARS + disk, no ISO
```

Each `make test-installed` invocation starts that same guest. A reboot exits
QEMU intentionally; run it again to retain the exact firmware state. Each start
prints a new private `out/strata-vm/serial-XXXXXX.log` path. Keep the disk,
VARS, logs and `firmware.sha256` together. A changed firmware CODE hash or
unexpected VARS size stops reuse. Restore the matching firmware package or
start a fresh test rather than resetting the old variables. The launcher
checks for accidental drift, not hostile guest files. Never import an arbitrary
disk, firmware directory or backing chain.

- **Live:** verify a working pointer and keyboard, installer already open,
  Welcome opens from its link, Try Strata closes only the installer, Activities
  reopens it, and Files + Terminal work. Open a terminal and run
  `gofr-check-session`. It checks actual processes, display, readiness receipt,
  active root type, DNF5, the guarded RustyUKI command and SELinux. On the
  installed system it also checks a route was observed for this kernel. A positive spawn
  receipt is not proof of a painted or interactive window. Confirm that
  dismissing setup leaves the test disk unchanged and temporary files vanish
  after a fresh live boot.
- **Install:** a single 48 GiB blank virtio disk, serial `GOFR-TEST-01`, is
  created by the launcher. Check the selected region and administrator name. Choose Review installation;
  the backend checks the payload and the proposed layout without writing the
  drive. Type the exact serial within 20 minutes before installing.
  Choose a disposable test password. A complete read of the drive checks for
  nonzero data; this may take time. The VM must stay powered throughout.
  A failed write can leave partial partitions. Preserve the redacted
  `/run/gofr-deploy/last-install.json` if present before closing the session.
  Use a fresh disposable VM and fresh firmware variables after any partial write.
- **Installed:** ReGreet should appear on VT1 before Strata. Confirm that a
  rejected login never opens the desktop, then sign in as the target user to
  **GOFR Strata**. Verify the greeter exits before the user session acquires the
  seat, no greeter IPC remains in the desktop environment, and logout returns
  to ReGreet. Check `journalctl -b -u greetd` and SELinux audit logs on error.
  Keep a working spare VT or snapshot for recovery; do not relax PAM,
  device permissions or SELinux. Confirm
  `gofr-check-session`, `findmnt /`, `findmnt /home`, `findmnt /efi`,
  `rpm -q nautilus` and `dnf5 --version`. Confirm a file persists after
  reboot. Welcome should launch until Finish, then remain manually accessible.
  An unresolved trial takes precedence over the completion marker. Run
  **Check this session** at the Recovery stop and inspect any failed probes.
- **Lock (experimental until tested):** use Strata's manual Lock action, not
  ReGreet. A wrong password must not unlock. In a disposable guest, check that
  an already confirmed lock remains opaque and takes no desktop input if
  swaylock dies, then recovers to a new PAM-backed locker. Verify correct
  unlock resumes the same desktop. Check keyboard/pointer focus, multi-output
  transitions and the nested Wayland path with SELinux enforcing. If this
  hasn't passed, sign out before leaving the guest.
- **Future starts:** use `gofr-welcome --boot`. Choose **Direct UKI**,
  review the one-time trial and authorize it. Restart the guest and inspect
  `bootctl status`, `sudo efibootmgr -v` and `systemctl is-system-running`.
  The Startup page shows Default, Running, Trial and the kernel separately.
  Use **Refresh startup status** after services settle. A different boot ID is
  not enough: Keep must stay hidden after fallback or an unhealthy boot.
  Keep the route only after verifying the actual desktop. Repeat back to
  **systemd-boot**. Repeat with Discard, a failed trial, a changed image and
  an unrelated firmware entry. Keep the previous entry available.
- **Updates:** test a signed newer kernel from trusted VM media, both routes,
  old-kernel fallback and ESP space. For a new version the GOFR hook requests
  one `kernel-update` trial, not an immediate permanent selection. Confirm
  unchanged persistent defaults, no new manager timeout, and exactly one of
  `BootNext` (direct) or `LoaderEntryOneShot` (manager). Same-version rebuilds and
  concurrent trials are deliberately blocked. The removal hook retains
  EFI images; it does not guarantee the original kernel modules survive RPM
  removal. Preserve the old kernel RPM until the new one is proven.

## Recovery

The trial changes firmware or a loader one-shot, not the running session.
If it fails, return to the original firmware entry; firmware behavior varies,
so keep the private VM snapshot. Manager mode has timeout zero: hold Space
during startup for its standard picker. Direct mode bypasses that picker;
use the VM firmware menu for another OS or the retained manager.

Inspect `/usr/libexec/gofr-boot-choice status`,
`systemctl status gofr-boot-observe.service`,
`/run/gofr-boot-observe/route.json`, `/var/lib/gofr-boot-choice/pending.json`, `/etc/rustyuki/config.toml`,
`/var/lib/uki-build/pending-failures/`, `bootctl status` and
`sudo efibootmgr -v` before intervening. A preparing record is not proof of
a successful trial. Discard clears only an identified one-shot. If promotion
was interrupted, the order is unexpected or the helper refuses to proceed,
do not blindly remove the journal, edit BootOrder, or force confirmation.
Recover the known-good guest disk and VARS together. A dry-run cannot prove
firmware behavior, a valid SHA-256 is not a Secure Boot signature, and the
VM profile is not evidence of hardware compatibility.
