# SPDX-License-Identifier: GPL-3.0-only
"""Staging contract with dummy files. These tests do not launch a desktop."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from stage import APP, FILES, stage


class StageTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "out"
        self.bundle = Path(tmp.name) / "bundle"
        for name in FILES:
            path = self.bundle / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(b"fixture")
        (self.bundle / "gofr-welcome").chmod(0o755)

    def test_isolated_tree(self):
        stage(self.bundle, self.out)
        self.assertTrue((self.out / "usr/bin/gofr-welcome").is_file())
        self.assertTrue((self.out / f"usr/share/applications/{APP}.desktop").is_file())
        self.assertTrue((self.out / "usr/share/licenses/gofr-welcome/LICENSE").is_file())
        desktop = (self.out / "etc/xdg/autostart/gofr-welcome-once.desktop").read_text()
        self.assertIn("OnlyShowIn=X-Strata;", desktop)
        self.assertIn("Exec=/usr/bin/gofr-welcome --once", desktop)
        with self.assertRaises(ValueError):
            stage(self.bundle, self.out)

    def test_missing_notices(self):
        (self.bundle / "data/flutter_assets/NOTICES.Z").unlink()
        with self.assertRaises(ValueError):
            stage(self.bundle, self.out)
        self.assertFalse(self.out.exists())

    def test_recursive_destination(self):
        with self.assertRaises(ValueError):
            stage(self.bundle, self.bundle / "recursive")

    def test_linked_bundle_file(self):
        (self.bundle / "linked").symlink_to("gofr-welcome")
        with self.assertRaises(ValueError):
            stage(self.bundle, self.out)
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
