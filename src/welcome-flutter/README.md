# Welcome to GOFR

An independent fork of [Canonical’s Flutter first-run Welcome](UPSTREAM.md)
for **Strata Shell on Wayland**. This is a desktop tour, not an installer.
It runs as the signed-in user. Startup is optional; the tour does not
write firmware or configuration itself. The installed system uses a separate
PolicyKit helper for an explicitly reviewed, one-boot RustyUKI trial and a
second explicit confirmation after reboot. Use `gofr-welcome --boot` to
reopen it. A pending trial opens before the normal completion-marker check.
On the temporary live image the installer opens first; Welcome can be opened
from that window or from Activities. Its live tour replaces the boot picker
with a link back to the installer. See
[Strata setup](../../docs/STRATA-SETUP.md) for prerequisites and recovery.

- Press **Super** to find apps in Activities. The tour also covers shortcuts,
  startup, backups and where to find Welcome again.
- Startup reports the configured and observed route separately. The helper
  rejects stale dialogs; neither a reboot nor a click on a route is enough
  to keep it. Use **Refresh startup status** after services settle.
- **Check this session** runs read-only local probes on request. Nothing is
  sent off the device.
- **Open Strata Settings** is optional. It starts only the installed
  `/usr/bin/strata-settings` on request. If unavailable, continue without it.
- Welcome supports keyboard traversal, reduced motion, high contrast, scaled
  text, and narrow windows. The initial copy is in English.

## Build and check on Linux x86-64

Use Flutter **3.50.3** (Dart 3.14.3), Clang, CMake, Ninja, pkg-config, GTK 3
development files and desktop-file-utils. From this directory:

```sh
flutter pub get --enforce-lockfile
dart format --output=none --set-exit-if-changed lib test
flutter analyze --no-pub
flutter test --no-pub
desktop-file-validate *.desktop
flutter build linux --release --no-pub
build/linux/x64/release/bundle/gofr-welcome
```

The default mode replays the tour. Pass `--whats-new` to see the returning
user view. To capture the real Flutter widgets, use a fresh output directory:

```sh
captures=$(mktemp -d)
GOFR_CAPTURE_DIR="$captures" flutter test --no-pub test/preview_test.dart
printf 'Widget renders: %s\n' "$captures"
```

## First login and packaging

`python3 tool/stage.py build/linux/x64/release/bundle build/staged-welcome`
copies the bundle, desktop files, icon and license material into a **new**
directory. Nothing is installed. The staged first-login entry targets
`XDG_CURRENT_DESKTOP=X-Strata` and runs `gofr-welcome --once`. In this GOFR build, the session
stager removes that XDG entry and calls the same command explicitly from
Strata's ready callback. The alpha reads only user-managed autostart files.
The supplied compositor needs an input host: GOFR uses Weston DRM kiosk
under fullscreen Strata, not GNOME Shell or an X server.

**Finish** in first-login mode creates an empty marker under
`$XDG_STATE_HOME/gofr/welcome-45.complete` (default
`~/.local/state/gofr/welcome-45.complete`). Closing early leaves it unset.
A failed write offers a retry. Manual launches never write this marker.

The GOFR installed-layer package owns this app. The old selector is retired.
Test login and Settings in a real Strata session and provide matching GPL
source and notices before distributing binaries.
A passing widget test does not validate native display, input or boot support.

See [UPSTREAM.md](UPSTREAM.md), the [file-level import manifest](upstream.json)
and [GPLv3](LICENSE) for origin and redistribution terms.
