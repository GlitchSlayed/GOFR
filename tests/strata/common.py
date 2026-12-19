# SPDX-License-Identifier: MIT
from pathlib import Path
import importlib.util

ROOT = Path(__file__).resolve().parents[2]
SETUP = ROOT / "src/strata-setup"


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
