"""Independent compact library QA in local Chromium using fictional inputs.

Set BOBBY_TEST_CHROMIUM to opt in; BOBBY_TEST_COMPACT_WEB can point at an
alternate private web checkout for pre-merge verification.
"""

import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from radar_browser_checks import ensure_local_traffic

from bobby.scout_server import DEMO_MAGIC, create_server
from test_scout_batch_http import ROOT
from test_scout_dashboard_browser import MONITOR
from test_scout_first_kill_browser import data_sets


CHROMIUM = os.environ.get("BOBBY_TEST_CHROMIUM")
WEB = Path(os.environ.get("BOBBY_TEST_COMPACT_WEB") or ROOT / "web")
LONG = "demorecordingreview" * 10 + ".dem"


@unittest.skipUnless(CHROMIUM, "set BOBBY_TEST_CHROMIUM for optional compact library checks")
class CompactLibraryBrowserTests(unittest.TestCase):
    def setUp(self):
        from playwright.sync_api import expect, sync_playwright

        self.expect = expect
        self.decoded = []
        rows = data_sets()["a"]

        def analyzer(path, team, *, mode="pistols"):
            self.assertIsNone(team)
            key = path.read_bytes()[-1:]
            self.decoded.append((key, mode))
            if key == b"x":
                raise ValueError("Fictional recording could not be decoded")
            return rows if mode == "regulation" else [r for r in rows if r["round"] in (1, 13)]

        self.server = create_server(web_dir=WEB, analyzer=analyzer)
        self.worker = Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.03}, daemon=True)
        self.worker.start()
        self.addCleanup(self.stop_server)
        self.origin = f"http://{self.server.authority}/"
        pw = sync_playwright().start()
        self.addCleanup(pw.stop)
        self.browser = pw.chromium.launch(executable_path=CHROMIUM, headless=True,
                                          args=["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
        self.addCleanup(self.browser.close)

    def stop_server(self):
        self.server.shutdown()
        self.worker.join(5)
        self.server.server_close()

    def open(self, width, height):
        self.page = self.browser.new_page(viewport={"width": width, "height": height},
                                          reduced_motion="reduce")
        self.addCleanup(self.page.close)
        self.page.set_default_timeout(5000)
        self.page.add_init_script("(" + MONITOR + ")();")
        self.requests, self.errors = [], []
        self.page.on("request", lambda req: self.requests.append((req.method, req.url)))
        self.page.on("pageerror", lambda error: self.errors.append(type(error).__name__))
        self.page.add_init_script("window.__BOBBY_TEST_FIXTURES__ = true")
        self.page.goto(self.origin)
        self.expect(self.loc("#parser-status")).to_have_text("Local parser ready")
        self.expect(self.loc("#library-edit")).to_be_hidden()
        self.expect(self.loc("#library-settings")).to_be_visible()
        self.expect(self.loc("#scout-button")).to_be_disabled()
        self.expect(self.loc("#result-panel")).to_be_hidden()

    def loc(self, sel):
        return self.page.locator(sel)

    def no_overflow(self, width):
        self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), width)

    def set_file(self, name, key):
        self.loc("#demo-files").set_input_files({
            "name": name, "mimeType": "application/octet-stream", "buffer": DEMO_MAGIC + key,
        })
        self.expect(self.loc("#scout-button")).to_be_enabled()

    def unchanged_navigation(self):
        ensure_local_traffic(self, self.requests, self.origin)
        self.assertEqual(self.page.url, self.origin)
        self.assertEqual(len(self.page.context.pages), 1)
        self.assertEqual(self.errors, [])

    def scout(self):
        self.loc("#scout-button").focus()
        self.page.keyboard.press("Enter")
        self.expect(self.loc("#source-pill")).to_have_text("Real demo")
        self.expect(self.loc("#library-edit")).to_be_visible()
        self.expect(self.loc("#library-edit")).to_have_attribute("aria-expanded", "false")
        self.expect(self.loc("#library-source-actions")).to_be_hidden()
        self.expect(self.loc("#library-settings")).to_be_hidden()
        self.expect(self.loc("#scout-heading")).to_be_focused()

    def test_desktop_compacts_only_after_explicit_scout_and_retains_exact_proof_on_edit(self):
        self.open(1280, 720)
        self.set_file("fictional-desktop.dem", b"a")
        self.loc("#scout-mode").select_option("regulation")
        self.assertEqual(self.decoded, [])
        self.assertFalse(any(method == "POST" for method, _ in self.requests))
        self.expect(self.loc("#result-panel")).to_be_hidden()

        self.scout()
        self.assertEqual(self.decoded, [(b"a", "regulation")])
        self.expect(self.loc("#library-summary")).to_have_text("1 recording loaded · Regulation")
        self.loc("#batch-team").select_option("Sample Team")
        jump = self.loc("#regulation-first-kill-jump")
        self.expect(jump).to_contain_text("6510")
        jump.click()
        tick = self.loc("#viewer [data-bobby-tick]")
        self.expect(tick).to_have_text("Tick 6510")
        self.expect(self.loc("#replay-heading")).to_be_focused()
        self.page.evaluate("window.scrollTo(0, 0)")
        for sel in ("#scout-heading", "#regulation-round", "#replay-heading"):
            bottom = self.loc(sel).evaluate("e => e.getBoundingClientRect().bottom")
            self.assertLess(bottom, 720, f"{sel} should start above the desktop fold")
        before = len(self.requests)

        edit = self.loc("#library-edit")
        edit.focus()
        self.page.keyboard.press("Enter")
        self.expect(edit).to_be_focused()
        self.expect(edit).to_have_attribute("aria-expanded", "true")
        self.expect(edit).to_have_text("Hide selection")
        self.expect(self.loc("#library-source-actions")).to_be_visible()
        self.expect(self.loc("#file-list")).to_contain_text("fictional-desktop.dem")
        self.expect(self.loc("#result-panel")).to_be_visible()
        self.expect(tick).to_have_text("Tick 6510")
        self.page.keyboard.press("Tab")
        self.expect(self.loc("#sample-button")).to_be_focused()
        self.page.keyboard.press("Shift+Tab")
        self.expect(edit).to_be_focused()
        self.page.keyboard.press("Space")
        self.expect(edit).to_be_focused()
        self.expect(edit).to_have_attribute("aria-expanded", "false")
        self.expect(self.loc("#library-settings")).to_be_hidden()
        self.expect(tick).to_have_text("Tick 6510")
        self.assertEqual(self.requests[before:], [], "Edit without choosing anything re-imported evidence")
        self.assertEqual(self.decoded, [(b"a", "regulation")])

        edit.click()
        self.set_file("fictional-new-selection.dem", b"b")
        self.expect(self.loc("#result-panel")).to_be_hidden()
        self.expect(edit).to_be_hidden()
        self.expect(self.loc("#library-settings")).to_be_visible()
        self.assertEqual(self.requests[before:], [], "A changed selection bypassed explicit Scout")
        self.assertEqual(self.decoded, [(b"a", "regulation")])
        self.scout()
        self.assertEqual(self.decoded, [(b"a", "regulation"), (b"b", "regulation")])
        self.expect(self.loc("#selected-round")).to_contain_text("fictional-new-selection.dem")
        self.unchanged_navigation()

    def test_mobile_long_session_folder_names_unparsed_until_confirm_and_errors_stay_expanded(self):
        temp = TemporaryDirectory(prefix="bobby-fixture-folder-")
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name) / "Fictional team folder"
        folder.mkdir()
        (folder / LONG).write_bytes(DEMO_MAGIC + b"c")
        invalid = "xxfailed" + LONG
        (folder / invalid).write_bytes(DEMO_MAGIC + b"x")

        for width, height in ((320, 680), (375, 812)):
            with self.subTest(width=width):
                self.open(width, height)
                decoded_before = len(self.decoded)
                req_before = len(self.requests)
                self.loc("#demo-folder").set_input_files(str(folder))
                checks = self.loc("#folder-file-list input[type=checkbox]")
                self.expect(checks).to_have_count(2)
                self.expect(self.loc("#folder-inventory")).to_be_visible()
                self.expect(self.loc("#folder-selection-count")).to_contain_text("0 of 5")
                self.no_overflow(width)
                good = self.loc("#folder-file-list label").filter(has=self.page.get_by_text(LONG, exact=True)).get_by_role("checkbox")
                self.expect(good).to_have_accessible_name(re.compile(re.escape(LONG)))
                good.focus()
                self.page.keyboard.press("Space")
                self.expect(good).to_be_checked()
                self.expect(self.loc("#scout-button")).to_be_enabled()
                self.assertEqual(self.page.evaluate("window.__scoutTestReads"), [],
                                 "File or hash was read before the explicit Scout")
                self.assertEqual(self.requests[req_before:], [])
                self.assertEqual(len(self.decoded), decoded_before)
                self.page.evaluate("window.scrollTo(0, 0)")
                button_box = self.loc("#scout-button").bounding_box()
                self.assertIsNotNone(button_box)
                self.assertGreaterEqual(button_box["y"], 0)
                self.assertLessEqual(button_box["y"] + button_box["height"], height)
                self.no_overflow(width)

                self.scout()
                self.expect(self.loc("#library-summary")).to_have_text("1 recording loaded · Pistols")
                self.expect(self.loc("#selected-round")).to_contain_text(LONG)
                self.no_overflow(width)
                self.assertEqual(self.decoded[decoded_before:], [(b"c", "pistols")])
                edit = self.loc("#library-edit")
                edit.focus()
                self.page.keyboard.press("Enter")
                self.expect(edit).to_have_attribute("aria-expanded", "true")
                self.expect(good).to_be_checked()
                self.expect(self.loc("#folder-inventory")).to_be_visible()
                self.expect(self.loc("#result-panel")).to_be_hidden()
                before = len(self.requests)
                edit.click()
                self.expect(self.loc("#folder-inventory")).to_be_hidden()
                self.expect(self.loc("#result-panel")).to_be_visible()
                self.assertEqual(self.requests[before:],[])
                edit.click()
                self.no_overflow(width)

                good.uncheck()
                bad = self.loc("#folder-file-list label").filter(has=self.page.get_by_text(invalid, exact=True)).get_by_role("checkbox")
                bad.focus()
                self.page.keyboard.press("Space")
                self.expect(bad).to_be_checked()
                self.expect(self.loc("#result-panel")).to_be_hidden()
                self.assertEqual(self.decoded[decoded_before:], [(b"c", "pistols")])
                self.loc("#scout-button").focus()
                self.page.keyboard.press("Enter")
                self.expect(self.loc("#library-alert")).to_be_visible()
                self.expect(self.loc("#batch-results")).to_be_visible()
                self.expect(self.loc("#library-settings")).to_be_visible()
                self.expect(self.loc("#folder-inventory")).to_be_visible()
                self.expect(self.loc("#library-source-actions")).to_be_visible()
                self.expect(edit).to_be_hidden()
                self.expect(self.loc("#result-panel")).to_be_hidden()
                self.expect(self.loc("#batch-source-list")).to_contain_text(invalid)
                self.assertEqual(self.decoded[decoded_before:], [(b"c", "pistols"), (b"x", "pistols")])
                self.no_overflow(width)
                self.unchanged_navigation()
                self.page.close()
