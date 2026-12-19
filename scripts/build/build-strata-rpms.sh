#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
set -euo pipefail
cd "$(dirname "$0")/../.."
[[ $EUID != 0 && ! -L out && ! -L out/rpms ]] || { echo 'Use an unprivileged build account' >&2; exit 2; }
mkdir -p out/rpms
work="$(mktemp -d "$PWD/out/.rpms-XXXXXXXX")"
trap 'rm -rf -- "$work"' EXIT
mkdir -p "$work"/{BUILD,RPMS,SOURCES,SPECS,SRPMS}
for pkg in gofr-release gofr-defaults gofr-boot gofr-rustyuki-integration; do
    rpmbuild -ba --define "_topdir $work" "packaging/$pkg/$pkg.spec"
done
cp "$work"/RPMS/noarch/*.noarch.rpm "$work"/SRPMS/*.src.rpm out/rpms/
