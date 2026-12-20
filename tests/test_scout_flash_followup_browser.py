"""Local, synthetic flash damage review: exact native pins, side and capture safety."""

from hashlib import sha256
import os
import unittest

from bobby.scout_flash_followup import bind_flash_followup
from bobby.scout_server import DEMO_MAGIC
import test_scout_flash_followup as native
import test_scout_opening_coverage_browser as coverage
from test_scout_regulation_http import regulation_rounds


def fake_capture(key):
    rows = regulation_rounds(8, key=key)
    row = rows[-1]
    digest = sha256(DEMO_MAGIC + key.encode("ascii")).hexdigest()
    report, events, indexed = native.fixture()
    # Same detonation, two different recipients hit by different actors.
    events["player_blind"].append(native.blind(target="8", duration=0.02))
    events["player_hurt"].append(native.hit(tick=551, actor="2", target="8", weapon="famas",
                                           damage=15, remaining=85))
    events["weapon_fire"].append(native.shot(events["player_hurt"][-1]))
    indexed[551] = indexed[560]
    row["id"] = report["id"] = digest + ":r8"
    row["source"].update(clockCheck="same_rate", demoSha256=digest, liveMatchStartTick=10)
    report["source"].update(row["source"])
    start = row["source"]["freezeEndTick"]
    positions = {}
    for cells in events.values():
        for event in cells:
            event["tick"] += start - 500
        cells.sort(key=lambda e: e["tick"])
    for old, players in indexed.items():
        tick = old + start - 500
        positions[tick] = {pid: {**actor, "tick": tick} for pid, actor in players.items()}
    row["roster"] = report["roster"]
    for actor in row["roster"]:
        actor["team"] = "Sample Team" if actor["side"] == "CT" else "Sample Opponent"
    for moment in row["moments"]:
        moment["players"] = []
    for tick in sorted(positions):
        row["moments"].insert(-1, {"id": f"tick-{tick}", "tick": tick, "label": "Recorded event",
                                    "time": f"+{(tick-start)/64} s", "players": []})
    report["moments"] = row["moments"]
    plan = native.plan(report, events, event_sha=digest, death_sha=digest)
    packet = bind_flash_followup(report, plan, positions)
    assert packet and len(packet["evidence"]) == 2
    row["flashFollowupEvidence"] = packet
    if key == "b":
        packet["evidence"][0]["hit"]["victimId"] = "9"
    elif key == "c":
        row["moments"] = [m for m in row["moments"] if m["tick"] != start + 50]
    return rows


@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"), "set BOBBY_TEST_CHROMIUM for flash timing")
class FlashFollowupBrowserTests(unittest.TestCase):
    open_page = coverage.OpeningCoverageBrowserTests.open_page
    submit = coverage.OpeningCoverageBrowserTests.submit
    assert_local_and_quiet = coverage.OpeningCoverageBrowserTests.assert_local_and_quiet

    def test_multi_recipient_exact_pins_without_cross_capture_or_actor_leaks(self):
        page = self.open_page({k: (lambda _mode, k=k: fake_capture(k)) for k in "abc"}, mobile=True)
        page.set_viewport_size({"width": 320, "height": 680})
        self.submit(page, "abc", scope="regulation")
        before = len(self.requests)
        loc = page.locator
        panel = loc("#flash-window")
        picker = loc("#regulation-round")
        pick = lambda n: picker.select_option(f"recording-{n}-r8")
        tick = loc("#viewer [data-bobby-tick]")
        back = loc("#replay-back-evidence")
        pick(1)
        self.expect(panel).to_be_visible()
        self.expect(panel).to_have_js_property("open", False)
        panel.locator("summary").click()
        self.expect(panel.locator("option")).to_have_count(2)
        self.expect(panel).to_contain_text("The thrower dealt 15 damage")
        self.expect(panel).to_contain_text("1 tick after detonation, before the reported window ended.")
        self.assertNotIn("0.02 s after detonation", panel.inner_text())
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 320)
        for i, hit in enumerate((20351, 20360)):
            if i:
                old = panel.locator("[data-flash-endpoint=flash]").element_handle()
                panel.locator("select").select_option(index=i)
                self.expect(panel).to_contain_text("A teammate dealt 22 damage")
                self.expect(panel).to_contain_text("0.16 s after detonation · 2 s recorded window.")
                old.evaluate("e => e.click()")
                self.expect(tick).to_have_text("Tick 20351")
            self.assertNotRegex(panel.inner_html(), r"Synthetic|victimId|attackerId|player_blind|player_hurt|sha256|assist|waste")
            self.expect(panel).to_contain_text("Timing alone doesn’t show what the opponent could see.")
            for endpoint, t in (("flash", 20350), ("hit", hit)):
                button = panel.locator(f"[data-flash-endpoint={endpoint}]")
                self.expect(button).to_have_attribute("data-moment-id", f"tick-{t}")
                self.assertGreaterEqual(button.bounding_box()["height"], 44)
                button.focus()
                page.keyboard.press("Enter")
                self.expect(tick).to_have_text(f"Tick {t}")
                self.expect(loc("#replay-heading")).to_be_focused()
                back.click()
                self.expect(button).to_be_focused()
                self.expect(tick).to_have_text(f"Tick {t}")
        previous = panel.locator("[data-flash-endpoint=flash]").element_handle()
        panel.locator("summary").click()
        previous.evaluate("e => e.click()")
        self.expect(tick).to_have_text("Tick 20360")
        loc("#route-details > summary").click()
        player = loc("#route-player")
        player.select_option(index=1)
        chosen = player.input_value()
        self.expect(panel).to_be_hidden()
        self.expect(panel.locator("button")).to_have_count(0)
        previous.evaluate("e => e.click()")
        self.expect(player).to_have_value(chosen)
        self.expect(tick).to_have_text("Tick 20360")
        player.select_option("")
        self.expect(panel).to_be_visible()
        loc("#regulation-side").select_option("T")
        self.expect(panel).to_be_hidden()
        loc("#regulation-side").select_option("CT")
        pick(1)
        self.expect(panel).to_be_visible()
        for ordinal in (2, 3):  # same ticks; inconsistent receiver or missing detonation
            pick(ordinal)
            self.expect(panel).to_be_hidden()
            self.expect(panel.locator("button")).to_have_count(0)
            previous.evaluate("e => e.click()")
            self.expect(tick).to_have_text("Tick 20300")
        pick(1)
        self.expect(panel).to_be_visible()
        self.expect(panel).to_have_js_property("open", False)
        panel.locator("summary").click()
        previous.evaluate("e => e.click()")
        self.expect(tick).to_have_text("Tick 20300")
        self.expect(back).to_be_hidden()
        self.assert_local_and_quiet(page, before)
