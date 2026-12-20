#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Use an unprivileged, disposable Fedora builder. No system installation.
set -euo pipefail
cd "$(dirname "$0")/../.."
: "${RUSTYUKI_SRC:?Set RUSTYUKI_SRC to a local RustyUKI Git checkout}"
pin="$(python3 -IB scripts/build/contract.py rustyuki)"
[[ $EUID != 0 && ! -L out ]] || { echo 'Use an unprivileged build account' >&2; exit 2; }
[[ $RUSTYUKI_SRC == /* && -d $RUSTYUKI_SRC && ! -L $RUSTYUKI_SRC ]] || exit 2
unset GIT_DIR GIT_WORK_TREE GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES
export GIT_NO_REPLACE_OBJECTS=1 GIT_NO_LAZY_FETCH=1
[[ $(git -C "$RUSTYUKI_SRC" rev-parse "$pin^{commit}") == "$pin" ]] || exit 2
mkdir -p out
work="$(mktemp -d "$PWD/out/.rustyuki-XXXXXXXX")"
trap 'rm -rf -- "$work"' EXIT
src="$work/rustyuki-0.2.0"
mkdir -p "$src" "$work"/{BUILD,RPMS,SOURCES,SPECS,SRPMS}
git -C "$RUSTYUKI_SRC" archive "$pin" | tar x -C "$src"
(
    cd "$src"
    mkdir -p .cargo
    cargo vendor --locked vendor > .cargo/config.toml
)
tar -C "$work" -czf "$work/SOURCES/rustyuki-0.2.0.tar.gz" rustyuki-0.2.0
cp packaging/strata-rustyuki/verify-rustyuki.sh src/strata-setup/config.toml "$work/SOURCES/"
rpmbuild --define "_topdir $work" -ba packaging/strata-rustyuki/rustyuki.spec
[[ ! -e out/strata-rustyuki && ! -L out/strata-rustyuki ]] || exit 2
mkdir out/strata-rustyuki
cp "$work"/RPMS/x86_64/rustyuki-0.2.0-3.gofr1*.x86_64.rpm "$work"/SRPMS/*.src.rpm out/strata-rustyuki/
(cd out/strata-rustyuki && sha256sum -- *.rpm > SHA256SUMS)
echo 'Built local RustyUKI binaries and corresponding SRPM under out/strata-rustyuki.'
