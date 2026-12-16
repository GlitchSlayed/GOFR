# GOFR Welcome: independent GPLv3 fork

On 2026-12-16 GOFR imported the Welcome subtree, Linux GTK runner and SDK pin from
[Canonical ubuntu-desktop-provision, apps/ubuntu_init at face961](https://github.com/canonical/ubuntu-desktop-provision/tree/face961357db6e3c778158703b8004b2e46d2c52/apps/ubuntu_init).
Each original file and Git blob ID is listed in upstream.json. The first import
commit contains the byte-for-byte originals, including the [GPLv3 license](LICENSE).
The parent project's MIT license does **not** relicense this directory. Credit:
Canonical Ltd. and Ubuntu Desktop Provision contributors; GOFR-specific edits:
GOFR contributors, 2026-12-16. GOFR is independent of Ubuntu and Canonical.

The WelcomePage, focus handling, animated panes, reveal, high-contrast behavior,
home, returning-user path, highlights and Linux host are derived directly from
that import. GOFR changes remove Ubuntu branding and placeholder benchmarks,
replace mascot art with an original mark, and decouple the screen from provd,
Snap, account creation, telemetry, and automated settings changes. Desktop actions, guides,
colors and English copy are kept in lib/gofr. The GTK host
uses native resizable decorations. The Flutter embedding uses GTK 3, without a web view.

The original SDK pin was 3.47.6. GOFR targets Flutter 3.50.3 and uses the
official separate material_ui package. Build from this directory with:
`flutter pub get`, `flutter test`, `flutter build linux --release`.
The gallery is available with `--whats-new`. Autostart uses `--once` and only
records a per-user version marker after Finish. A manual replay never changes
this marker. This is an English-only first cut, not a replacement for account
creation. Never use it as a privileged initial-setup user.

For a rebase, review the first import against the pinned upstream paths, import
the next version as a clean delta, update blob IDs, then reapply GOFR changes.
Do not redistribute an executable alone. Supply the matching GPL-covered
source, notices, license and build scripts with the bundle; audit Flutter engine,
fonts, package licenses and any future artwork before a public release.
