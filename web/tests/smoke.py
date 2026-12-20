"""File:// Chromium smoke tests. No application server or real demos required."""

import os
from pathlib import Path
import re
import unittest

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError as exc:
    raise SystemExit("Install Playwright for this optional browser test. See web/tests/README.md.") from exc


INDEX = Path(os.environ.get("BOBBY_TEST_PAGE") or
             Path(__file__).resolve().parents[1].joinpath("index.html")).resolve().as_uri()


class ScoutSmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        driver = sync_playwright().start()
        cls.addClassCleanup(driver.stop)
        cls.browser = driver.chromium.launch(
            executable_path=os.environ.get("BOBBY_TEST_CHROMIUM") or None, headless=True,
        )
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.context = self.browser.new_context(
            offline=True, viewport={"width": 1280, "height": 900}, reduced_motion="reduce",
        )
        self.addCleanup(self.context.close)
        self.page = self.context.new_page()
        self.errors = []
        self.outbound = []
        self.local_failures = []
        self.page.on("pageerror", lambda exc: self.errors.append(str(exc)))
        self.page.on("request", self._record_request)
        self.page.on("requestfailed", lambda req: self.local_failures.append((req.url, req.failure)))
        self.page.add_init_script("window.__BOBBY_TEST_FIXTURES__ = true")
        self.page.goto(INDEX)

    def _record_request(self, request):
        if request.url.startswith(("http:", "https:", "ws:", "wss:")):
            self.outbound.append(request.url)

    def tearDown(self):
        self.assertEqual(self.errors, [], "The page raised a JavaScript error")
        self.assertEqual(self.outbound, [], "Local page attempted a network request")
        self.assertEqual(self.local_failures, [], "A required page resource was not loaded")

    def locator(self, selector):
        return self.page.locator(selector)

    def scout(self):
        self.locator("#sample-button").click()
        expect(self.locator("#result-panel")).to_be_hidden()
        expect(self.locator("#scout-button")).to_be_enabled()
        self.locator("#scout-button").click()
        expect(self.locator("#result-panel")).to_be_visible()

    def test_default_synthetic_case(self):
        expect(self.locator("#result-panel")).to_be_hidden()
        expect(self.locator("#scout-button")).to_be_disabled()
        expect(self.locator("#welcome-panel")).to_contain_text("No scout loaded")
        self.scout()
        expect(self.locator("#selection-meta")).to_contain_text("synthetic CT pistol rounds")
        expect(self.locator("#finding")).to_contain_text("2 A / 1 Mid / 2 B")
        expect(self.locator("#finding")).to_contain_text("2 of 4 sampled rounds")
        expect(self.locator("#evidence-note")).to_contain_text("3 classified")
        expect(self.locator("#evidence-note")).to_contain_text("1 unknown")
        expect(self.locator("#round-list button")).to_have_count(4)
        expect(self.locator("#round-list [aria-pressed=true]")).to_have_count(1)
        expect(self.locator("#viewer [data-bobby-player-id]")).to_have_count(5)
        expect(self.locator("#viewer [aria-current=step]")).to_have_attribute("data-bobby-moment", "m1-settled")
        expect(self.locator("#setup-utility")).to_contain_text("Rook")
        expect(self.locator("#setup-utility")).to_contain_text("1/2")

    def test_utility_stages_and_evidence_jumps(self):
        self.scout()
        expect(self.locator("#round-evidence")).to_have_js_property("open", False)
        self.locator("#round-evidence > summary").click()
        expect(self.locator("#round-evidence button:visible")).to_have_count(0)
        self.locator("#utility-panel > summary").click()
        table = self.locator("#utility-list table")
        expect(table.locator("thead th")).to_have_text(["Item / player", "Bought", "Carried", "Thrown"])
        utility = self.locator("#utility-list select")
        utility.select_option(label="Flashbang · Mink")
        flash = table.locator("tbody tr").filter(has_text="Flashbang")
        expect(flash.locator("td")).to_have_text(["Yes", "Yes", "No"])
        utility.select_option(label="Smoke · Rook")
        old_url = self.page.url
        pin = self.locator("#utility-list [data-moment-id=m1-utility]").first
        pin.click()
        expect(self.locator("#viewer .bobby-viewer")).to_have_attribute("data-bobby-selected", "m1-utility")
        expect(self.locator("#selected-round")).to_contain_text("Match 1")
        expect(self.locator("#viewer [data-bobby-tick]")).to_contain_text("111576")
        self.locator("#utility-list select").select_option(label="HE grenade · Sage")
        he = table.locator("tbody tr").filter(has_text="HE grenade")
        expect(he.locator("td")).to_have_text(["No", "Yes", "Yes"])
        expect(self.locator("#utility-list button:visible")).to_have_count(1)
        self.locator("#utility-list button").click()
        expect(self.locator("#viewer [data-bobby-tick]")).to_contain_text("111640")
        self.locator("#round-list [data-round-id=match-2-r13]").click()
        expect(self.locator("#selected-round")).to_contain_text("Round 13")
        expect(self.locator("#scout-heading")).to_be_visible()
        expect(self.locator("#round-evidence")).to_have_js_property("open", False)
        expect(self.locator("#utility-list [data-moment-id=m2-settled]")).to_be_hidden()
        self.locator("#round-evidence > summary").click()
        self.locator("#utility-panel > summary").click()
        expect(self.locator("#utility-list [data-moment-id=m2-settled]")).to_be_visible()
        expect(self.locator("#viewer [aria-current=step]")).to_have_attribute("data-bobby-moment", "m2-settled")
        self.assertEqual(self.page.url, old_url, "A jump opened a different document or route")
        self.assertEqual(len(self.context.pages), 1, "A jump opened a different browser tab")

    def test_unknown_has_partial_positions_but_not_fabricated_facts(self):
        self.scout()
        control = self.locator("#round-list [data-round-id=match-4-r13]")
        expect(control).to_contain_text("Unknown")
        control.click()
        expect(self.locator("#selected-round")).to_contain_text("Match 4")
        expect(self.locator("#round-evidence")).to_have_js_property("open", False)
        self.locator("#round-evidence > summary").click()
        self.locator("#utility-panel > summary").click()
        expect(self.locator("#round-summary")).to_contain_text("two CT tracks")
        expect(self.locator("#utility-list tbody td")).to_have_text(["Unknown", "Yes", "Unknown"])
        expect(self.locator("#viewer [data-bobby-player-id]")).to_have_count(2)
        expect(self.locator("#evidence-note")).to_contain_text("1 unknown")

    def test_team_library_groups_exact_bytes_only_and_never_scouts_files(self):
        self.scout()
        # These buffers are not DEM data. Same extension and length is not identity.
        files = [
            {"name": "capture.dem", "mimeType": "application/octet-stream", "buffer": b"abc"},
            {"name": "alias.dem", "mimeType": "application/octet-stream", "buffer": b"abc"},
            {"name": "other.dem", "mimeType": "application/octet-stream", "buffer": b"abd"},
        ]
        self.locator("#demo-files").set_input_files(files)
        expect(self.locator("#result-panel")).to_be_hidden()
        expect(self.locator("#scout-button")).to_be_disabled()
        expect(self.locator("#library-note")).to_contain_text("Real files can’t run Scout")
        expect(self.locator("#library-note")).to_contain_text("Different captures of the same match are not merged")
        if self.page.evaluate("Boolean(window.crypto?.subtle)"):
            expect(self.locator("#file-list li")).to_have_count(2)
            expect(self.locator("#file-list")).to_contain_text("2 identical copies")
        else:
            expect(self.locator("#file-list li")).to_have_count(3)
            expect(self.locator("#file-list")).to_contain_text("Not byte-checked")
        expect(self.locator("#file-list")).to_contain_text("alias.dem")
        expect(self.locator("#file-list")).to_contain_text("other.dem")
        self.scout()
        expect(self.locator("#file-list")).to_be_hidden()

    def test_mobile_layout_and_keyboard(self):
        self.page.set_viewport_size({"width": 375, "height": 812})
        self.page.keyboard.press("Tab")
        expect(self.locator("#scope-trigger")).to_be_focused()
        self.page.keyboard.press("Tab")
        expect(self.locator("#sample-button")).to_be_focused()
        self.page.keyboard.press("Enter")
        self.page.keyboard.press("Tab")
        expect(self.locator("#demo-files")).to_be_focused()
        self.page.keyboard.press("Tab")
        expect(self.locator("#demo-folder")).to_be_focused()
        self.page.keyboard.press("Tab")
        expect(self.locator("#scout-button")).to_be_focused()
        self.page.keyboard.press("Enter")
        expect(self.locator("#scout-heading")).to_be_focused()
        expect(self.locator("#replay-heading")).to_be_visible()
        self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), 376)
        svg = self.locator("#viewer .bobby-viewer__schematic")
        box = svg.bounding_box()
        self.assertIsNotNone(box)
        self.assertGreater(box["width"], 100)
        self.assertLessEqual(box["x"] + box["width"], 376)
        expect(self.locator("#viewer .bobby-viewer__map-tools button")).to_have_count(3)
        expect(self.locator("#viewer button:not(.bobby-viewer__map-tools button)")).to_have_count(0)
        expect(self.locator("#round-story button:visible")).to_have_count(0)
        scrub = self.locator("#viewer [data-bobby-scrub]")
        current = self.locator("#viewer [aria-current=step]")
        scrub.focus()
        self.page.keyboard.press("Home")
        expect(current).to_have_attribute("data-bobby-moment", "m1-freeze")
        self.page.keyboard.press("ArrowRight")
        expect(scrub).to_be_focused()
        expect(current).to_have_attribute("data-bobby-moment", "m1-cross")
        expect(self.locator("#selected-round")).to_contain_text(re.compile("cross", re.I))
        expect(scrub).to_have_attribute("aria-valuetext", re.compile("cross", re.I))
        self.page.keyboard.press("End")
        expect(scrub).to_be_focused()
        expect(current).to_have_attribute("data-bobby-moment", "m1-mid-utility")


if __name__ == "__main__":
    unittest.main(verbosity=2)
