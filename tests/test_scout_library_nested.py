from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from bobby.scout_library import LibraryError, ScoutLibrary


class NestedLibraryTests(unittest.TestCase):
    def test_nested_metadata_budget_and_snapshot(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "Demos"
            folder = root / "League"
            folder.mkdir(parents=True)
            demo = folder / "map.dem"
            demo.write_bytes(b"test")
            lib = ScoutLibrary(base / "Settings" / "folder.json", cap_bytes=64)
            self.assertEqual(lib.configure(root)["entries"], [])
            limited = lib.inventory(include_subfolders=True, max_scan=1)
            self.assertTrue(limited["limited"])
            self.assertEqual(limited["entries"], [])
            row, = lib.inventory(include_subfolders=True)["entries"]
            self.assertEqual(lib.entry_info(row["id"])[0], demo)
            out = base / "staged.dem"
            lib.snapshot(row["id"], out)
            self.assertEqual(out.read_bytes(), b"test")
            folder.rename(root / "Moved")
            with self.assertRaises(LibraryError):
                lib.snapshot(row["id"], base / "tampered.dem")
            moved, = lib.inventory(include_subfolders=True)["entries"]
            lib.inventory()
            with self.assertRaises(LibraryError):
                lib.entry_info(moved["id"])

    def test_never_walk_directory_alias(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            outside = base / "Outside"
            outside.mkdir()
            (outside / "private.dem").write_bytes(b"outside")
            root = base / "Demos"
            root.mkdir()
            try:
                (root / "Alias").symlink_to(outside, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("Symlinks unavailable")
            lib = ScoutLibrary(base / "Settings" / "folder.json", cap_bytes=64)
            lib.configure(root)
            self.assertEqual(lib.inventory(include_subfolders=True)["entries"], [])
