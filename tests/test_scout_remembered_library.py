"""Remembered-folder tests on fixture bytes only (no real launcher permission)."""

from contextlib import closing, contextmanager
import http.client
import json
from pathlib import Path
import sys
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch

from bobby.scout_library import LibraryError, ScoutLibrary, _Directory
from bobby.scout_server import DEMO_MAGIC, create_server
from test_scout_batch_http import ROOT, fixture_round


class RememberedLibraryTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="bobby-remembered-test-")
        self.addCleanup(scratch.cleanup)
        self.base = Path(scratch.name)
        self.config = self.base / "settings" / "folder.json"
        self.folder = self.base / "Fictional demo folder"
        self.folder.mkdir()
        self.demo = self.folder / "top.dem"
        self.demo.write_bytes(DEMO_MAGIC + b"synthetic unparsed payload")
        (self.folder / "ignore.txt").write_text("not a recording")
        (self.folder / "nested").mkdir()
        (self.folder / "nested" / "ignore.dem").write_bytes(DEMO_MAGIC)
        (self.folder / "over-limit.dem").write_bytes(b"x" * 129)
        self.library = ScoutLibrary(self.config, cap_bytes=128)

    def assert_metadata_only(self, inventory):
        self.assertEqual(inventory["status"], "ready")
        self.assertEqual(inventory["folderName"], self.folder.name)
        self.assertEqual([row["name"] for row in inventory["entries"]], ["top.dem"])
        self.assertEqual(set(inventory["entries"][0]), {"id", "name", "size", "lastModified"})
        self.assertNotIn(str(self.folder), json.dumps(inventory))

    def test_restarted_service_restores_only_metadata_and_requires_fresh_entry_id(self):
        self.assertEqual(self.library.inventory()["status"], "not-configured")
        seen = []
        original = _Directory.source

        @contextmanager
        def monitored(directory, name):
            seen.append(name)
            with original(directory, name) as opened:
                yield opened

        with patch.object(_Directory, "source", monitored):
            before = self.library.configure(self.folder)
            self.assert_metadata_only(before)
            refreshed = self.library.inventory()
            old = before["entries"][0]["id"]
            self.assertEqual(refreshed["entries"][0]["id"], old)
            restarted = ScoutLibrary(self.config, cap_bytes=128)
            after = restarted.inventory()
            self.assert_metadata_only(after)
            new = after["entries"][0]["id"]
            self.assertNotEqual(old, new)
            self.assertTrue(seen, "Expected settings reads during restart")
            self.assertEqual(set(seen), {self.config.name},
                             "Inventory opened a recording body without consent")
            with self.assertRaises(LibraryError):
                restarted.snapshot(old, self.base / "must-not-exist.dem")
            self.assertFalse((self.base / "must-not-exist.dem").exists())
            out = self.base / "explicit-snapshot.dem"
            self.assertEqual(restarted.snapshot(new, out)["name"], self.demo.name)
            self.assertIn(self.demo.name, seen)
            self.assertEqual(out.read_bytes(), self.demo.read_bytes())
            self.assertEqual(restarted.forget()["status"], "not-configured")
        self.assertTrue(self.demo.exists(), "Forget must not delete the user's demo")
        self.assertEqual(ScoutLibrary(self.config, cap_bytes=128).inventory()["status"], "not-configured")

    def test_same_name_replacement_does_not_reuse_an_old_entry_or_folder_identity(self):
        old = self.library.configure(self.folder)["entries"][0]["id"]
        replacement = self.base / "replacement"
        replacement.write_bytes(DEMO_MAGIC + b"new bytes")
        replacement.replace(self.demo)
        out = self.base / "stale-copy.dem"
        with self.assertRaises(LibraryError) as blocked:
            self.library.snapshot(old, out)
        self.assertNotIn(str(self.folder), str(blocked.exception))
        self.assertFalse(out.exists())
        new = self.library.inventory()["entries"][0]["id"]
        self.assertNotEqual(new, old)

        moved = self.base / "old-folder"
        self.folder.rename(moved)
        self.folder.mkdir()
        (self.folder / self.demo.name).write_bytes(b"not the previously approved folder")
        self.assertEqual(self.library.inventory()["status"], "stale")
        self.assertEqual(ScoutLibrary(self.config, cap_bytes=128).inventory()["entries"], [])
        self.assertEqual(ScoutLibrary(self.config, cap_bytes=128).inventory()["status"], "stale")

    def test_real_loopback_requires_launcher_token_and_explicit_recording_id(self):
        decoded = []
        token = "a" * 64  # Fictional test token, never a real launcher session.

        def analyzer(path, team):
            decoded.append(path.read_bytes())
            return [fixture_round(1)]

        app = create_server(web_dir=ROOT / "web", analyzer=analyzer,
                            library=(self.library, token, Path(sys.executable)))
        thread = Thread(target=app.serve_forever, kwargs={"poll_interval": 0.03}, daemon=True)
        thread.start()

        def cleanup():
            app.shutdown()
            thread.join(5)
            app.server_close()
        self.addCleanup(cleanup)

        def request(action, *, body=None, key=token, origin=None):
            headers = {"Origin": origin or f"http://{app.authority}", "X-Bobby-Library-Token": key}
            if body is not None:
                headers["Content-Type"] = "application/json"
            with closing(http.client.HTTPConnection("127.0.0.1", app.server_port, timeout=10)) as conn:
                conn.request("POST", "/api/library/" + action, body=body, headers=headers)
                with conn.getresponse() as response:
                    payload = json.load(response)
                    self.assertNotIn(str(self.folder), json.dumps(payload))
                    return response.status, payload

        self.assertEqual(request("inventory", key="b"*64)[0], 403)
        self.assertEqual(request("inventory", origin="https://outside.invalid")[0], 403)
        self.assertEqual(request("inventory")[1]["status"], "not-configured")
        with patch("bobby.scout_server._pick_library_folder", return_value=self.folder) as picker:
            self.assertEqual(request("pick", body=json.dumps({"path": str(self.folder)}))[0], 400)
            picker.assert_not_called()
            status, picked = request("pick")
            self.assertEqual(status, 200)
            picker.assert_called_once()
        self.assert_metadata_only(picked)
        self.assertEqual(request("inventory")[0], 200)
        self.assertEqual(decoded, [])
        self.assertEqual(request("scout", body=json.dumps({"path": str(self.demo)}))[0], 400)
        self.assertEqual(decoded, [])
        eid = picked["entries"][0]["id"]
        status, result = request("scout", body=json.dumps({"id": eid}))
        self.assertEqual(status, 200)
        self.assertEqual(result["sourceName"], self.demo.name)
        self.assertEqual(decoded, [self.demo.read_bytes()])
        self.demo.unlink()
        self.assertEqual(request("scout", body=json.dumps({"id": eid}))[0], 409)
        self.assertEqual(len(decoded), 1, "A missing selection reached the decoder")
        self.assertEqual(request("disconnect")[1]["status"], "not-configured")
