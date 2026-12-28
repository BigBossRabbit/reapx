#!/usr/bin/env python3
"""test_path_guard.py — the file-import boundary (Hermes-free).

File imports resolve inside the owner-selected import_dir only (symlinks
followed), Hermes' read guard (check_read) applies on top, and inline items
need no folder.
"""
import importlib
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

PLUGIN_PKG = "reapx_under_test"


def _load_plugin(pkg=PLUGIN_PKG):
    if pkg in sys.modules:
        return sys.modules[pkg]
    spec = importlib.util.spec_from_file_location(
        pkg, REPO_ROOT / "__init__.py",
        submodule_search_locations=[str(REPO_ROOT)])
    module = importlib.util.module_from_spec(spec)
    module.__path__ = [str(REPO_ROOT)]
    sys.modules[pkg] = module
    spec.loader.exec_module(module)
    return module


class ImportPathGuardTests(unittest.TestCase):
    """The path guard: file imports live inside the owner-selected import_dir
    (symlinks resolved), Hermes' read guard applies, inline needs no folder."""

    SAMPLE = [{"id": "dQw4w9WgXcQ", "title": "A sample video"}]

    @classmethod
    def setUpClass(cls):
        cls.plugin = _load_plugin()
        cls.ei = importlib.import_module(PLUGIN_PKG + ".export_import")

    def _write(self, td, name="saved_items.json"):
        p = Path(td) / name
        p.write_text(json.dumps(self.SAMPLE), encoding="utf-8")
        return p

    def test_relative_path_resolves_inside_the_directory(self):
        with tempfile.TemporaryDirectory() as td:
            self._write(td)
            items = self.ei.load(path="saved_items.json", import_dir=td)
        self.assertEqual(len(items), 1)

    def test_absolute_path_inside_the_directory_is_accepted(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._write(td)
            items = self.ei.load(path=str(p), import_dir=td)
        self.assertEqual(len(items), 1)

    def test_path_outside_the_directory_is_refused(self):
        with tempfile.TemporaryDirectory() as td, \
                tempfile.TemporaryDirectory() as other:
            p = Path(other) / "saved_items.json"
            p.write_text(json.dumps(self.SAMPLE), encoding="utf-8")
            with self.assertRaises(self.ei.ImportValidationError) as cm:
                self.ei.load(path=str(p), import_dir=td)
        self.assertIn("outside the owner-selected import_dir",
                      str(cm.exception))

    def test_dotdot_escape_is_refused(self):
        with tempfile.TemporaryDirectory() as outer:
            inbox = Path(outer) / "inbox"
            inbox.mkdir()
            (Path(outer) / "saved_items.json").write_text(
                json.dumps(self.SAMPLE), encoding="utf-8")
            with self.assertRaises(self.ei.ImportValidationError) as cm:
                self.ei.load(path="../saved_items.json", import_dir=str(inbox))
        self.assertIn("outside the owner-selected import_dir",
                      str(cm.exception))

    def test_symlink_pointing_outside_is_refused(self):
        with tempfile.TemporaryDirectory() as td, \
                tempfile.TemporaryDirectory() as other:
            target = Path(other) / "saved_items.json"
            target.write_text(json.dumps(self.SAMPLE), encoding="utf-8")
            os.symlink(target, Path(td) / "link.json")
            with self.assertRaises(self.ei.ImportValidationError) as cm:
                self.ei.load(path="link.json", import_dir=td)
        self.assertIn("outside the owner-selected import_dir",
                      str(cm.exception))

    def test_symlink_inside_resolves_and_is_accepted(self):
        with tempfile.TemporaryDirectory() as td:
            real = self._write(td, "real.json")
            os.symlink(real, Path(td) / "alias.json")
            items = self.ei.load(path="alias.json", import_dir=td)
        self.assertEqual(len(items), 1)

    def test_no_import_dir_refuses_the_file_but_inline_still_works(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._write(td)
            with self.assertRaises(self.ei.ImportValidationError) as cm:
                self.ei.load(path=str(p))
        self.assertIn("import_dir", str(cm.exception))
        items = self.ei.load(items=self.SAMPLE)
        self.assertEqual(len(items), 1)

    def test_hermes_read_guard_refusal_blocks_the_read(self):
        with tempfile.TemporaryDirectory() as td:
            self._write(td)
            with self.assertRaises(self.ei.ImportValidationError) as cm:
                self.ei.load(path="saved_items.json", import_dir=td,
                             check_read=lambda p: "Blocked: credential store")
        self.assertIn("Hermes file-read protection", str(cm.exception))

    def test_hermes_read_guard_receives_the_resolved_path(self):
        seen = []
        with tempfile.TemporaryDirectory() as td:
            self._write(td)
            self.ei.load(path="saved_items.json", import_dir=td,
                         check_read=lambda p: seen.append(p) or None)
        self.assertEqual(len(seen), 1)
        self.assertEqual(Path(seen[0]).name, "saved_items.json")
        self.assertTrue(os.path.isabs(seen[0]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
