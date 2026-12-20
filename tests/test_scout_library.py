"""Offline remembered-folder tests with tiny synthetic files (no demo parser)."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from bobby import scout_library as mod


class RememberedLibraryTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / "Capture folder"
        self.folder.mkdir()
        self.config = self.root / "app-settings" / "private-library.json"
        self.library = mod.ScoutLibrary(self.config, cap_bytes=32)

    def record(self, name="game.dem", data=b"sample"):
        file = self.folder / name
        file.write_bytes(data)
        return file

    def entry(self, file):
        return next(row for row in self.library.inventory()["entries"] if row["name"] == file.name)

    def test_private_persisted_metadata_and_opaque_id(self):
        self.assertEqual(self.library.inventory()["status"], "not-configured")
        file = self.record()
        before = self.library.configure(self.folder)
        row, = before["entries"]
        self.assertEqual(before["folderName"], self.folder.name)
        self.assertEqual(row["name"], file.name)
        self.assertRegex(row["id"], r"^[0-9a-f]{32}$")
        self.assertNotIn(str(self.folder), json.dumps(before))
        self.assertEqual(self.entry(file)["id"], row["id"])
        settings = json.loads(self.config.read_bytes())
        self.assertEqual(settings["folder"], str(self.folder))
        self.assertTrue(settings["identity"])
        if os.name != "nt":
            self.assertEqual(self.config.stat().st_mode & 0o077, 0)
        restarted = mod.ScoutLibrary(self.config, cap_bytes=32)
        after, = restarted.inventory()["entries"]
        self.assertNotEqual(after["id"], row["id"])
        self.assertEqual(after["name"], row["name"])
        with self.assertRaises(mod.LibraryError):
            restarted.snapshot(row["id"], self.root / "old")

    def test_bounded_shallow_inventory_does_not_open_demos(self):
        self.record("example.DEM.ZST")
        self.record("readme.txt")
        self.record("oversize.dem", b"x" * 33)
        self.record("zero.dem", b"")
        nested = self.folder / "nested"
        nested.mkdir()
        (nested / "outside-scope.dem").write_bytes(b"demo")
        source = mod._Directory.source

        @contextmanager
        def no_demo_data(directory, name):
            if directory.path == self.folder:
                self.fail("Inventory opened a recording's data stream")
            with source(directory, name) as config_source:
                yield config_source

        with patch.object(mod._Directory, "source", no_demo_data):
            view = self.library.configure(self.folder)
            self.assertEqual([e["name"] for e in view["entries"]], ["example.DEM.ZST"])
            self.assertEqual(view["skipped"], 2)
            with patch.object(mod, "MAX_SCAN", 1):
                limited = self.library.inventory()
                self.assertTrue(limited["limited"])
                self.assertEqual(limited["scanned"], 1)

    def test_compressed_cap_can_be_lower_than_raw_cap(self):
        self.record("long.dem", b"x" * 25)
        self.record("long.dem.zst", b"x" * 25)
        limited = mod.ScoutLibrary(self.config, cap_bytes=32, compressed_cap_bytes=20)
        result = limited.configure(self.folder)
        self.assertEqual([row["name"] for row in result["entries"]], ["long.dem"])
        self.assertEqual(result["skipped"], 1)

    def test_snapshot_only_after_selection_to_new_destination(self):
        file = self.record(data=b"neither parser nor hash inspects me")
        file.write_bytes(b"PBDEMS2\0test")
        self.library.configure(self.folder)
        row = self.entry(file)
        dst = self.root / "snapshot"
        with self.assertRaises(mod.LibraryError):
            self.library.snapshot(str(file), dst)
        self.assertFalse(dst.exists())
        self.assertEqual(self.library.snapshot(row["id"], dst), {"name": file.name, "size": 12})
        self.assertEqual(dst.read_bytes(), b"PBDEMS2\0test")
        with self.assertRaises(mod.LibraryError):
            self.library.snapshot(row["id"], dst)
        self.assertEqual(dst.read_bytes(), b"PBDEMS2\0test")
        self.assertEqual(file.read_bytes(), b"PBDEMS2\0test")

    def test_replaced_or_modified_recording_requires_refresh(self):
        file = self.record("replace.dem", b"same size")
        self.library.configure(self.folder)
        old_id = self.entry(file)["id"]
        mtime = file.stat().st_mtime_ns
        replacement = self.folder / "swap"
        replacement.write_bytes(b"diff data")
        os.utime(replacement, ns=(mtime, mtime))
        replacement.replace(file)
        dst = self.root / "new-snapshot"
        with self.assertRaises(mod.LibraryError):
            self.library.snapshot(old_id, dst)
        self.assertFalse(dst.exists())
        new_id = self.entry(file)["id"]
        self.assertNotEqual(new_id, old_id)
        file.write_bytes(b"same len!")
        with self.assertRaises(mod.LibraryError):
            self.library.snapshot(new_id, dst)
        self.assertFalse(dst.exists())

    def test_changed_during_copy_removes_partial_snapshot(self):
        file = self.record()
        self.library.configure(self.folder)
        row = self.entry(file)
        real_source = mod._Directory.source

        class Wrapped:
            def __init__(self, original):
                self.original = original

            def read(self, size):
                data = self.original.read(size)
                if data:
                    # POSIX fd-relative open allows edits, which the
                    # post-copy identity/size/change check must reject.
                    file.write_bytes(b"changed")
                return data

        @contextmanager
        def racing_source(directory, name):
            with real_source(directory, name) as (src, current):
                yield (Wrapped(src) if directory.path == self.folder else src), current

        if os.name == "nt":
            self.skipTest("Windows guards deny other writes to a held source; exercise race on POSIX.")
        with patch.object(mod._Directory, "source", racing_source):
            dst = self.root / "partial"
            with self.assertRaises(mod.LibraryError):
                self.library.snapshot(row["id"], dst)
            self.assertFalse(dst.exists())

    def test_folder_replacement_is_not_reauthorized(self):
        file = self.record()
        self.library.configure(self.folder)
        row = self.entry(file)
        self.folder.rename(self.root / "old-folder")
        self.folder.mkdir()
        self.record(file.name)
        self.assertEqual(self.library.inventory()["status"], "stale")
        with self.assertRaises(mod.LibraryError):
            self.library.snapshot(row["id"], self.root / "snapshot")

    def test_disconnect_clears_config_but_never_touches_demos(self):
        file = self.record()
        self.library.configure(self.folder)
        row = self.entry(file)
        state = self.library.forget()
        self.assertEqual(state["status"], "not-configured")
        self.assertFalse(self.config.exists())
        self.assertEqual(file.read_bytes(), b"sample")
        with self.assertRaises(mod.LibraryError):
            self.library.snapshot(row["id"], self.root / "snapshot")
        self.assertEqual(self.library.forget()["entries"], [])

    @unittest.skipIf(os.name == "nt", "Symlink creation policy varies on Windows")
    def test_symlinks_hardlinks_and_drive_root_are_rejected(self):
        secret = self.root / "external"
        secret.write_bytes(b"no read")
        (self.folder / "symlink.dem").symlink_to(secret)
        os.link(secret, self.folder / "hardlink.dem")
        folder_link = self.root / "folder-link"
        folder_link.symlink_to(self.folder, target_is_directory=True)
        self.assertEqual(self.library.configure(self.folder)["entries"], [])
        with self.assertRaises(mod.LibraryError):
            self.library.configure(folder_link)
        with self.assertRaises(mod.LibraryError):
            self.library.configure(self.root.anchor)

    @unittest.skipUnless(os.name == "nt", "Native Windows path policy")
    def test_windows_network_device_and_drive_root_rejected(self):
        for invalid in (r"\\example\share", r"\\?\C:\demo-captures", "C:\\"):
            with self.assertRaises(mod.LibraryError):
                self.library.configure(invalid)


if __name__ == "__main__":
    unittest.main()
