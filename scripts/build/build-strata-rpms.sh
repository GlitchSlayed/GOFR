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
rpmbuild -bb --define "_topdir $work" packaging/gofr-strata-system/gofr-strata-system.spec
cp "$work"/RPMS/x86_64/gofr-strata-system-45.2.0-*.x86_64.rpm "$work/artifacts/"
(cd "$work/artifacts" && sha256sum -- *.rpm > SHA256SUMS)
mv -T "$work/artifacts" out/strata-system
