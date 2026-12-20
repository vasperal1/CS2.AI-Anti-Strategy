"""Chromium QA for launcher-authorized remembered-library UI with fake recordings."""

import json
import os
from pathlib import Path
import re
import sys
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch

from bobby.scout_library import ScoutLibrary
from bobby.scout_server import DEMO_MAGIC, create_server
from test_scout_batch_http import ROOT, fixture_round


CHROMIUM = os.environ.get("BOBBY_TEST_CHROMIUM")


@unittest.skipUnless(CHROMIUM, "set BOBBY_TEST_CHROMIUM for remembered-folder UI coverage")
class RememberedBrowserTests(unittest.TestCase):
    def live_app(self, config, token, analyzer):
        service = ScoutLibrary(config, cap_bytes=2**20)
        app = create_server(web_dir=ROOT / "web", analyzer=analyzer,
                            library=(service, token, Path(sys.executable)))
        thread = Thread(target=app.serve_forever, kwargs={"poll_interval": 0.03}, daemon=True)
        thread.start()

        def close():
            app.shutdown()
            thread.join(5)
            app.server_close()
        self.addCleanup(close)
        return "http://" + app.authority

    def test_startup_restart_and_stale_selection_remain_explicit(self):
        from playwright.sync_api import expect, sync_playwright

        tmp = tempfile.TemporaryDirectory(prefix="bobby-remembered-browser-")
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        folder = base / "Synthetic remembered folder"
        folder.mkdir()
        first = folder / "first.dem"
        first.write_bytes(DEMO_MAGIC + b"fictional first replay bytes")
        second = folder / "second.dem"
        second.write_bytes(DEMO_MAGIC + b"fictional second replay bytes")
        manual = base / "One-time manual folder"
        manual.mkdir()
        (manual / "one-time.dem").write_bytes(DEMO_MAGIC + b"manual fixture")
        config = base / "settings" / "folder.json"
        reads, traffic, referrers = [], [], []

        def analyzer(path, team):
            reads.append(path.read_bytes())
            return [fixture_round(1)]

        # No OS file dialog is needed on CI. The trusted native helper's
        # selection is injected; the actual local HTTP service, persistence
        # and browser rendering are exercised.
        tokens = ("a" * 64, "b" * 64)
        origin = self.live_app(config, tokens[0], analyzer)
        chosen = [folder]
        with patch("bobby.scout_server._pick_library_folder", side_effect=lambda picker: chosen[-1]):
            with sync_playwright() as driver:
                browser = driver.chromium.launch(
                    executable_path=CHROMIUM, headless=True,
                    args=["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"],
                )
                try:
                    page = browser.new_page()
                    errors = []
                    page.on("pageerror", lambda exc: errors.append(type(exc).__name__))

                    def observe(request):
                        # Never ask Playwright to materialize File request bodies.
                        body = request.post_data if request.url.endswith("/api/library/scout") else None
                        traffic.append((request.method, request.url, body))
                        referrers.append(request.headers.get("referer", ""))

                    page.on("request", observe)
                    page.add_init_script("window.__BOBBY_TEST_FIXTURES__ = true")
                    page.goto(origin + "/#bobby_token=" + tokens[0])
                    expect(page.locator("#remembered-library")).to_be_visible()
                    expect(page.locator("#remembered-status")).to_contain_text(re.compile("no .*folder", re.I))
                    self.assertEqual(page.url, origin + "/")
                    self.assertFalse(reads)
                    self.assertFalse(any(u.endswith("/api/library/scout") for _, u, _ in traffic))
                    page.locator("#remembered-pick").click()
                    checks = page.locator("#folder-file-list input[type=checkbox]")
                    expect(checks).to_have_count(2)
                    expect(page.locator("#folder-file-list")).to_contain_text("first.dem")
                    expect(page.locator("#scout-button")).to_be_disabled()
                    checks.first.check()
                    expect(page.locator("#scout-button")).to_be_enabled()
                    self.assertFalse(reads)
                    self.assertFalse(any(u.endswith("/api/library/scout") for _, u, _ in traffic))
                    page.locator("#scout-button").click()
                    expect(page.locator("#source-pill")).to_have_text("Real demo")
                    self.assertEqual(reads, [first.read_bytes()])
                    self.assertNotIn(str(folder), page.locator("#remembered-library").inner_text())
                    self.assertEqual(page.url, origin + "/")

                    chosen.append(None)
                    before = len(reads)
                    expect(page.locator("#library-edit")).to_have_attribute("aria-expanded", "false")
                    page.locator("#library-edit").click()
                    page.locator("#remembered-pick").click()
                    expect(page.locator("#remembered-status")).to_contain_text(re.compile("cancel", re.I))
                    expect(page.locator("#folder-inventory")).to_be_visible()
                    expect(page.locator("#result-panel")).to_be_hidden()
                    page.locator("#library-edit").click()
                    expect(page.locator("#result-panel")).to_be_visible()
                    self.assertEqual(len(reads), before)

                    without_launcher = browser.new_page()
                    unauthenticated = []
                    without_launcher.on("request", lambda req: unauthenticated.append(req.url))
                    without_launcher.add_init_script("window.__BOBBY_TEST_FIXTURES__ = true")
                    without_launcher.goto(origin + "/")
                    expect(without_launcher.locator("#remembered-status")).to_contain_text(
                        re.compile("reopen.*launcher", re.I))
                    self.assertFalse(any("/api/library/" in u for u in unauthenticated))
                    without_launcher.close()

                    restart_origin = self.live_app(config, tokens[1], analyzer)
                    page.add_init_script("window.__BOBBY_TEST_FIXTURES__ = true")
                    page.goto(restart_origin + "/#bobby_token=" + tokens[1])
                    expect(page.locator("#remembered-library")).to_be_visible()
                    expect(checks).to_have_count(2)
                    expect(page.locator("#folder-file-list input:checked")).to_have_count(0)
                    expect(page.locator("#scout-button")).to_be_disabled()
                    self.assertEqual(len(reads), before, "Restart decoded a remembered recording")
                    self.assertEqual(page.url, restart_origin + "/")
                    page.locator("#demo-folder").set_input_files(str(manual))
                    expect(page.locator("#folder-file-list")).to_contain_text("one-time.dem")
                    expect(checks).to_have_count(1)
                    expect(page.locator("#remembered-use")).to_be_visible()
                    page.locator("#remembered-use").click()
                    expect(checks).to_have_count(2)
                    expect(page.locator("#folder-file-list")).to_contain_text("first.dem")
                    expect(page.locator("#folder-file-list input:checked")).to_have_count(0)
                    self.assertEqual(len(reads), before, "Switching folder modes opened a recording")
                    checks.first.check()
                    first.unlink()
                    page.locator("#scout-button").click()
                    expect(page.locator("#remembered-status")).to_contain_text(re.compile("refresh", re.I))
                    expect(page.locator("#folder-inventory-status")).to_contain_text(re.compile("needs refresh", re.I))
                    expect(page.locator("#scout-button")).to_be_disabled()
                    self.assertEqual(len(reads), before)
                    page.locator("#remembered-refresh").click()
                    expect(checks).to_have_count(1)
                    expect(page.locator("#folder-file-list")).to_contain_text("second.dem")
                    expect(page.locator("#folder-inventory-status")).to_contain_text("1 demo recording listed")
                    expect(page.locator("#folder-file-list input:checked")).to_have_count(0)
                    self.assertEqual(len(reads), before)
                    page.locator("#remembered-disconnect").click()
                    expect(page.locator("#remembered-status")).to_contain_text(re.compile("forgotten|no .*folder", re.I))
                    self.assertTrue(second.exists())
                    for token in tokens:
                        self.assertTrue(all(token not in u and token not in (body or "")
                                            for _, u, body in traffic))
                    self.assertFalse(any(referrers), "Loopback launcher token could leak through referrer policy")
                    self.assertFalse(any(str(folder) in (body or "") for _, _, body in traffic))
                    self.assertEqual(errors, [])

                    jobs = [json.loads(body) for method, url, body in traffic
                            if method == "POST" and url.endswith("/api/library/scout")]
                    self.assertEqual(len(jobs), 2, "Expected exactly the confirmed and stale attempts")
                    for job in jobs:
                        self.assertEqual(set(job), {"id"})
                        self.assertRegex(job["id"], r"^[a-f0-9]{32}$")
                    self.assertTrue(all(url.startswith((origin + "/", restart_origin + "/"))
                                        for _, url, _ in traffic))
                finally:
                    browser.close()
