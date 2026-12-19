#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Apply inside a temporary export of the pinned RustyUKI commit, never its checkout."""
from pathlib import Path
import sys


def apply(destination, replacement):
    original = destination.read_text()
    start = original.index("/// Computes SHA-256 checksum of a file.")
    prefix, old = original[:start], original[start:]
    if (old.count("pub fn ") != 1 or "pub fn compute_file_sha256(" not in old or
            "DefaultHasher" not in old or "hasher.finish() ^ total_read" not in old or
            old.count("\n}") != 1):
        raise ValueError("Unknown upstream hash function; re-audit before building")
    destination.write_text(prefix + replacement.read_text())


if __name__ == "__main__":
    apply(Path(sys.argv[1]), Path(sys.argv[2]))
