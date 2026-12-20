"""5.5.4 dataset HTTP authorization and real desktop-style Studio import."""
import hashlib
from http.client import HTTPConnection
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from bobby.scout_library import ScoutLibrary
from bobby.scout_server import create_server
from bobby.scout_storage import ScoutStorage

TOKEN = "c" * 64
SHA = "b" * 64
SET_ID = "dot_5.5.3_mirage"
ROUND = {
    "demo": "Demo-1",
    "demo_sha256": SHA,
    "map_name": "de_mirage",
    "round_number": 1,
    "replay_mode": "pistols",
    "round_verdict": {"T": {"primary_tactic": "a_split", "summary_note": "test"}},
    "annotations": [
        {"tick": 640, "round_time_sec": 10, "side": "T", "beat": "opening",
         "labels": ["default"], "exclusions": [], "custom_tags": [], "players": ["Player-6"],
         "note": "test", "strokes": []}
    ],
}


class DatasetHttpTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.library_db = self.root / "library.sqlite3"
        library = (
            ScoutLibrary(self.root / "folders.json", cap_bytes=1024),
            TOKEN,
            self.root / "no-native-picker",
            ScoutStorage(self.library_db),
        )
        self.server = create_server(library=library)
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_server)
        self.origin = "http://" + self.server.authority
        self.datasets = self.root / "datasets.sqlite3"
        self.before = self.library_snapshot()

    def stop_server(self):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()

    def library_snapshot(self):
        return {
            path.name: hashlib.sha256(path.read_bytes()).digest()
            for path in self.root.glob("library.sqlite3*")
            # SQLite's mode=ro on a WAL-mode database can create shared-memory
            # coordination metadata and an empty WAL, never persisted records.
            if path.name == "library.sqlite3" or (path.name.endswith("-wal") and path.stat().st_size)
        }

    def call(self, method, path, body=None, *, token=TOKEN, origin=None, raw=None):
        headers = {}
        if token is not None:
            headers["X-Bobby-Library-Token"] = token
        if origin is not None:
            headers["Origin"] = origin
        if body is not None or raw is not None:
            headers["Content-Type"] = "application/json"
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            conn.request(method, path, raw if raw is not None else json.dumps(body) if body is not None else None, headers)
            response = conn.getresponse()
            return response.status, json.loads(response.read())
        finally:
            conn.close()

    def test_guards_and_preview_to_commit_list_delete(self):
        route = "/api/datasets/import"
        data = dict(payload=ROUND, set_id=SET_ID, origin="agent", dry_run=True)
        self.assertEqual(self.call("GET", "/api/datasets/sets", token=None)[0], 403)
        self.assertEqual(self.call("GET", "/api/datasets/sets", origin="https://example.org")[0], 403)
        self.assertEqual(self.call("POST", route, data)[0], 403)
        self.assertEqual(self.call("POST", route, data, origin="https://example.org")[0], 403)
        self.assertEqual(self.call("DELETE", "/api/datasets/sets/" + SET_ID)[0], 403)
        self.assertEqual(self.call("POST", route, {**data, "payload": "C:/library.sqlite3"}, origin=self.origin)[0], 400)
        duplicate = json.dumps(data).replace('"demo": "Demo-1"', '"demo": "Demo-1", "demo": "Demo-2"')
        self.assertEqual(self.call("POST", route, origin=self.origin, raw=duplicate)[0], 400)
        status, preview = self.call("POST", route, data, origin=self.origin)
        self.assertEqual((status, preview.get("rounds_processed")), (200, 1), preview)
        self.assertEqual(self.call("GET", "/api/datasets/sets"), (200, {"sets": []}))
        self.assertFalse(self.datasets.exists())
        data["dry_run"] = False
        status, summary = self.call("POST", route, data, origin=self.origin)
        self.assertEqual((status, summary.get("annotations_written"), summary.get("verdicts_written")), (200, 1, 1), summary)
        self.assertTrue(self.datasets.is_file())
        status, found = self.call("GET", "/api/datasets/sets")
        self.assertEqual((status, len(found["sets"])), (200, 1))
        self.assertEqual(found["sets"][0]["set_id"], SET_ID)
        self.assertEqual(self.call("DELETE", "/api/datasets/sets/" + SET_ID, origin=self.origin)[0], 200)
        self.assertEqual(self.call("GET", "/api/datasets/sets"), (200, {"sets": []}))
        self.assertEqual(self.library_snapshot(), self.before)

    @unittest.skipUnless(os.getenv("BOBBY_TEST_CHROMIUM"), "Set BOBBY_TEST_CHROMIUM for Chromium checks.")
    def test_real_studio_previews_then_commits(self):
        from playwright.sync_api import sync_playwright, expect

        with sync_playwright() as driver:
            browser = driver.chromium.launch(executable_path=os.environ["BOBBY_TEST_CHROMIUM"], headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            errors = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.goto(self.origin + "/#bobby_token=" + TOKEN)
            page.locator("#tools-open").click()
            page.locator("#tool-card-studio").click()
            page.locator("#studio-import-open").click()
            expect(page.locator("#studio-import-dialog")).to_be_visible()
            commit = page.locator("#studio-import-commit")
            preview = page.locator("#studio-import-preview")
            expect(commit).to_be_disabled()
            page.locator("#studio-import-file").set_input_files({
                "name": "mirage.json", "mimeType": "application/json", "buffer": json.dumps(ROUND).encode(),
            })
            page.locator("#studio-import-set").fill(SET_ID)
            file_picker = page.locator("#studio-import-file")
            file_picker.set_input_files({
                "name": "invalid.json", "mimeType": "application/json",
                "buffer": json.dumps(ROUND).encode() + b', "model_or_version": "injected"',
            })
            preview.click()
            expect(page.locator("#studio-import-status")).to_contain_text("valid JSON")
            expect(commit).to_be_disabled()
            file_picker.set_input_files({
                "name": "mirage.json", "mimeType": "application/json", "buffer": json.dumps(ROUND).encode(),
            })
            preview.click()
            expect(page.locator("#studio-import-status")).to_contain_text("Nothing was saved")
            self.assertEqual(self.call("GET", "/api/datasets/sets"), (200, {"sets": []}))
            expect(commit).to_be_enabled()
            page.locator("#studio-import-origin").select_option("corrected")
            expect(commit).to_be_disabled()
            preview.click()
            expect(commit).to_be_enabled()
            commit.click()
            expect(page.locator("#studio-import-status")).to_contain_text("Import saved")
            expect(page.locator("#studio-import-counts")).to_contain_text("Annotations saved: 1")
            self.assertEqual(self.call("GET", "/api/datasets/sets")[1]["sets"][0]["origin"], "corrected")
            page.locator("#studio-import-close").click()
            expect(page.locator("#studio-import-dialog")).to_be_hidden()
            self.assertEqual(errors, [])
            browser.close()
        self.assertEqual(self.library_snapshot(), self.before)
