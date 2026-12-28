#!/usr/bin/env python3
"""test_paths.py — the data-dir seam. Hermes-free.

The contract: explicit ``--data-dir`` > ``REAPX_DATA_DIR`` env >
``<repo>/data`` (the standalone default). Zero standalone behavior change; the
plugin passes its plugin-data dir.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = REPO_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import reapx_paths as paths  # noqa: E402


class ResolveDataDirTests(unittest.TestCase):
    def setUp(self):
        self._env = os.environ.pop("REAPX_DATA_DIR", None)
        self.addCleanup(lambda: os.environ.pop("REAPX_DATA_DIR", None))
        if self._env:
            os.environ["REAPX_DATA_DIR"] = self._env

    def test_default_is_repo_data(self):
        self.assertEqual(paths.resolve_data_dir(), paths.DEFAULT_DATA_DIR)
        self.assertEqual(paths.DEFAULT_DATA_DIR, SCRIPTS.parent / "data")

    def test_env_override(self):
        with tempfile.TemporaryDirectory() as td:
            os.environ["REAPX_DATA_DIR"] = td
            self.assertEqual(paths.resolve_data_dir(), Path(td))

    def test_explicit_arg_beats_env(self):
        with tempfile.TemporaryDirectory() as td1, \
                tempfile.TemporaryDirectory() as td2:
            os.environ["REAPX_DATA_DIR"] = td1
            self.assertEqual(paths.resolve_data_dir(td2), Path(td2))

    def test_env_empty_means_default(self):
        os.environ["REAPX_DATA_DIR"] = ""
        self.assertEqual(paths.resolve_data_dir(), paths.DEFAULT_DATA_DIR)

    def test_data_file(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(paths.data_file("ledger.json", td),
                             Path(td) / "ledger.json")

    def test_strip_data_dir_flag(self):
        self.assertEqual(
            paths.strip_data_dir_flag(["--data-dir", "/x", "y"]), ["y"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
