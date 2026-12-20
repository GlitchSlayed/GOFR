#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Run against the archived vendored source in rpmbuild, or after cargo fetch in CI.
# No host config, EFI access or activation: only library tests and CLI help.
set -euo pipefail
export CARGO_NET_OFFLINE=true
bin=target/release/rustyuki
[[ -x $bin ]]
tests=(
  build::inspect::tests::standard_known_answers_and_read_errors
  build::inspect::tests::artifact_digest_covers_the_header_and_entire_large_payload
  kernel_update::tests::direct_rejects_pending_trials_wrong_defaults_and_duplicate_targets
  kernel_update::tests::sd_boot_requires_the_selected_pinned_known_good_image
)
listed="$(cargo test --frozen --release --lib -- --list)"
for test in "${tests[@]}"; do
    grep -Fx "$test: test" <<<"$listed" >/dev/null || {
        echo "Missing RustyUKI test: $test" >&2; exit 1;
    }
done
cargo test --frozen --release --lib -- --exact "${tests[@]}"
"$bin" activate --help | grep -F -- '--trial' >/dev/null
"$bin" --backend direct kernel-update --help | grep -F -- '--kernel-version' >/dev/null
"$bin" --backend systemd-boot install --help | grep -F -- '--kernel-version' >/dev/null
"$bin" --help | grep -F -- '--sysroot' >/dev/null
grep -F 'kernel-update --kernel-version' packaging/90-rustyuki.install >/dev/null
