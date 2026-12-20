#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Build the exact reviewed Shell tree or stage an explicitly pinned RPM."""
from pathlib import Path
import hashlib
import json
import os
import runpy
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
contract = runpy.run_path(str(HERE / "contract.py"))
require = contract["require"]
OUT = HERE.parents[1] / "out" / "strata-shell"
RPM = "strata-shell.rpm"


def digest(path):
    require(path.is_absolute() and path.is_file() and not path.is_symlink(), "Invalid RPM path")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def extract(repo, tree, work):
    """Materialize the Git index in a fresh directory; do not touch the user's checkout."""
    require(repo.is_absolute() and not repo.is_symlink() and repo.is_dir(), "Set STRATA_SRC to the patched local Git checkout")
    src = work / "source"
    src.mkdir()
    env = dict(PATH=os.environ.get("PATH", os.defpath), GIT_NO_REPLACE_OBJECTS="1",
               GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0",
               GIT_CEILING_DIRECTORIES=str(repo.parent), GIT_INDEX_FILE=str(work / "index"),
               GIT_WORK_TREE=str(src), GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null")
    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), "-c", "core.symlinks=true",
                                        "-c", "core.autocrlf=false", *args], env=env,
                                       text=True, timeout=90).strip()
    require(git("cat-file", "-t", tree) == "tree", "Missing pinned Strata tree. Stage the patch and run git write-tree.")
    git("read-tree", tree)
    git("checkout-index", "--all", "--prefix=" + str(src) + "/")
    for item in src.rglob("*"):
        if item.is_symlink():
            require(item.resolve().is_relative_to(src), "Strata link leaves the reviewed checkout")
    for file in ("Cargo.toml", "Cargo.lock", "packaging/build.sh", "src/native_session.rs"):
        require((src / file).is_file(), "Incomplete managed-seat checkout")
    return src


def pin(p):
    return {k: p["inputs"][k] for k in ("strata_tree", "strata_sha256") if k in p["inputs"]}


def verify(p, directory=OUT):
    require(not directory.is_symlink() and directory.is_dir(), "Missing prepared Shell")
    files = {item.name for item in directory.iterdir() if item.is_file() and not item.is_symlink()}
    require(files == {RPM, "input.json", "SHA256SUMS"} and len(list(directory.iterdir())) == 3,
            "Unexpected prepared Shell files")
    sha = digest(directory / RPM)
    require(json.loads((directory / "input.json").read_bytes()) == pin(p), "Different Strata build input")
    require((directory / "SHA256SUMS").read_text() == f"{sha}  {RPM}\n", "Changed Strata RPM")
    if "strata_sha256" in p["inputs"]:
        require(sha == p["inputs"]["strata_sha256"], "Wrong external Strata RPM")
    if p["desktop"]["backend"] == contract["NATIVE"]:
        contract["inspect_native"](directory / RPM, sha)
    return sha


def stage(p):
    require(os.geteuid() != 0 and not OUT.parent.is_symlink() and not os.path.lexists(OUT),
            "Prepare Shell once as a normal user in a fresh builder")
    OUT.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=OUT.parent) as tmp:
        work = Path(tmp)
        result = work / "publish"
        result.mkdir()
        if "strata_tree" in p["inputs"]:
            require(not os.environ.get("STRATA_RPM"), "Unset STRATA_RPM; the default uses STRATA_SRC")
            repo = Path(os.environ.get("STRATA_SRC", ""))
            src = extract(repo, p["inputs"]["strata_tree"], work)
            env = {k: v for k, v in os.environ.items() if not k.startswith(("GITHUB_", "GIT_"))}
            env["CARGO_TARGET_DIR"] = str(src / "target")
            subprocess.run(["cargo", "build", "--locked", "--release", "--features",
                            "settings-app", "--bins"], cwd=src, env=env, check=True)
            capability = subprocess.check_output([src / "target/release/strata-shell",
                                                  "--native-seat-info"], env=env, text=True, timeout=5)
            require(capability.strip() == "strata-managed-seat=1", "Missing native ABI")
            subprocess.run(["bash", "packaging/build.sh", "rpm-only"], cwd=src, env=env, check=True)
            rpms = list((src / "dist").glob("strata-shell-*.x86_64.rpm"))
            require(len(rpms) == 1, "Need exactly one rebuilt Strata Shell RPM")
            rpm = rpms[0]
        else:
            rpm = Path(os.environ.get("STRATA_RPM", ""))
            require(digest(rpm) == p["inputs"]["strata_sha256"], "Review STRATA_RPM digest")
        shutil.copyfile(rpm, result / RPM)
        (result / RPM).chmod(0o644)
        (result / "input.json").write_text(json.dumps(pin(p), sort_keys=True) + "\n")
        (result / "SHA256SUMS").write_text(f"{digest(result / RPM)}  {RPM}\n")
        sha = verify(p, result)
        result.rename(OUT)
        print("Prepared Strata Shell:", sha)


if __name__ == "__main__":
    try:
        p = contract["read"]()
        contract["gate"](p)
        if sys.argv[1:] == ["stage"]:
            stage(p)
        elif sys.argv[1:] == ["verify"]:
            print(verify(p))
        else:
            raise ValueError("Use stage as the builder or verify.")
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        sys.exit(f"Strata Shell input refused: {error}")
