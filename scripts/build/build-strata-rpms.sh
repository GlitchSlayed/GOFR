#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Only the installed profile is a DNF-managed payload. Never ship the live authorization.
set -euo pipefail
cd "$(dirname "$0")/../.."
[[ $EUID != 0 && ! -L out && ! -e out/strata-system && ! -L out/strata-system ]] ||
    { echo 'Use a clean build directory as an unprivileged user' >&2; exit 2; }
python3 -IB scripts/build/contract.py check
test -x out/strata-layers/target/usr/libexec/gofr-welcome/gofr-welcome
work="$(mktemp -d "$PWD/out/.strata-system-XXXXXXXX")"
trap 'rm -rf -- "$work"' EXIT
mkdir -p "$work"/{BUILD,RPMS,SOURCES,SPECS,SRPMS,artifacts}
python3 -IB scripts/build/package-strata.py out/strata-layers/target \
    "$work/SOURCES/gofr-strata-system-45.2.0.tar.gz"
cmp profiles/strata.json out/strata-layers/target/usr/lib/gofr/strata.json
backend="$(python3 -IB scripts/build/contract.py backend)"
spec_args=()
if [[ $backend == strata-managed-kms ]]; then
    spec_args+=(--define '_gofr_managed_seat 1')
fi
greeter="$(python3 -IB scripts/build/contract.py greeter)"
if [[ $greeter == cage-wayland-only ]]; then
    spec_args+=(--define '_gofr_native_greeter 1')
fi
rpmbuild -bb --define "_topdir $work" "${spec_args[@]}" packaging/gofr-strata-system/gofr-strata-system.spec
cp "$work"/RPMS/x86_64/gofr-strata-system-45.2.0-*.x86_64.rpm "$work/artifacts/"
(cd "$work/artifacts" && sha256sum -- *.rpm > SHA256SUMS)
mv -T "$work/artifacts" out/strata-system
