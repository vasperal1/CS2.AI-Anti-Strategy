"""Actual Chromium + local server, five fake files and injected decode evidence."""

import os
import unittest

from bobby.scout_server import DEMO_MAGIC
from test_scout_batch_http import InjectedServer, fixture_round


CHROMIUM = os.environ.get("BOBBY_TEST_CHROMIUM")


@unittest.skipUnless(CHROMIUM, "set BOBBY_TEST_CHROMIUM for optional browser integration")
class BatchBrowserTests(unittest.TestCase):
    def test_five_files_remain_one_team_and_replay_sources_are_selectable(self):
        from playwright.sync_api import expect, sync_playwright

        verified = {
            b"a": [fixture_round(1, key="a"), fixture_round(2, "T", key="a")],
            b"b": [fixture_round(1, "T", key="b"), fixture_round(2, key="b")],
            b"c": [fixture_round(1, known=False, key="c")],
        }
        first = verified[b"a"][0]
        first["source"]["localOverlay"] = {"map": "de_dust2", "height_coverage": "none"}
        first["moments"][0]["players"][0]["calloutEvidence"] = {
            "native": "MidDoors", "local_status": "overlap", "vertical_verified": False,
            "local_candidates": [{"name": "Custom A"}, {"name": "Custom B"}],
        }
        delivered = []

        def decode(path, team):
            self.assertIsNone(team, "Browser must choose the report team after decoding historical sides")
            key = path.read_bytes()[len(DEMO_MAGIC):]
            delivered.append(key)
            return verified[key]

        app = InjectedServer(decode)
        self.addCleanup(app.stop)

        def file(name, body):
            return {"name": name, "mimeType": "application/octet-stream", "buffer": body}

        recordings = [file("first.dem", DEMO_MAGIC + b"a"),
                      file("second.dem", DEMO_MAGIC + b"b"),
                      file("duplicate-first.dem", DEMO_MAGIC + b"a"),
                      file("unreadable.dem", b"not a demo"),
                      file("unknown.dem", DEMO_MAGIC + b"c")]
        with sync_playwright() as tools:
            browser = tools.chromium.launch(executable_path=CHROMIUM, headless=True,
                                            args=["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
            try:
                page = browser.new_page(viewport={"width": 1200, "height": 850})
                targets, failures = [], []
                page.on("request", lambda req: targets.append(req.url))
                page.on("pageerror", lambda exc: failures.append(type(exc).__name__))
                page.goto(app.origin + "/")
                picker = page.locator("#demo-files")
                scout = page.locator("#scout-button")
                expect(page.locator("#parser-status")).to_have_text("Local parser ready")
                picker.set_input_files(recordings + [file("sixth.dem", DEMO_MAGIC + b"a")])
                expect(page.locator("#library-note")).to_contain_text("between 1 and 5")
                expect(scout).to_be_disabled()
                picker.set_input_files(recordings)
                expect(scout).to_be_enabled()
                self.assertEqual(delivered, [], "Selecting files bypassed the confirmation")
                scout.click()
                expect(page.locator("#source-pill")).to_have_text("Real demos")
                expect(page.locator("#batch-source-list li")).to_have_count(5)
                expect(page.locator("#batch-source-list")).to_contain_text("Exact copy of first.dem")
                expect(page.locator("#batch-source-list")).to_contain_text("Could not parse")
                expect(page.locator("#batch-source-list")).to_contain_text("Half 2 unavailable")
                expect(page.locator("#batch-source-list")).to_contain_text("Possible match overlap")
                expect(page.locator("#finding")).to_contain_text("Choose a recorded team")
                expect(page.locator("#round-list button")).to_have_count(0)
                expect(page.locator("#replay-panel")).to_be_hidden()

                teams = page.locator("#batch-team")
                teams.select_option("Sample Team")
                review = page.locator("#library-edit")
                expect(review).to_have_attribute("aria-expanded", "false")
                page.locator("#library-summary").click()
                expect(page.locator("#import-popover")).to_be_visible()
                checks = page.locator("#batch-source-list input[type=checkbox]")
                expect(checks).to_have_count(3)
                expect(page.locator("#evidence-note")).to_contain_text("0 eligible")
                expect(page.locator("#round-list button")).to_have_count(0)
                for index in range(3):
                    checks.nth(index).check()
                page.keyboard.press("Escape")
                expect(page.locator("#import-popover")).to_be_hidden()
                expect(page.locator("#finding")).to_contain_text("2 A / 1 Mid / 2 B")
                expect(page.locator("#evidence-note")).to_contain_text("3 eligible source groups · 2 classified · 1 unknown")
                rounds = page.locator("#round-list button")
                expect(rounds).to_have_count(3)
                for source, rnd, tick in (("first.dem", 1, 110000), ("second.dem", 13, 125000),
                                          ("unknown.dem", 1, 120000)):
                    with self.subTest(source=source):
                        selected = rounds.filter(has_text=source)
                        expect(selected).to_have_count(1)
                        selected.click()
                        expect(page.locator("#selected-round")).to_contain_text(f"Round {rnd}")
                        expect(page.locator("#selected-round")).to_contain_text(source)
                        expect(page.locator("#viewer [data-bobby-tick]")).to_have_text(f"Tick {tick}")
                        if source == "first.dem":
                            expect(page.locator("#route-details")).to_have_js_property("open", False)
                            page.locator("#route-details > summary").click()
                            page.locator("#route-player").select_option(index=1)
                            expect(page.locator("#route-note")).to_contain_text("Native: MidDoors")
                            expect(page.locator("#route-note")).to_contain_text("Local overlay: Custom A / Custom B")
                            expect(page.locator("#route-note")).to_contain_text("height not verified")
                expect(rounds.filter(has_text="unknown.dem")).to_contain_text("Unknown")

                expect(page.locator("#route-details")).to_have_js_property("open", False)
                page.locator("#route-details > summary").click()
                page.locator("#route-team").select_option("T")
                expect(page.locator("#viewer [data-bobby-tick]")).to_have_text("Tick 120000")
                expect(teams).to_have_value("Sample Team")
                expect(page.locator("#evidence-note")).to_contain_text("3 eligible source groups · 2 classified · 1 unknown")
                teams.select_option("Sample Opponent")
                expect(page.locator("#round-list button")).to_have_count(2)
                expect(page.locator("#evidence-note")).to_contain_text("2 eligible source groups · 2 classified · 0 unknown")
                self.assertEqual(page.url, app.origin + "/")
                self.assertEqual(len(page.context.pages), 1)
                self.assertEqual(failures, [])
                self.assertTrue(all(url.startswith(app.origin + "/") for url in targets))
                if page.evaluate("Boolean(window.crypto?.subtle)"):
                    self.assertEqual(delivered, [b"a", b"b", b"c"], "Exact same bytes were decoded twice")
                else:
                    self.assertEqual(delivered, [b"a", b"b", b"a", b"c"])
            finally:
                browser.close()
