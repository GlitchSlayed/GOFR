# Building and testing GOFR Strata

See the [GOFR roadmap](ROADMAP.md) for the open release gates and upstream issues.

The goal is a temporary test desktop, then an ordinary DNF-managed installation.
This profile deliberately targets an unsigned, isolated x86-64 UEFI QEMU guest.
It is not a USB installer, a Secure Boot solution, or a safe way to repurpose a
real disk. Do not pass physical devices into the guest. See [the audit](STRATA-REPORT.md)
for what has and has not run.

## Inputs

Use the GOFR Git root at `e5c0cb470fbbe3a5105682f9416edbae4e5be988` or a
fresh extraction of the corresponding archive. Keep a clean copy. Apply the
single outer patch **from that root**:

```sh
git apply --check --whitespace=error-all /path/to/GOFR-Strata-Welcome-live-installer.patch
git apply --whitespace=error-all /path/to/GOFR-Strata-Welcome-live-installer.patch
make test
```

The patch contains no precompiled RPM or alternate Shell. Provide:

- The actual `strata-shell-0.1.0-alpha.1-fc45.x86_64.rpm`. The default expected
  digest in the builder is the one audited in the report. That RPM is enough;
  the full Strata source is only necessary for modifying the compositor.
- A local Git checkout of [RustyUKI](https://github.com/GlitchSlayed/RustyUKI)
  containing commit `f63f10fc6a563fa927b000f54ae667c5d34486da`. The build exports
  that exact commit, vendors its locked Cargo dependencies and rebuilds the
  package with a scoped digest correction. The original checkout is never
  edited. Do not substitute the uncorrected release RPM.
- A clean, disposable Fedora 45 x86-64 build VM with working signed Fedora repos,
  SELinux and xattrs, a local filesystem, at least 8 GiB RAM and ample space
  (allow 60 GiB for tooling, temporary roots and compressed images). Avoid a
  shared host directory. Building is intentionally split from deploying.
- Stable Rust with Cargo and the Flutter **3.50.3** Linux SDK on PATH. The
  Flutter Linux archive hash is pinned in the verification workflow. The new
  installer has no generated Cargo.lock in this source-only patch: review
  and retain the first resolved lock before distributing a release.

Install the build tools **inside the disposable builder only**. This starting
list is not a verified Fedora transaction; a missing package must stop the
build, not trigger a desktop or kernel substitution.

```sh
sudo dnf5 install git make gcc gcc-c++ python3 rust cargo rpm-build systemd-rpm-macros \
  pkgconf-pkg-config gtk3-devel gtk4-devel libadwaita-devel clang cmake ninja-build \
  tar zip unzip xz curl binutils rsync diffutils desktop-file-utils \
  dracut dracut-live systemd-ukify systemd-boot-unsigned mtools dosfstools \
  squashfs-tools xorriso policycoreutils openssl
```

## Build steps

As an unprivileged build user with a clean `out/` directory:

```sh
export STRATA_RPM=/absolute/path/to/strata-shell-0.1.0-alpha.1-fc45.x86_64.rpm
export RUSTYUKI_SRC=/absolute/path/to/RustyUKI
make test
make test-strata-ui
make stage-strata
make strata-rpms
make strata-rustyuki
(cd out/strata-rustyuki && sha256sum -c SHA256SUMS)
export RUSTYUKI_RPM="$(realpath out/strata-rustyuki/rustyuki-0.2.0-2.gofr1*.x86_64.rpm)"
export RUSTYUKI_SHA256="$(sha256sum < "$RUSTYUKI_RPM" | cut -d' ' -f1)"
```

That last digest ties the compose to the locally reviewed build, not an
independent signature. Keep the source RPM, release logs and checksums together.
The image builder verifies the package capability and checks the actual EFI
files; giving a different RPM a matching filename is insufficient.

Then **inside that same disposable builder**:

```sh
sudo --preserve-env=STRATA_RPM,RUSTYUKI_RPM,RUSTYUKI_SHA256 make strata-root
sudo make iso
(cd out && sha256sum -c gofr-45-strata-live-x86_64.iso.sha256)
```

The default baseline is the distribution Fedora kernel, not Fedora Cloud Base
and not a fallback selected after a failed CachyOS install. To test the original
kernel preference, configure a trusted, signed CachyOS repository in the
**builder** first, then use `sudo --preserve-env=STRATA_RPM,RUSTYUKI_RPM,RUSTYUKI_SHA256 make strata-root STRATA_KERNEL=cachyos`
in a fresh build. There must be exactly one kernel tree with its vmlinuz.
RPM repo files installed by the release package cannot supply the first
transaction by themselves. Record `out/strata-packages.txt` and
`out/strata-inputs.txt`. Rerun in a clean checkout or VM snapshot, not by
merging over an old staged root. The restored legacy `make rpms` is not part
of this path and may fetch different, unverified sibling packages.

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
4. greetd starts the **same** session wrapper for both profiles. Weston
   runs with DRM, libseat/logind, no user config, a private host socket and
   kiosk-shell only. Strata runs fullscreen on top. Its own `--command`
   callback verifies an inner display distinct from the host with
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
./scripts/test/strata-vm.sh --plan     # no VM, no file creation
make test-iso                           # new VM, never reuse another qcow2
# After installation and guest shutdown:
make test-installed                     # same private VARS + disk, no ISO
```

Each `make test-installed` invocation starts that same guest. A reboot exits
QEMU intentionally; run it again to retain the exact firmware state. Keep
`out/strata-vm/serial.log` from each run before the next start. Use a new
directory for a clean test; do not substitute an existing disk or backing file.

- **Live:** verify a working pointer and keyboard, installer already open,
  Welcome opens from its link, Try Strata closes only the installer, Activities
  reopens it, and Files + Terminal work. Open a terminal and run
  `gofr-check-session`. It checks actual processes, display, readiness receipt,
  active root type and SELinux, not just a boot banner. A positive spawn
  receipt is not proof of a painted or interactive window. Confirm that
  dismissing setup leaves the test disk unchanged and temporary files vanish
  after a fresh live boot.
- **Install:** a single 48 GiB blank virtio disk, serial `GOFR-TEST-01`, is
  created by the launcher. Review and type that exact serial before installing.
  Choose a disposable test password. A complete read of the drive checks for
  nonzero data; this may take time. The VM must stay powered throughout.
  A failed write can leave partial partitions. Use a fresh disposable VM.
- **Installed:** use the text login prompt, not a GNOME greeter. Confirm
  `gofr-check-session`, `findmnt /`, `findmnt /home`, `findmnt /efi`,
  `rpm -q nautilus` and `dnf5 --version`. Confirm a file persists after
  reboot. Welcome should launch until Finish, then remain manually accessible.
  An unresolved trial takes precedence over the completion marker.
- **Future starts:** use `gofr-welcome --boot`. Choose **Direct UKI**,
  review the one-time trial and authorize it. Restart the guest and inspect
  `bootctl status`, `sudo efibootmgr -v` and `systemctl is-system-running`.
  Keep the route only after verifying the actual desktop. Repeat back to
  **systemd-boot**. Repeat with Discard, a failed trial, a changed image and
  an unrelated firmware entry. Keep the previous entry available.
- **Updates:** test a signed newer kernel from trusted VM media, both routes,
  old-kernel fallback and ESP space. For a new version the GOFR hook requests
  a trial, not an immediate permanent selection. Same-version rebuilds and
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
`/var/lib/gofr-boot-choice/pending.json`, `/etc/rustyuki/config.toml`,
`/var/lib/uki-build/pending-failures/`, `bootctl status` and
`sudo efibootmgr -v` before intervening. A preparing record is not proof of
a successful trial. Discard clears only an identified one-shot. If promotion
was interrupted, the order is unexpected or the helper refuses to proceed,
do not blindly remove the journal, edit BootOrder, or force confirmation.
Recover the known-good guest disk and VARS together. A dry-run cannot prove
firmware behavior, a valid SHA-256 is not a Secure Boot signature, and the
VM profile is not evidence of hardware compatibility.
