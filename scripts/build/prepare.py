#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Seal a successfully checked dev build. Detect stale outputs between user and VM root steps.

This is provenance against accidental mixing, not a signature or a hostile-user boundary.
Run both stages in the same single-purpose, disposable Fedora builder.
"""
from pathlib import Path
import hashlib
import json
import os
import stat
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "out"
RECEIPT = OUT / "strata-prepared.json"
INPUTS = ("profiles", "scripts/build", "src/installer", "src/strata-setup", "src/welcome-flutter",
          "packaging", "scripts/test", "LICENSE", "Makefile", "tests/strata")
OUTPUTS = ("out/strata-shell", "out/strata-layers", "out/strata-rustyuki", "out/strata-system", "out/gofr-regreet")


def fingerprint(path):
    mode = path.lstat().st_mode
    if stat.S_ISLNK(mode):
        if path.relative_to(ROOT).as_posix() != "out/strata-layers/target/usr/bin/gofr-welcome" or \
                str(path.readlink()) != "../libexec/gofr-welcome/gofr-welcome":
            raise ValueError("Unexpected link: " + str(path))
        return "link:" + str(path.readlink())
    if not stat.S_ISREG(mode) or mode & 0o7022:
        raise ValueError("Non-regular or writable build input: " + str(path))
    with path.open("rb") as f:
        return f"{stat.S_IMODE(mode):04o}:" + hashlib.file_digest(f, "sha256").hexdigest()


def inventory(base):
    prefix = ROOT / base
    if prefix.is_symlink() or not prefix.exists():
        raise ValueError("Missing or linked path: " + base)
    entries = {}
    if prefix.is_file():
        return {base: fingerprint(prefix)}
    for here, dirs, files in os.walk(prefix):
        here = Path(here)
        if base.startswith("src/"):
            dirs[:] = [n for n in dirs if n not in ("build", "target", ".dart_tool", "ephemeral", "__pycache__")]
        for name in dirs:
            if (here / name).is_symlink():
                raise ValueError("Linked build directory")
        for name in sorted(files):
            p = here / name
            if "__pycache__" in p.parts or p.suffix == ".pyc":
                continue
            entries[p.relative_to(ROOT).as_posix()] = fingerprint(p)
    if not entries:
        raise ValueError("Empty path: " + base)
    return entries


def state():
    if OUT.is_symlink():
        raise ValueError("Output cannot be a link")
    return {file: digest for base in (*INPUTS, *OUTPUTS)
            for file, digest in inventory(base).items()}


def verify(record, actual):
    if record != actual:
        mismatch = sorted(name for name in set(record) | set(actual) if record.get(name) != actual.get(name))
        raise ValueError("Rebuild in a clean VM, stale inputs: " + ", ".join(mismatch[:4]))


def main(args):
    if args == ["seal"] and os.geteuid() != 0:
        data = state()
        with RECEIPT.open("x") as f:
            json.dump(data, f, sort_keys=True, indent=2)
            f.write("\n")
        print(f"Recorded {len(data)} source and output identities in {RECEIPT.name}")
    elif args == ["verify"]:
        fingerprint(RECEIPT)
        verify(json.loads(RECEIPT.read_text()), state())
        print("Prepared source and binary artifacts agree.")
    else:
        raise ValueError("Use seal as the build user or verify.")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, ValueError, TypeError, KeyError) as error:
        sys.exit("GOFR build refused: " + str(error))
