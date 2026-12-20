"""Browser tests for the one-page dashboard and metadata-only folder picker.

Set BOBBY_TEST_CHROMIUM to a Chromium executable, with Playwright available.
Optionally set BOBBY_TEST_DASHBOARD_DEMO to one private local Dust II file with
both regulation pistols, plus BOBBY_TEST_SERVER_PYTHON if its native decoder
is installed in a different Python. No private data belongs in the repo.
"""

import os
from pathlib import Path
import re
import shutil
import tempfile
import unittest

from bobby.scout_server import DEMO_MAGIC
from radar_browser_checks import radar_blob
import test_scout_beta_http as previous
from test_scout_batch_http import ROOT, InjectedServer, fixture_round


CHROMIUM = os.environ.get("BOBBY_TEST_CHROMIUM")
DEMO = os.environ.get("BOBBY_TEST_DASHBOARD_DEMO")
# Instrument JS content access, not the browser/OS file chooser itself.
MONITOR = """() => {
  const log = window.__scoutTestReads = [];
  for (const [proto, keys] of [
    [Blob.prototype, ["arrayBuffer", "text", "stream", "slice", "bytes"]],
    [FileReader.prototype, ["readAsArrayBuffer", "readAsText", "readAsBinaryString", "readAsDataURL"]],
    [window.SubtleCrypto?.prototype, ["digest"]],
  ]) {
    for (const key of keys) {
      const original = proto?.[key];
      if (typeof original !== "function") continue;
      proto[key] = function (...args) {
        log.push(key);
        return original.apply(this, args);
      };
    }
  }
}"""


class DashboardHarness:
    def new_page(self, *, offline=False, width=375):
        from playwright.sync_api import expect, sync_playwright

        self.expect = expect
        driver = sync_playwright().start()
        self.addCleanup(driver.stop)
        browser = driver.chromium.launch(
            executable_path=CHROMIUM, headless=True,
            args=["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"],
        )
        self.addCleanup(browser.close)
        page = browser.new_page(offline=offline, viewport={"width": width, "height": 812},
                                reduced_motion="reduce")
        page.add_init_script("(" + MONITOR + ")();")
        self.requests = []
        self.errors = []
        # Observe only; intercepting File uploads via CDP can rebuffer them.
        page.on("request", lambda request: self.requests.append((request.method, request.url)))
        page.on("pageerror", lambda exc: self.errors.append(type(exc).__name__))
        return page

    def no_folder_reads_or_posts(self, page):
        self.assertEqual(page.evaluate("window.__scoutTestReads"), [],
                         "Folder listing or checkbox selection read or hashed demo bytes")
        self.assertFalse(any(method == "POST" for method, _ in self.requests),
                         "Choosing a folder or checking a file started parsing without confirmation")

    def assert_one_page(self, page, expected_url):
        self.assertEqual(page.url, expected_url, "A dashboard action changed the page route")
        self.assertEqual(len(page.context.pages), 1, "A dashboard action opened another page")
        self.assertEqual(self.errors, [], "A dashboard script error was raised")


@unittest.skipUnless(CHROMIUM, "set BOBBY_TEST_CHROMIUM for optional dashboard browser checks")
class DashboardBrowserTests(DashboardHarness, unittest.TestCase):
    def test_offline_first_run_and_sample_are_accessible_on_mobile(self):
        page = self.new_page(offline=True)
        expect = self.expect
        url = (ROOT / "web" / "index.html").as_uri()
        page.add_init_script("window.__BOBBY_TEST_FIXTURES__ = true")
        page.goto(url)
        expect(page.locator("#capabilities")).to_be_hidden()
        page.locator("#scope-trigger").click()
        expect(page.locator("#capabilities")).to_be_visible()
        expect(page.locator("#parser-status")).to_have_text("Offline preview")
        expect(page.locator("#capabilities")).to_contain_text(re.compile(r"sample", re.I))
        expect(page.locator("#capabilities")).to_contain_text(re.compile(r"folder|inventory", re.I))
        page.keyboard.press("Escape")
        expect(page.locator("#capabilities")).to_be_hidden()
        expect(page.locator("#scout-button")).to_be_disabled()
        expect(page.locator("#result-panel")).to_be_hidden()

        # Use keyboard to reach the visible sample action, instead of relying
        # on a specific tab index that would penalize a valid skip link.
        for _ in range(12):
            page.keyboard.press("Tab")
            if page.locator("#sample-button").evaluate("e => document.activeElement === e"):
                break
        expect(page.locator("#sample-button")).to_be_focused()
        page.keyboard.press("Enter")
        expect(page.locator("#scout-button")).to_be_enabled()
        page.locator("#scout-button").focus()
        page.keyboard.press("Enter")
        expect(page.locator("#source-pill")).to_have_text("Synthetic")
        expect(page.locator("#round-list button")).to_have_count(4)
        expect(page.locator("#evidence-note")).to_contain_text(re.compile(r"1 unknown"))
        expect(page.locator("#replay-panel")).to_be_visible()
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 376,
                             "Dashboard overflows at a 375px mobile viewport")
        self.assert_one_page(page, url)
        self.assertFalse(any(u.startswith(("http:", "https:")) for _, u in self.requests))

    def test_folder_is_metadata_only_searchable_and_caps_explicit_import_at_five(self):
        scratch = tempfile.TemporaryDirectory(prefix="bobby-fictional-folder-")
        self.addCleanup(scratch.cleanup)
        directory = Path(scratch.name) / "Synthetic folder"
        directory.mkdir()
        entries = [
            ("archive/same.dem", b"a"), ("clips/same.dem", b"b"), ("clips/third.dem", b"c"),
            ("one.dem", b"d"), ("two.dem", b"e"), ("last.dem", b"f"),
        ]
        for relative, body in entries:
            local = directory / relative
            local.parent.mkdir(parents=True, exist_ok=True)
            local.write_bytes(DEMO_MAGIC + body)
        (directory / "unrelated.txt").write_bytes(b"not a recording")

        decoded = []

        def fake_decoder(path, team):
            source = path.read_bytes()
            key = source[-1:]
            decoded.append(key)
            return [fixture_round(1, key=key.decode("ascii"))]

        app = InjectedServer(fake_decoder)
        self.addCleanup(app.stop)
        page = self.new_page()
        expect = self.expect
        url = app.origin + "/"
        page.add_init_script("window.__BOBBY_TEST_FIXTURES__ = true")
        page.goto(url)
        expect(page.locator("#parser-status")).to_have_text("Local parser ready")
        folder = page.locator("#demo-folder")
        self.assertTrue(folder.evaluate("e => !!e.labels?.length || !!e.getAttribute('aria-label')"),
                        "The folder file input must have an accessible label")
        folder.set_input_files(str(directory))
        expect(page.locator("#folder-inventory")).to_be_visible()
        expect(page.locator("#folder-selection-count")).to_contain_text(re.compile(r"\b0\b"))
        checks = page.locator("#folder-file-list input[type=checkbox]")
        expect(checks).to_have_count(6)
        expect(page.locator("#folder-file-list")).to_contain_text("archive/same.dem")
        expect(page.locator("#folder-file-list")).to_contain_text("clips/same.dem")
        expect(page.locator("#folder-file-list")).not_to_contain_text("unrelated.txt")
        expect(page.locator("#scout-button")).to_be_disabled()
        self.assertEqual(decoded, [])
        self.no_folder_reads_or_posts(page)

        search = page.locator("#folder-search")
        search.fill("third")
        expect(checks).to_have_count(1)
        checks.first.focus()
        page.keyboard.press("Space")
        expect(checks.first).to_be_checked()
        expect(page.locator("#folder-selection-count")).to_contain_text(re.compile(r"\b1\b"))
        search.fill("")
        expect(checks).to_have_count(6)
        expect(page.locator("#folder-file-list input:checked")).to_have_count(1)
        for _ in range(4):
            page.locator("#folder-file-list input:not(:checked):enabled").first.check()
        expect(page.locator("#folder-file-list input:checked")).to_have_count(5)
        expect(page.locator("#folder-file-list input:not(:checked)")).to_be_disabled()
        expect(page.locator("#folder-selection-count")).to_contain_text(re.compile(r"\b5\b"))
        expect(page.locator("#scout-button")).to_be_enabled()
        self.no_folder_reads_or_posts(page)

        page.locator("#scout-button").click()
        expect(page.locator("#source-pill")).to_have_text("Real demos")
        expect(page.locator("#batch-source-list li")).to_have_count(5)
        self.assertEqual(len(decoded), 5)
        self.assertEqual(len(set(decoded)), 5)
        self.assertIn(b"c", decoded, "Search-selected nested recording was dropped")
        self.assertEqual(sum(method == "POST" for method, _ in self.requests), 5)
        expect(page.locator("#batch-team")).to_be_visible()
        self.assert_one_page(page, url)
        self.assertTrue(all(u.startswith(app.origin + "/") for _, u in self.requests))

        expect(page.locator("#library-edit")).to_have_attribute("aria-expanded", "false")
        page.locator("#library-edit").click()
        page.locator("#sample-button").click()
        expect(page.locator("#folder-inventory")).to_be_hidden()
        page.locator("#scout-button").click()
        expect(page.locator("#source-pill")).to_have_text("Synthetic")
        self.assertEqual(len(decoded), 5)
        self.assert_one_page(page, url)
        page.reload()
        expect(page.locator("#parser-status")).to_have_text("Local parser ready")
        expect(page.locator("#folder-inventory")).to_be_hidden()
        expect(page.locator("#scout-button")).to_be_disabled()
        self.assertEqual(len(decoded), 5, "Reopening the dashboard reused prior folder permission")


@unittest.skipUnless(CHROMIUM and DEMO, "opt in with Chromium and a private local Dust II demo")
class RealDashboardBrowserTests(DashboardHarness, previous.BetaServerFixture, unittest.TestCase):
    def test_folder_and_file_modes_show_the_same_real_pistol_evidence(self):
        scratch = tempfile.TemporaryDirectory(prefix="bobby-verified-folder-")
        self.addCleanup(scratch.cleanup)
        source = Path(DEMO)
        staged = Path(scratch.name) / ("local-replay.dem.zst" if source.name.lower().endswith(".zst")
                                      else "local-replay.dem")
        try:
            os.link(source, staged)
        except OSError:
            shutil.copyfile(source, staged)
        page = self.new_page(width=1200)
        expect = self.expect
        url = self.origin + "/"
        page.add_init_script("window.__BOBBY_TEST_FIXTURES__ = true")
        page.goto(url)

        def collect():
            page.locator("#scout-button").click()
            expect(page.locator("#source-pill")).to_have_text("Real demo", timeout=120000)
            expect(page.locator("#round-list button")).to_have_count(2)
            values = []
            for index, number in enumerate((1, 13)):
                page.locator("#round-list button").nth(index).click()
                expect(page.locator("#selected-round")).to_contain_text(f"Round {number} ·")
                values.append(page.locator("#viewer [data-bobby-tick]").inner_text())
            self.assertTrue(all(re.fullmatch(r"Tick \d+", tick) for tick in values))
            self.assertNotEqual(values[0], values[1])
            return values

        page.locator("#demo-folder").set_input_files(scratch.name)
        page.locator("#folder-file-list input[type=checkbox]").check()
        expect(page.locator("#scout-button")).to_be_enabled()
        self.no_folder_reads_or_posts(page)
        by_folder = collect()
        page.locator("#demo-files").set_input_files(str(staged))
        expect(page.locator("#scout-button")).to_be_enabled(timeout=30000)
        by_file = collect()
        self.assertEqual(by_file, by_folder)
        self.assert_one_page(page, url)
        self.assertEqual(sum(method == "POST" for method, _ in self.requests), 2)
        origin = self.origin + "/"
        self.assertTrue(all(u.startswith(origin) or radar_blob(method, u, origin)
                            for method, u in self.requests), "A browser request left the app origin")
