# Native Strata desktop and Weston-free greeter

**The checked-in profile is native without Weston.** A pinned source build
replaces the old alpha. This is a development default, not a released or
boot-verified image. Build **in a disposable Fedora 45 x86-64 guest**.

| Profile | Live desktop | Installed login | Installed desktop |
| --- | --- | --- | --- |
| Stock alpha | Strata in Weston | ReGreet in Weston | Strata in Weston |
| Native | Strata DRM + libinput | ReGreet in Weston | Strata DRM + libinput |
| **Native without Weston (default)** | Strata DRM + libinput | ReGreet in private Cage | Strata DRM + libinput |

There is no runtime fallback or foreign desktop selector. The pre-login kiosk
is separate from the user compositor. It must relinquish the display before
the user session starts. The same login manager, PAM stack, ReGreet and
swaylock remain in use. This is **not** the future persistent StrataAuth
session and does not establish a secure lock/suspend boundary.

## Build the default

1. In a fresh local Git checkout of Strata Shell at
   `2b311d15bbae9de58eb15511b74b21f9de694c9a`, apply **one**
   matching r3 Shell patch. The cumulative main patch includes the handoff's
   13 edits. Do not apply those edits twice. A source ZIP alone is not a Git
   checkout. Keep the original dirty checkout intact.

```sh
git apply --check --index /path/to/Strata-main-2b311d1-cursor-r3.patch
git apply --index /path/to/Strata-main-2b311d1-cursor-r3.patch
git write-tree  # must print 9447cd8b9a9d920b053c338a50c5b9ecdecba4ef
```

2. From GOFR follow [the setup guide](STRATA-SETUP.md#build). Set
   `STRATA_SRC` to that local checkout. No session selector, old RPM or
   digest environment variable is needed. `make prepare` materializes the
   pinned Git tree with a private index. It builds the locked Shell and
   Settings, checks the managed-seat ABI, packages without installing and
   seals the RPM with the other outputs. Root consumes only that prepared
   copy. An arbitrary newer HEAD cannot silently change the image.
3. Supply the local [Cage 0.3.1 source](https://github.com/cage-kiosk/cage/releases/tag/v0.3.1)
   at `b7b774ac957b6d8c7b39f0dcb9ebe19de3e8a45d` via `CAGE_SRC`.
   The private kiosk forces Xwayland off at the pinned upstream Meson
   detection site, checks the generated configuration and imported symbols,
   and excludes Weston, stock Cage and X servers. A missing wlroots-0.20
   development package is a build failure, not a fallback.

## Explicit recovery builds

Use a fresh output tree, before preparation. `python3 -IB scripts/build/contract.py
select-alpha --write` selects the old stock alpha under Weston for both
desktop and greeter. For this recovery build alone set `STRATA_RPM` to the
original reviewed x86-64 alpha RPM. Use `select-native --with-weston-greeter
--write` for a native desktop with Weston only at login. To supply an external
managed-seat RPM explicitly, use `select-native --rpm /absolute/path/to/file.rpm
--sha256 REVIEWED_DIGEST --write` and set `STRATA_RPM` to that file.
The **default** is restored by `select-native --write` with no other options
and an unset `STRATA_RPM`. Omit `--write` to preview any selection.
These commands do not modify an installed machine.

## Runtime contract and acceptance

The session is a non-root greetd/logind user, with no parent display. The
wrapper verifies `--native-seat-info`, uses `LIBSEAT_BACKEND=logind` and
starts Strata with `--managed-seat --shared-session-bus`. The guest allows
software rendering; that does not emulate DRM, input or VT ownership.
Strata requires an assigned, active atomic CRTC, a keyboard and a pointer.
It waits for all initial scanouts from one seat generation before calling
the startup helper. The wrapper gives it 60 seconds to produce a matching
receipt; absent readiness it stops the session and returns to greetd.
The receipt binds the startup client, display and shell PID to this launch.
It is a liveness diagnostic, not authentication or proof of visible pixels.

Record the exact RPM and image hashes, kernel, driver, output layout,
SELinux state, `gofr-check-session`, process tree and journal for each test:

* Boot live without login. Interact with the installer using both mouse and
  keyboard, close it, launch Nautilus, then reopen the installer. Verify no
  desktop parent compositor exists and Strata owns the card and input fds.
* Install only to the explicitly disposable target in the setup guide.
  Reboot through ReGreet. Test wrong credentials, successful login, first
  Welcome, logout and a second login. No installer, live user or greeter
  process may survive into the authenticated desktop. With the Weston-free
  profile also check absence of Weston and its library packages.
* In the guest only: switch VTs with held keys/buttons. No input, frames,
  recording or stale readiness while inactive. Reenter, verify a fresh
  repaint on every output, test keyboard and pointer, and repeat. Exercise
  a failed startup, absent input, lost seat and changed topology. Require
  finite failure and recovery without stale privileges or old output.
* Verify lock, suspend/resume and locker failure separately before release.
  A VKMS result is not physical GPU or power-management proof. No automated
  contract test substitutes for a running guest or a hardware gate.

The test suite supplies synthetic RPM metadata and process fixtures for
policy checks. It cannot confirm Fedora dependency resolution, prepare an
actual RPM, verify PAM/SELinux login or demonstrate DRM scanout.
