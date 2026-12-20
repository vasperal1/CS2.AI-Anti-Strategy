"""Flash-effect UI through the private local importer, using only fictional rows."""

from copy import deepcopy
import os
import re
import unittest
from radar_browser_checks import ensure_local_traffic, ensure_no_new_api_activity

from bobby.scout_server import DEMO_MAGIC
from test_scout_batch_http import InjectedServer, fixture_round


CHROMIUM = os.environ.get("BOBBY_TEST_CHROMIUM")
CHECKED = "native_effects_not_guaranteed_complete"


def add_moment(round_, tick, label, *, id_=None):
    moment = {"id": id_ or f"tick-{tick}", "tick": tick, "label": label, "time": "0:08",
              "players": deepcopy(round_["moments"][0]["players"])}
    round_["moments"].append(moment)
    round_["moments"].sort(key=lambda m: m["tick"])
    return moment


def impact(reference, tick, **updates):
    result = {
        "effectRef": f"flash-effect-{reference}", "detonationTick": tick, "moment": f"tick-{tick}",
        "coverage": CHECKED, "status": "observed", "reason": None,
        "confirmedCounts": {"enemy": 4, "teammate": 1, "self": 1},
        "reportedDurationsSeconds": {"enemy": [3.4855, 3.5556, 3.9019, 4.1182],
                                     "teammate": [0.6278], "self": [0.5544]},
    }
    return {**result, **updates}


def mock_round(half, *, valid):
    row = fixture_round(half, "CT" if half == 1 else "T")
    ct = next(player for player in row["roster"] if player["side"] == "CT")
    base = row["source"]["snapshotTick"]
    release, effect = base + 64, base + 192
    add_moment(row, release, "Recorded flash release")
    row["source"].update(mapName="de_dust2", tickRate=64, openingEndTick=base + 500)
    utility = {
        "item": "Flashbang", "player": ct["label"], "player_id": ct["id"], "side": "CT",
        "bought": None, "carried": True, "thrown": True, "detonated": True,
        "purchaseTick": None, "carryTick": None, "throwTick": release, "detonationTick": effect,
        "evidenceMoments": {"throwTick": f"tick-{release}", "detonationTick": f"tick-{effect}"},
        "evidence": {"effect": []}, "flashImpacts": [],
    }

    def add(reference, tick, *, source="flashbang_detonate", pin=True, **changes):
        utility["evidence"]["effect"].append({"source": source, "tick": tick})
        if pin:
            add_moment(row, tick, "Recorded flash effect" if tick == effect else "Evidence fixture")
        utility["flashImpacts"].append(impact(reference, tick, **changes))

    if valid:
        add(1, effect)
        add(2, effect + 24, pin=False, moment=None, status="unknown", reason="native_blind_events_unavailable",
            confirmedCounts={"enemy": None, "teammate": None, "self": None},
            reportedDurationsSeconds={"enemy": [], "teammate": [], "self": []})
        # Two attested detonations can share one replay tick. The legacy
        # effect list must have two rows; both use the same exact moment.
        add(3, effect + 40)
        add(4, effect + 40, pin=False)
    else:
        # Utility detonation may be confirmed even where subject impact isn't.
        add(1, effect, reportedDurationsSeconds={"enemy": [3.2], "teammate": [0.4], "self": [0.2]})
        add(2, effect + 16)
        utility["flashImpacts"].append(deepcopy(utility["flashImpacts"][-1]))  # Duplicate effectRef
        add(3, effect + 32, moment=f"tick-{release}")                            # Stale hit-to-release link
        add(4, base + 600)                                                       # Outside opening window
        add(5, effect + 48, source="smokegrenade_detonate")                       # Wrong native stage
        add(6, effect + 64, pin=False)                                           # Missing replay sample
        add(7, effect + 80)
        add_moment(row, effect + 80, "Wrong duplicate replay sample", id_="duplicate-replay")
        add(8, effect + 96, confirmedCounts={"enemy": 0, "teammate": 0, "self": 0},
            reportedDurationsSeconds={"enemy": [], "teammate": [], "self": []})   # Not a verified miss
        add(9, effect + 112)
        utility["flashImpacts"].append(impact(10, effect + 112))                  # Two refs cannot reuse one native row

    row["utility"] = [utility]
    for team in row["teamOptions"]:
        team["utility"] = [utility] if team["side"] == "CT" else []
    return row


@unittest.skipUnless(CHROMIUM, "set BOBBY_TEST_CHROMIUM for local flash-effect browser QA")
class FlashUiBrowserTests(unittest.TestCase):
    def test_flash_effect_seeks_the_native_effect_not_release_and_invalid_rows_do_not_claim(self):
        from playwright.sync_api import expect, sync_playwright

        first, invalid = mock_round(1, valid=True), mock_round(2, valid=False)
        decoded = []

        def decode(path, team):
            self.assertIsNone(team)
            decoded.append(path.read_bytes())
            return [first, invalid]

        server = InjectedServer(decode)
        self.addCleanup(server.stop)
        pw = sync_playwright().start()
        self.addCleanup(pw.stop)
        browser = pw.chromium.launch(executable_path=CHROMIUM, headless=True,
                                     args=["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
        self.addCleanup(browser.close)
        page = browser.new_page(viewport={"width": 390, "height": 840}, reduced_motion="reduce")
        requests, errors = [], []
        page.on("request", lambda req: requests.append((req.method, req.url)))
        page.on("pageerror", lambda err: errors.append(type(err).__name__))
        page.goto(server.origin + "/")
        expect(page.locator("#parser-status")).to_have_text("Local parser ready")
        confirm = page.locator("#scout-button")
        raw = DEMO_MAGIC + b"fictional flash effect"
        page.locator("#demo-files").set_input_files({
            "name": "local-flash-sample.dem", "mimeType": "application/octet-stream", "buffer": raw,
        })
        expect(confirm).to_be_enabled()
        self.assertEqual(decoded, [])
        confirm.click()
        expect(page.locator("#source-pill")).to_have_text("Real demo")
        self.assertEqual(decoded, [raw])
        after = len(requests)

        story = page.locator("#round-story")
        expect(story).to_be_visible()
        expect(story).not_to_contain_text("Opening utility")
        summary = page.locator("#utility-timing-note")
        expect(summary).to_contain_text("Release:")
        expect(summary).to_contain_text("First recorded effect:")
        expect(summary).to_be_hidden()
        expect(story).not_to_contain_text("Recorded blind")
        expect(story).not_to_contain_text("Flash impact not established")
        prior_story = story.inner_text()
        evidence = page.locator("#round-evidence")
        expect(evidence).to_have_js_property("open", False)
        impact_rows = page.locator(".utility-flash-impact")
        expect(impact_rows).to_be_hidden()
        evidence.locator(":scope > summary").click()

        expect(evidence.locator("button:visible")).to_have_count(0)
        page.locator("#utility-panel > summary").click()
        expect(impact_rows).to_have_count(1)
        expect(impact_rows).to_be_visible()
        expect(summary).to_be_visible()
        expect(impact_rows.locator("select option")).to_have_count(4)
        expect(impact_rows).to_contain_text("Recorded blind: 4 opponents, 1 teammate, self")
        expect(impact_rows).to_contain_text("Opponents: 3.49–4.12 s recorded.")
        release = first["utility"][0]["throwTick"]
        effect = first["utility"][0]["detonationTick"]
        jumps = impact_rows.locator("[data-flash-impact-tick]")
        expect(jumps).to_have_count(1)
        expect(evidence.locator("button:visible")).to_have_count(2)
        jump = impact_rows.locator(f'[data-flash-impact-tick="{effect}"]')
        expect(jump).to_have_count(1)
        expect(jump).to_have_attribute("data-flash-impact-tick", str(effect))
        expect(jump).to_have_accessible_name(re.compile(r"Recorded blind.*tick " + str(effect), re.I))
        tick = page.locator("#viewer [data-bobby-tick]")
        page.locator("#utility-list").get_by_role("button", name="See throw", exact=True).click()
        expect(tick).to_have_text(f"Tick {release}")
        jump.focus()
        page.keyboard.press("Enter")
        expect(tick).to_have_text(f"Tick {effect}")
        expect(page.locator("#viewer [aria-current=step]")).to_have_attribute("data-bobby-moment", f"tick-{effect}")
        expect(page.locator("#replay-heading")).to_be_focused()
        self.assertEqual(story.inner_text(), prior_story)
        expect(page.locator("#selected-round")).to_contain_text(re.compile(r"Round 1\b"))

        page.locator("#round-list").get_by_role("button", name=re.compile(r"\bR13\b")).click(timeout=5000)
        expect(page.locator("#selected-round")).to_contain_text(re.compile(r"Round 13\b"))
        expect(evidence).to_have_js_property("open", False)
        evidence.locator(":scope > summary").click()
        page.locator("#utility-panel > summary").click()
        expect(impact_rows.locator("select option")).to_have_count(2)
        expect(impact_rows.locator(".evidence-example")).to_contain_text("Flash impact not established")
        expect(impact_rows.locator("[data-flash-impact-tick]")).to_have_count(0)
        expect(impact_rows).not_to_contain_text(re.compile(r"miss|recorded blind|0 opponents|0 teammates", re.I))
        expect(page.locator("#utility-list").get_by_role("button", name="See detonation", exact=True)).to_be_visible()
        impact_rows.locator("select").select_option(index=1)
        expect(impact_rows.locator(".evidence-example")).to_contain_text("Flash impact not established")
        expect(impact_rows.locator("[data-flash-impact-tick]")).to_have_count(0)
        expect(story).not_to_contain_text("Flash impact not established")

        page.locator("#route-details > summary").click()
        page.locator("#route-team").select_option("T")
        expect(impact_rows).to_have_count(0)
        expect(page.locator("#utility-list")).to_contain_text("No utility evidence")
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 391)
        ensure_no_new_api_activity(self, requests, server.origin + "/", after)
        ensure_local_traffic(self, requests, server.origin + "/")
        self.assertEqual(page.url, server.origin + "/")
        self.assertEqual(len(page.context.pages), 1)
        self.assertEqual(errors, [])
