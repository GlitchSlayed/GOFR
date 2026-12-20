# GOFR 45 architecture

## The build is a directed graph

```text
profiles/strata.json ── contract.py ── reviewed Fedora package arguments
           │                 └──────── storage, region, desktop and boot contracts
           ├── Rust installer build.rs ──────────────┐
           ├── Flutter SDK pin ───── Welcome ────────┤ stage-strata.py
           │                                        ├─ installed layer → GOFR RPM
           │                                        └─ live-only layer
           ├── RustyUKI commit → vendor + upstream contract tests → local RPM + SRPM
           ├── ReGreet commit → vendored, frozen build → local RPM + SRPM
           └── supplied Strata Shell RPM digest
                              │
                 verified preparation receipt
                              │
              Fedora installroot, no boot activation
                              │
              checked installed root → GOFR/target.sqfs
                              │  then add live-only files, user, policy and receipt
              checked live root → LiveOS/squashfs.img
                              │  then make the separate media UKI
              offline RustyUKI → verified FAT/UEFI El Torito ISO
```

[The profile](../profiles/strata.json) is data, never a shell script.
[contract.py](../scripts/build/contract.py) rejects unknown profiles, package
arguments, unsafe storage changes, conflicting sessions and extra partitions.
It compares independent producer inputs (RustyUKI, repart and the Flutter pin)
before the first package transaction. The Rust app compiles region choices from
the same file the installed live backend reads.

**Prepare, as the build user.** Compile and test the two apps, stage disjoint
layers and package the installed layer. Build the upstream RustyUKI package
from the exact commit, not the caller's current branch or a remote nightly.
[prepare.py](../scripts/build/prepare.py) records source, package and layer
hashes and modes. It detects stale outputs; the record is neither a signature
nor an authorization boundary against a hostile builder. Use one dedicated
build VM with no shared workspace or concurrent writers.

**Compose, as root only inside that disposable Fedora VM.** Check the preparation
record and the supplied RPM digest. Resolve stock Fedora packages and the two
boot, Strata Shell and ReGreet local RPMs first. The staged GOFR package is installed in a second
local-only DNF transaction after the kernel scripts finish. This avoids running
the installed kernel update policy in a half-built root. A separate greetd
drop-in selects `/etc/greetd/gofr.toml`, leaving Fedora's `config.toml` and PAM
stack alone. The GOFR kernel-install layout selects RustyUKI for both stages;
RustyUKI still invokes dracut and ukify. The new layer is a development binary
package, not a complete source distribution.

**Audit twice.** The installed payload is captured before adding live-only state.
Its contents, not the running overlay, are deployed. [audit-strata.py](../scripts/build/audit-strata.py)
checks package names, the single session entry, the required executables,
the profile and critical policies, and excludes login/host state. The second
audit requires the live installer, active-local-user authorization and initial
login. Both roots must contain Welcome.

## Login and lock are separate

On installed boots, greetd executes `gofr-graphical-greeter` as Fedora's
unprivileged `greetd` account in its own PAM session. A dedicated Wayland-only Cage (Weston only in recovery builds)
DRM kiosk has a private socket in that account's login runtime; it watches
its only client and exits when ReGreet exits. ReGreet communicates with
greetd's existing IPC; it cannot provide authorization to the installer or
start Strata before login. The greeter's state directory is private. There
are no GOFR PAM rules and no X11 login sessions.

greetd starts the existing Strata session as the authenticated user. Its
runtime dir, DRM host and Wayland socket are not reused from the greeter.
The wrapper removes greeter IPC/display environment before starting any
desktop client. On live media the existing initial session still starts
Strata and the installer without any greeter.

ReGreet never runs inside an authenticated session. Strata's existing lock
action runs swaylock using a private ext-session-lock connection and Fedora
PAM. GOFR merely installs that client and does not add automatic locking.
If a live guest cannot prove exact input, scene masking and correct unlock
across locker failure, treat lock as unverified and log out. Strata Auth can
replace the login adapter and the native lock integration independently.

## Desktop session

The greetd command and Wayland desktop file both point at
`gofr-strata-session`. The default [managed-seat profile](NATIVE-SESSION.md)
starts Strata directly. It rejects desktop parents, requests logind ownership,
and withholds launch until every active output has presented. On the supplied
stock alpha only, the wrapper starts Weston with DRM and kiosk-shell, then a
fullscreen Strata child on that private host socket. The Strata
`--command` callback must establish a user-owned Wayland display (distinct from the host when nested).
Only the callback imports that display into the user bus and launches a
PolicyKit agent and the appropriate startup client. No polling daemon relaunches
a closed window. On compositor exit, the wrapper closes the hosted session.
There is no alternate GNOME/X desktop.

`gofr-check-session` returns local JSON booleans. A spawn receipt records that
a child started, not that it painted or accepted input. Welcome's recovery
step calls this check only when selected, without elevation. GUI, portal and
input behavior still require an actual guest.

## Deployment

The UI never runs as root. Its fixed pkexec target takes one verb and bounded
JSON on stdin. It cannot accept a disk path, command, custom partition plan
or filesystem from a client.

1. `probe` identifies one blank-looking tagged virtio disk. Its token binds
   device metadata and sequence, the current boot, the media and initial
   firmware order. It is not authorization to install.
2. `review` receives six public choices only. It validates the image, checks
   for account and group collisions, dry-runs repart and rechecks identity.
   The last review is a root-only, 20-minute, single-use ticket in `/run`.
3. `install` binds typed serial, choices, ticket and affirmative consent.
   The secret is sent on stdin only. In a private mount namespace, the helper
   rechecks the image, reads every byte of the disk, dry-runs again and
   revalidates the target and firmware before writing.
4. Verify GPT partition types, labels, sizes and filesystems. Create writable
   Btrfs subvolumes, extract the clean target, provision the user, build an
   offline UKI, inspect its digest and root command line, label and sync,
   then register and read back the manager entry. Prior firmware order must
   remain as a suffix. There is no automatic reboot.
5. Only byte-counted checks show percentages. The client also requires ordered
   phases, a complete success event and a successful exit. A failed or lost
   protocol after possible writes never offers a blind retry. The volatile
   diagnostic is a small redacted record, not command output.

This is accidental-write protection for a single-purpose VM. It is not an
authorization model for hostile live users, a signed payload chain, a recovery
filesystem or a transactional disk rollback.

## Startup changes

`gofr-boot-observe.service` reads managed EFI evidence at boot. It does not
confirm a trial, edit firmware or gate the login service. The unprivileged
status command compares the boot ID, running kernel, observed route, pending
identity and service health. Missing evidence is shown as **unverified**, never
inferred from the configured backend.

There are three operations: offline `install` against a staging sysroot,
`activate --trial` for a different route to the running image, and one
`kernel-update` for a new kernel. The last operation builds and arms its
own trial. Do not stack a second activation or refresh the manager for it.
The GOFR hook adds serialization, trial state and explicit promotion in
Welcome. Kernel removal does not discard recovery images.

A privileged change requires a matching dialog revision, transaction lock,
configuration and live firmware validation. A one-time trial retains the old
order. Only a different, verified, healthy boot can be promoted. Cancel checks
ownership of both firmware and loader one-shots before touching either.
Power loss can split firmware, file and configuration writes; an interrupted
promotion needs human review. The [runbook](STRATA-SETUP.md) describes
recovery, kernel updates and known limits.
