#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Prepare the exact local live/system split, never package the live layer."""
from pathlib import Path
import argparse
import gzip
import io
import re
import stat
import tarfile

NAME = "gofr-strata-system-45.2.0"
LINK = "usr/bin/gofr-welcome"
REQUIRED = {"usr/libexec/gofr-boot-choice", "usr/libexec/gofr-strata-session",
            "usr/libexec/gofr-welcome/gofr-welcome", LINK,
            "usr/lib/systemd/system/gofr-boot-observe.service", "usr/lib/gofr/strata.json",
            "etc/greetd/gofr.toml", "usr/lib/systemd/system/greetd.service.d/50-gofr.conf",
            "usr/lib/kernel/install.conf.d/90-gofr.conf",
            "etc/os-release.gofr", "etc/kernel/install.d/90-rustyuki.install"}
CONFIG = {"etc/greetd/gofr.toml", "etc/xdg/strata-mimeapps.list", "etc/profile.d/60-gofr-shell.sh"}


def build(layer, destination):
    if not layer.is_dir() or layer.is_symlink() or destination.resolve().is_relative_to(layer.resolve()):
        raise ValueError("Expected an independent, prepared target layer")
    entries = []
    for p in sorted(layer.rglob("*")):
        rel = p.relative_to(layer).as_posix()
        mode = p.lstat().st_mode
        if stat.S_ISDIR(mode):
            continue
        if not re.fullmatch(r"(?:etc|usr)/[A-Za-z0-9._+/@~:-]+", rel):
            raise ValueError("Unsafe package path: " + rel)
        if rel == "etc/greetd/config.toml":
            raise ValueError("This path belongs to Fedora greetd")
        if any(s in rel for s in ("gofr-installer", "GofrInstaller", "gofr-deploy", "/live-system",
                                   "gofr.deploy.", "test-install.rules", "/repart.d/", "/autostart/")):
            raise ValueError("Live-only or duplicate artifact in system layer: " + rel)
        if rel == LINK:
            if not p.is_symlink() or str(p.readlink()) != "../libexec/gofr-welcome/gofr-welcome":
                raise ValueError("Launcher link drift")
        elif not stat.S_ISREG(mode) or mode & 0o7022:
            raise ValueError("Unexpected or writable artifact: " + rel)
        entries.append((p, rel))
    if not REQUIRED <= {name for _, name in entries}:
        raise ValueError("Incomplete installed layer")

    def put(tar, relative, raw, mode, link=None):
        t = tarfile.TarInfo(f"{NAME}/{relative}")
        t.mode, t.mtime, t.uid, t.gid = mode, 0, 0, 0
        if link is not None:
            t.type, t.linkname = tarfile.SYMTYPE, link
            tar.addfile(t)
        else:
            t.size = len(raw)
            tar.addfile(t, io.BytesIO(raw))

    filelist = ""
    with destination.open("xb") as raw, gzip.GzipFile(fileobj=raw, filename="", mode="wb", mtime=0) as gz, \
            tarfile.open(fileobj=gz, mode="w|", format=tarfile.PAX_FORMAT) as tar:
        for p, name in entries:
            filelist += ("%config(noreplace) " if name in CONFIG else "") + "/" + name + "\n"
            if name == LINK:
                put(tar, "layer/" + name, b"", 0o777, str(p.readlink()))
            else:
                put(tar, "layer/" + name, p.read_bytes(), 0o755 if p.stat().st_mode & 0o111 else 0o644)
        put(tar, "files.list", filelist.encode(), 0o644)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("layer", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    build(args.layer, args.destination)
