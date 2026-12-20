"""Exact opening samples in Chromium, using only synthetic loopback imports."""

from hashlib import sha256
import os
import unittest

from bobby.scout_server import DEMO_MAGIC
from test_scout_first_kill_browser import recording
import test_scout_opening_coverage_browser as coverage


def paired_rows(key, mode):
    if mode == "pistols":
        return [coverage.with_snapshots(coverage.fixture_round(1))]
    map_key = "de_mirage" if key == "c" else "de_dust2"
    digest = sha256(DEMO_MAGIC + key.encode("ascii")).hexdigest()
    rows = recording(key, 2, map_id=map_key)
    for row in rows:
        coverage.with_snapshots(row)
        row["id"] = digest + ":r" + str(row["round"])
        row["source"].update(demoSha256=digest, clockCheck="same_rate")
        for moment in row["moments"]:
            later = moment["tick"] == row["source"]["freezeEndTick"] + 640
            for point in moment["players"]:
                point["world"] = {"x": 230 if later else 100, "y": 400, "z": 5}
        if row["round"] == 2:
            # A missing actor is not a casualty or a positive pairing.
            row["moments"][-2]["players"].pop()
    return rows


@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"), "set BOBBY_TEST_CHROMIUM for replay comparisons")
class PairedSamplesBrowserTests(unittest.TestCase):
    open_page = coverage.OpeningCoverageBrowserTests.open_page
    submit = coverage.OpeningCoverageBrowserTests.submit
    assert_local_and_quiet = coverage.OpeningCoverageBrowserTests.assert_local_and_quiet

    def test_scoped_comparison_exact_seek_and_no_stale_cross_capture_action(self):
        page = self.open_page({key: (lambda mode, k=key: paired_rows(k, mode)) for key in "abc"}, mobile=True)
        page.set_viewport_size({"width": 320, "height": 680})
        self.submit(page, "abc", scope="regulation")
        loc = page.locator
        before = len(self.requests)
        box = loc("#opening-comparison")
        details = loc("#setup-snapshot-details")
        title = loc("#setup-snapshot-title")
        picker = loc("#regulation-round")
        self.expect(details).to_be_hidden()
        loc("#batch-map").select_option("de_dust2")
        self.expect(title).to_have_text("Positions at +10 s")  # CT has a partial census
        loc("#regulation-side").select_option("T")
        self.expect(title).to_have_text("Compare +5 s and +10 s")
        self.expect(details).to_have_js_property("open", False)
        title.click()
        self.expect(box.locator("tbody th")).to_have_text("5 players")
        self.expect(box.locator("tbody td")).to_have_text(["Mid Doors", "B Doors"])
        self.expect(loc("#setup-snapshot-jump")).to_be_hidden()
        self.expect(loc("#round-story")).to_contain_text("5 Mid Doors")
        self.expect(loc("#round-story")).not_to_contain_text("5 B Doors")
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 320)
        self.assertNotIn("actor-", box.inner_text())
        self.assertNotIn("Sample", box.inner_text())
        back = loc("#replay-back-evidence")
        tick = loc("#viewer [data-bobby-tick]")
        ten = box.locator("[data-opening-seconds='10']")
        five = box.locator("[data-opening-seconds='5']")
        for seconds, button, expected in [(10, ten, 6940), (5, five, 6620)]:
            self.expect(button).to_have_attribute("data-moment-id", f"tick-{expected}")
            self.assertGreaterEqual(button.bounding_box()["height"], 44)
            button.focus()
            page.keyboard.press("Enter")
            self.expect(tick).to_have_text(f"Tick {expected}")
            self.expect(loc("#viewer [aria-current=step]")).to_have_attribute("data-bobby-moment", f"tick-{expected}")
            self.expect(loc("#replay-heading")).to_be_focused()
            back.click()
            self.expect(button).to_be_focused()
            self.expect(tick).to_have_text(f"Tick {expected}")

        title.click()
        ten.evaluate("el => el.click()")
        self.expect(tick).to_have_text("Tick 6620")
        self.expect(back).to_be_hidden()
        title.click()
        saved = ten.element_handle()
        picker.select_option("recording-2-r1")  # both demos have the same numbered ticks
        self.expect(details).to_have_js_property("open", False)
        self.expect(box).to_be_hidden()
        title.click()
        self.expect(box).to_be_visible()
        saved.evaluate("el => el.click()")
        self.expect(tick).to_have_text("Tick 6620")
        self.expect(back).to_be_hidden()
        self.expect(loc("#selected-round")).to_contain_text("recording-b.dem")
        ten.click()
        self.expect(tick).to_have_text("Tick 6940")
        title.click()
        back.click()
        self.expect(picker).to_be_focused()
        self.expect(tick).to_have_text("Tick 6940")
        title.click()
        picker.select_option("recording-2-r2")
        self.expect(box).to_be_hidden()
        self.expect(title).to_have_text("Positions at +10 s")
        self.assert_local_and_quiet(page, before)

    def test_single_player_wrong_team_new_map_and_pistol_reset(self):
        page = self.open_page({key: (lambda mode, k=key: paired_rows(k, mode)) for key in "ac"})
        loc = page.locator
        self.submit(page, "ac", scope="regulation")
        start = len(self.requests)
        loc("#batch-map").select_option("de_dust2")
        loc("#batch-team").select_option("Sample Opponent")
        loc("#setup-snapshot-title").click()
        box = loc("#opening-comparison")
        self.expect(box).to_be_visible()
        old = box.locator("[data-opening-seconds='10']").element_handle()
        loc("#route-details > summary").click()
        player = loc("#route-player")
        player.select_option(index=1)
        identity = player.input_value()
        self.assertTrue(identity)
        self.expect(box).to_be_hidden()
        self.expect(loc("#setup-snapshot-jump")).to_be_visible()
        old.evaluate("el => el.click()")
        self.expect(player).to_have_value(identity)
        self.expect(loc("#viewer [data-bobby-tick]")).to_have_text("Tick 6620")
        player.select_option("")
        self.expect(box).to_be_visible()
        loc("#batch-team").select_option("Sample Team")
        loc("#route-details > summary").click()
        loc("#route-team").select_option("T")  # now looking at the other team
        self.expect(box).to_be_hidden()
        loc("#setup-snapshot-title").click()
        self.expect(loc("#setup-snapshot-jump")).to_be_visible()
        loc("#batch-team").select_option("Sample Opponent")
        self.expect(box).to_be_hidden()
        loc("#setup-snapshot-title").click()
        self.expect(box).to_be_visible()
        loc("#batch-map").select_option("de_mirage")
        self.expect(loc("#batch-team")).to_have_value("")
        self.expect(box).to_be_hidden()
        loc("#route-details > summary").click()
        loc("#route-team").select_option("T")
        loc("#setup-snapshot-title").click()
        self.expect(box).to_be_visible()
        old.evaluate("el => el.click()")
        self.expect(loc("#viewer [data-bobby-tick]")).to_have_text("Tick 6620")
        self.assert_local_and_quiet(page, start)
        self.submit(page, "a", scope="pistols")
        self.expect(box).to_be_hidden()
        self.expect(box.locator("button")).to_have_count(0)
        self.expect(loc("#setup-snapshot-title")).to_have_text("Positions at +10 s")
        self.assertEqual(self.errors, [])
