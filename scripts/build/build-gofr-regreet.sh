#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Build only in the disposable Fedora builder. Never install on the host.
set -euo pipefail
cd "$(dirname "$0")/../.."
: "${REGREET_SRC:?Set REGREET_SRC to a local upstream ReGreet Git checkout}"
[[ $EUID != 0 && ! -L out && $REGREET_SRC == /* && -d $REGREET_SRC && ! -L $REGREET_SRC ]] ||
    { echo 'Use an unprivileged build user and an absolute local ReGreet checkout.' >&2; exit 2; }
pin="$(python3 -IB scripts/build/contract.py regreet)"
unset GIT_DIR GIT_WORK_TREE GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES
export GIT_NO_REPLACE_OBJECTS=1 GIT_NO_LAZY_FETCH=1
[[ $(git -C "$REGREET_SRC" rev-parse --verify "$pin^{commit}") == "$pin" ]] ||
    { echo 'Local ReGreet source lacks the pinned commit.' >&2; exit 2; }
mkdir -p out
[[ ! -e out/gofr-regreet && ! -L out/gofr-regreet ]] || exit 2
work="$(mktemp -d "$PWD/out/.regreet-XXXXXXXX")"
trap 'rm -rf -- "$work"' EXIT
src="$work/ReGreet-0.5.0"
mkdir -p "$src" "$work"/{BUILD,RPMS,SOURCES,SPECS,SRPMS,artifacts}
git -C "$REGREET_SRC" archive "$pin" | tar x -C "$src"
(
    cd "$src"
    mkdir -p .cargo
    cargo vendor --locked vendor > .cargo/config.toml
)
tar -C "$work" -czf "$work/SOURCES/ReGreet-0.5.0.tar.gz" ReGreet-0.5.0
cp packaging/gofr-regreet/gofr-regreet.tmpfiles "$work/SOURCES/"
greeter="$(python3 -IB scripts/build/contract.py greeter)"
spec_args=()
if [[ $greeter == cage-wayland-only ]]; then
    : "${CAGE_SRC:?Supply the pinned local Cage Git source checkout}"
    [[ $CAGE_SRC == /* && -d $CAGE_SRC && ! -L $CAGE_SRC ]] || exit 2
    cage_pin="$(python3 -IB scripts/build/contract.py cage)"
    [[ $(git -C "$CAGE_SRC" rev-parse --verify "$cage_pin^{commit}") == "$cage_pin" ]] ||
        { echo 'Local Cage checkout lacks the pinned commit.' >&2; exit 2; }
    git -C "$CAGE_SRC" archive --format=tar.gz --prefix=cage-0.3.1/ \
        --output="$work/SOURCES/cage-0.3.1.tar.gz" "$cage_pin"
    spec_args+=(--define '_gofr_native_greeter 1')
fi
rpmbuild --define "_topdir $work" "${spec_args[@]}" -ba packaging/gofr-regreet/gofr-regreet.spec
cp "$work"/RPMS/x86_64/gofr-regreet-0.5.0-*.x86_64.rpm "$work"/SRPMS/gofr-regreet-0.5.0-*.src.rpm "$work/artifacts/"
(cd "$work/artifacts" && sha256sum -- *.rpm > SHA256SUMS)
mv -T "$work/artifacts" out/gofr-regreet
