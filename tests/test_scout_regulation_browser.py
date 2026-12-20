"""Chromium smoke for explicitly opening regulation without hiding uncertainty."""

import os
import re
import unittest
from radar_browser_checks import ensure_local_traffic

from bobby.scout_server import DEMO_MAGIC
from test_scout_batch_http import InjectedServer, fixture_round
from test_scout_regulation_http import regulation_rounds


CHROMIUM = os.environ.get("BOBBY_TEST_CHROMIUM")


@unittest.skipUnless(CHROMIUM, "set BOBBY_TEST_CHROMIUM for the local regulation flow")
class RegulationBrowserTests(unittest.TestCase):
    def test_scope_round_navigation_and_partial_coverage(self):
        from playwright.sync_api import expect, sync_playwright

        reads = []
        def decode(path, team, *, mode="pistols"):
            partial = path.read_bytes().endswith(b"partial")
            reads.append((mode, partial))
            if mode == "pistols":
                return [fixture_round(1), fixture_round(2, "T")]
            result = regulation_rounds(4 if partial else 19, complete=not partial)
            for row in result:
                rnd = row["round"]
                label = ("not_applicable" if rnd in (1,13) else "full" if rnd in (3,15)
                         else "unknown" if rnd == 4 else "strict_eco")
                row["economy"] = {"sampleTick": row["source"]["freezeEndTick"], "ruleset": "freeze-loadout-v1",
                    "sides": {side: {"side": side, "classification": label,
                           "displayLabel": label, "coverage": "incomplete" if label == "unknown" else "complete"}
                              for side in ("CT", "T")}}
            return result

        app = InjectedServer(decode)
        self.addCleanup(app.stop)

        with sync_playwright() as driver:
            browser = driver.chromium.launch(
                executable_path=CHROMIUM, headless=True,
                args=["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"],
            )
            try:
                page = browser.new_page(viewport={"width": 1220, "height": 850})
                errors = []
                requests = []
                page.on("pageerror", lambda exc: errors.append(type(exc).__name__))
                page.on("request", lambda req: requests.append((req.method, req.url, req.headers.get("x-bobby-scout-mode"))))
                page.goto(app.origin + "/")
                expect(page.locator("#parser-status")).to_have_text("Local parser ready")
                scope = page.locator("#scout-mode")
                confirm = page.locator("#scout-button")
                regulate = page.locator("#regulation-browser")
                page.locator("#demo-files").set_input_files({
                    "name": "complete-fixture.dem", "mimeType": "application/octet-stream",
                    "buffer": DEMO_MAGIC + b"fictional complete",
                })
                expect(scope).to_have_value("pistols")
                expect(confirm).to_be_enabled()
                self.assertEqual(reads, [])
                confirm.click()
                expect(page.locator("#source-pill")).to_have_text("Real demo")
                expect(regulate).to_be_hidden()
                expect(page.locator("#round-list button")).to_have_count(2)
                self.assertEqual(reads, [("pistols", False)])

                edit = page.locator("#library-edit")
                expect(edit).to_have_attribute("aria-expanded", "false")
                edit.click()
                scope.select_option("regulation")
                self.assertEqual(reads, [("pistols", False)], "Choosing a scope bypassed explicit confirm")
                confirm.click()
                expect(regulate).to_be_visible()
                expect(page.locator("#round-evidence")).not_to_have_attribute("open", "")
                selector = page.locator("#regulation-round")
                team = page.locator("#batch-team")
                team.select_option("Sample Team")

                def choose_number(number):
                    labels = selector.locator("option").all_text_contents()
                    match = [label for label in labels if re.search(
                        r"\b(?:R|round\s+)" + str(number) + r"\b", label, re.I)]
                    self.assertEqual(len(match), 1, f"Missing or duplicate actionable R{number}")
                    selector.select_option(label=match[0])
                    expect(page.locator("#selected-round")).to_contain_text(
                        re.compile(r"\bRound " + str(number) + r"\b"))

                choose_number(19)
                expect(page.locator("#round-story")).to_be_visible()
                has_r20 = any(re.search(r"\b(?:R|round\s+)20\b", label, re.I)
                              for label in selector.locator("option").all_text_contents())
                self.assertFalse(has_r20, "A 13–6 match was padded past R19")
                page.locator("#regulation-filters > summary").click()
                page.locator("#regulation-side").select_option("CT")
                choose_number(12)
                self.assertFalse(any(re.search(r"\b(?:R|round\s+)13\b", label, re.I)
                                     for label in selector.locator("option").all_text_contents()))
                page.locator("#regulation-economy").select_option("full")
                choose_number(3)
                candidates = [label for label in selector.locator("option").all_text_contents()
                              if re.search(r"\b(?:R|round\s+)\d+\b", label, re.I)]
                self.assertEqual(len(candidates), 1, "Side/loadout intersection blurred different cohorts")

                expect(edit).to_have_attribute("aria-expanded", "false")
                edit.click()
                page.locator("#demo-files").set_input_files({
                    "name": "partial-fixture.dem", "mimeType": "application/octet-stream",
                    "buffer": DEMO_MAGIC + b"fictional partial",
                })
                expect(confirm).to_be_enabled()
                scope.select_option("regulation")
                confirm.click()
                expect(regulate).to_be_visible()
                team.select_option("Sample Team")
                page.locator("#regulation-coverage summary").click()
                expect(page.locator("#regulation-coverage-list")).to_contain_text(
                    re.compile(r"unverified|coverage ended|not verified", re.I))
                choose_number(4)
                self.assertFalse(any(re.search(r"\b(?:R|round\s+)5\b", label, re.I)
                                     for label in selector.locator("option").all_text_contents()),
                                 "Unknown suffix appeared as playable source rounds")

                self.assertEqual(page.url, app.origin + "/")
                self.assertEqual(len(page.context.pages), 1)
                self.assertEqual(errors, [])
                posts = [mode for method, url, mode in requests if method == "POST" and url.endswith("/api/scout")]
                self.assertEqual(len(posts), 3)
                self.assertIn(posts[0], (None, "pistols"))
                self.assertEqual(posts[1:], ["regulation", "regulation"])
                self.assertEqual(reads, [("pistols", False), ("regulation", False), ("regulation", True)])
                ensure_local_traffic(self, [(method, url) for method, url, _ in requests], app.origin + "/")
            finally:
                browser.close()
