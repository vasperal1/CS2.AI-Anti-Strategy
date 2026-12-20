"""Synthetic positive-only opening-kill/hit checks against the actual local UI."""

from hashlib import sha256
import os
import unittest

from bobby.scout_entry import bind_entry
from bobby.scout_server import DEMO_MAGIC
import test_scout_entry as native
from test_scout_regulation_http import regulation_rounds
import test_scout_opening_coverage_browser as coverage


def fake_capture(key):
    rows = regulation_rounds(8, key=key)
    row = rows[-1]
    digest = sha256(DEMO_MAGIC + key.encode("ascii")).hexdigest()
    report, events, indexed = native.fixture()
    row["id"] = report["id"] = digest + ":r8"
    row["source"].update(clockCheck="same_rate", demoSha256=digest)
    report["source"].update(row["source"])
    start = row["source"]["freezeEndTick"]
    first, later = start + 720, start + 799
    for cells in events.values():
        for event in cells:
            event["tick"] = first if event["tick"] == 7200 else later
    positions = {}
    for offset, old in enumerate((7200, 7279)):
        tick = [first, later][offset]
        positions[tick] = {pid: {**actor, "tick": tick} for pid, actor in indexed[old].items()}
    plan = native.plan(report, events, stream_sha=digest, captured_sha=digest)
    row["contacts"] = report["contacts"]
    row["roster"] = report["roster"]
    for actor in row["roster"]:
        actor["team"] = "Sample Team" if actor["side"] == "CT" else "Sample Opponent"
    for moment in row["moments"]:
        moment["players"] = []
    for tick, label in [(first, "First opposing kill"), (later, "Opening follow-up")]:
        row["moments"].insert(-1, {"id": f"tick-{tick}", "tick": tick, "label": label,
                                    "time": f"+{(tick - start)/64} s", "players": []})
    report["moments"] = row["moments"]
    row["entryFollowup"] = bind_entry(report, plan, positions, None)
    assert row["entryFollowup"]
    if key == "b":
        row["entryFollowup"]["response"]["receipt"]["healthRemaining"] = 0
    elif key == "c":
        row["contacts"]["firstKill"].append(dict(row["contacts"]["firstKill"][0]))
    return rows


@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"), "set BOBBY_TEST_CHROMIUM for opening hit links")
class OpeningHitBrowserTests(unittest.TestCase):
    open_page = coverage.OpeningCoverageBrowserTests.open_page
    submit = coverage.OpeningCoverageBrowserTests.submit
    assert_local_and_quiet = coverage.OpeningCoverageBrowserTests.assert_local_and_quiet

    def test_hit_requires_scoped_positive_evidence_and_uses_two_distinct_replay_pins(self):
        page = self.open_page({key: (lambda _mode, k=key: fake_capture(k)) for key in "abc"}, mobile=True)
        page.set_viewport_size({"width": 320, "height": 680})
        self.submit(page, "abc", scope="regulation")
        before = len(self.requests)
        loc = page.locator
        details = loc("#opening-hit")
        picker = loc("#regulation-round")
        pick = lambda ordinal: picker.select_option(f"recording-{ordinal}-r8")
        tick = loc("#viewer [data-bobby-tick]")
        back = loc("#replay-back-evidence")
        pick(1)
        self.expect(details).to_be_hidden()  # the opener's team is not the victim's team
        loc("#regulation-side").select_option("T")
        self.expect(details).to_be_visible()
        self.expect(details).to_have_js_property("open", False)
        self.expect(loc("#trade-story")).to_be_hidden()
        self.expect(loc("#setup-snapshot-details")).to_be_hidden()
        details.locator("summary").click()
        self.expect(details).to_contain_text("27 damage 1.23 s later")
        self.expect(details).to_contain_text("73 HP left")
        self.assertNotIn("Synthetic", details.inner_text())
        self.assertNotIn("trade", details.inner_text().lower())
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 320)
        for which, time in (("initial", 21020), ("response", 21099)):
            btn = details.locator(f"[data-hit-endpoint='{which}']")
            self.expect(btn).to_have_attribute("data-moment-id", f"tick-{time}")
            self.assertGreaterEqual(btn.bounding_box()["height"], 44)
            btn.focus()
            page.keyboard.press("Enter")
            self.expect(tick).to_have_text(f"Tick {time}")
            self.expect(loc("#replay-heading")).to_be_focused()
            back.click()
            self.expect(btn).to_be_focused()
            self.expect(tick).to_have_text(f"Tick {time}")
        previous = details.locator("[data-hit-endpoint='initial']").element_handle()
        details.locator("summary").click()
        previous.evaluate("e => e.click()")
        self.expect(tick).to_have_text("Tick 21099")
        loc("#route-details > summary").click()
        player = loc("#route-player")
        player.select_option(index=1)
        self.expect(details).to_be_hidden()
        self.expect(details.locator("button")).to_have_count(0)
        chosen = player.input_value()
        previous.evaluate("e => e.click()")
        self.expect(player).to_have_value(chosen)
        self.expect(tick).to_have_text("Tick 21099")
        player.select_option("")
        self.expect(details).to_be_visible()
        for ordinal in (2, 3):
            pick(ordinal)  # same round and tick numbers, invalid hit or ambiguous first kill
            self.expect(details).to_be_hidden()
            self.expect(details.locator("button")).to_have_count(0)
            previous.evaluate("e => e.click()")
            self.expect(tick).to_have_text("Tick 20300")
        pick(1)
        self.expect(details).to_be_visible()
        self.expect(details).to_have_js_property("open", False)
        details.locator("summary").click()
        previous.evaluate("e => e.click()")
        self.expect(tick).to_have_text("Tick 20300")
        self.expect(back).to_be_hidden()
        self.assert_local_and_quiet(page, before)
