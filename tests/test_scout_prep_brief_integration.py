"""Independent local browser coverage for Bobby’s explicit prep-brief copy action.

All inputs and clipboard surfaces below are fake. The real clipboard is never
read or written. Set BOBBY_TEST_CHROMIUM to opt in.
"""

import os
import re
import unittest
import unicodedata
from radar_browser_checks import ensure_no_new_api_activity

from bobby.scout_server import DEMO_MAGIC
from test_scout_batch_http import InjectedServer, fixture_round
from test_scout_regulation_http import regulation_rounds


CHROMIUM = os.environ.get("BOBBY_TEST_CHROMIUM")
TEAM = "Local QA\u202e Team"
POSITION_LABELS = {
    "a": ("A Long", "A Long", "CT Mid", "Mid Doors", "Mid Doors"),
    "b": ("A Long", "A Long", "A Long", "Mid Doors", "Mid Doors"),
    "c": ("B Doors", "B Doors", "B Doors", "CT Mid", "CT Mid"),
}
URI = "https://private.invalid/replay"
LOCAL_PATH = "/tmp/example/demo.dem"
STEAM_ID = "76561198" + "012345678"
TOKEN = "f0" * 32


def make_round(key, *, half=1, known=True, formation="a", scope_side="CT", map_id="de_dust2"):
    row = fixture_round(half, scope_side, known=known, key=key)
    label = "Dust II" if map_id == "de_dust2" else "Mirage"
    map_projection = map_id.replace("de_", "") + "-world-northup-v1"
    row.update(map=label, mapKey=map_id, team=TEAM if scope_side == "CT" else "Fictional Opponent " + key)
    row["match"] = LOCAL_PATH
    row["roster"][0]["label"] = "SyntheticPlayer"
    row["source"].update(mapName=map_id, projection=map_projection, tickRate=64,
                         localPath=LOCAL_PATH, steamId=STEAM_ID, token=TOKEN, sourceUrl=URI)
    opening = row["moments"][0]
    census = opening["tick"]
    opening["label"] = "Native callouts at +5 s"
    raw = {"A Long": "LongA", "CT Mid": "CTMid", "Mid Doors": "MidDoors", "B Doors": "BDoors"}
    row["source"].update(snapshotTick=census, freezeEndTick=census-320,
                         roundStartTick=census-1000, roundEndTick=row["moments"][-1]["tick"])
    side_actors = [p for p in opening["players"] if p["side"] == scope_side]
    for player, place in zip(side_actors, POSITION_LABELS[formation]):
        player.update(nativeCallout=raw[place], callout=place, isAlive=True,
                      world={"x": 1.5, "y": 2.5, "z": 3.5})
    if known:
        places = sorted(set(POSITION_LABELS[formation]),
                        key=lambda s: (-POSITION_LABELS[formation].count(s), s))
        setup = ", ".join(f"{POSITION_LABELS[formation].count(place)} {place}" for place in places)
    else:
        setup = "Unknown"
    row.update(setup=setup if scope_side == "CT" else "Unknown",
               known=known and scope_side == "CT")
    for group in (row["roster"], opening["players"], row["teamOptions"]):
        for actor in group:
            old_name = actor.get("team")
            if old_name == "Sample Team":
                actor["team"] = TEAM
                if "teamName" in actor:
                    actor["teamName"] = TEAM
            elif old_name == "Sample Opponent":
                actor["team"] = "Fictional Opponent " + key
                if "teamName" in actor:
                    actor["teamName"] = "Fictional Opponent " + key
    view = next(v for v in row["teamOptions"] if v["side"] == scope_side)
    view.update(setup=setup, known=known)
    row["teamOptions"][0 if scope_side == "T" else 1].update(setup="Unknown", known=False)
    return row


@unittest.skipUnless(CHROMIUM, "set BOBBY_TEST_CHROMIUM to opt in to clipboard stub browser QA")
class PrepBriefIntegrationTests(unittest.TestCase):
    def open_page(self, data, *, outcome="accepted", mobile=False):
        from playwright.sync_api import expect, sync_playwright

        self.expect = expect
        self.decoded = []
        def decode(path, team, *, mode="pistols"):
            key = path.read_bytes()[-1:]
            self.decoded.append(key)
            configured = data[key]
            return configured(mode) if callable(configured) else configured
        app = InjectedServer(decode)
        self.addCleanup(app.stop)
        self.origin = app.origin
        driver = sync_playwright().start()
        self.addCleanup(driver.stop)
        browser = driver.chromium.launch(executable_path=CHROMIUM, headless=True,
            args=["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
        self.addCleanup(browser.close)
        page = browser.new_page(viewport={"width": 375 if mobile else 1250, "height": 840},
                                reduced_motion="reduce")
        page.add_init_script(f"""(() => {{
          const mode = {outcome!r};
          window.__prepBriefClipboardWrites = [];
          const fake = mode === 'absent' ? undefined : {{
            writeText(value) {{
              window.__prepBriefClipboardWrites.push(value);
              if (mode === 'pending') return new Promise((_, reject) => {{
                window.__finishPrepBriefClipboard = () => reject(new DOMException('QA waited', 'NotAllowedError'));
              }});
              return mode === 'denied' ? Promise.reject(new DOMException('QA denied', 'NotAllowedError'))
                : Promise.resolve();
            }}
          }};
          Object.defineProperty(navigator, 'clipboard', {{configurable: true, value: fake}});
        }})();""")
        self.requests = []
        self.errors = []
        page.on("request", lambda req: self.requests.append((req.method, req.url)))
        page.on("pageerror", lambda err: self.errors.append(type(err).__name__))
        page.add_init_script("window.__BOBBY_TEST_FIXTURES__ = true")
        page.goto(app.origin + "/")
        expect(page.locator("#parser-status")).to_have_text("Local parser ready")
        self.expect(page.locator("#copy-prep-brief")).to_be_hidden()
        self.assertEqual(self.writes(page), [])
        return page

    def submit(self, page, keys):
        page.locator("#demo-files").set_input_files([
            {"name": f"DoNotCopy_{STEAM_ID}_private-{key}.dem",
             "mimeType": "application/octet-stream", "buffer": DEMO_MAGIC + key.encode("ascii")} for key in keys
        ])
        self.expect(page.locator("#scout-button")).to_be_enabled()
        page.locator("#scout-button").click()
        self.expect(page.locator("#source-pill")).to_have_text("Real demos" if len(keys) > 1 else "Real demo")

    @staticmethod
    def writes(page):
        return page.evaluate("window.__prepBriefClipboardWrites")

    def assert_private_free(self, text):
        for value in ("DoNotCopy", LOCAL_PATH, URI, STEAM_ID, TOKEN, ".dem", "SyntheticPlayer", "\u202e"):
            self.assertNotIn(value, text)
        self.assertNotIn("://", text)
        self.assertNotIn("\\", text)
        self.assertTrue(all(not unicodedata.category(c).startswith("C") or c == "\n" for c in text))

    def assert_unchanged(self, page, request_start):
        ensure_no_new_api_activity(self, self.requests, self.origin + "/", request_start)
        self.assertEqual(page.url, self.origin + "/")
        self.assertEqual(len(page.context.pages), 1)
        self.assertEqual(self.errors, [])

    def test_selected_ct_batch_copies_only_safe_scoped_counts_and_actual_classified_pins(self):
        data = {
            b"a": [make_round("a")], b"b": [make_round("b")],
            b"c": [make_round("c", scope_side="T"), make_round("c", half=2, formation="b")],
            b"d": [make_round("d", known=False)],
            b"e": [make_round("e", map_id="de_mirage")],
        }
        page = self.open_page(data)
        self.submit(page, "abcde")
        self.expect(page.locator("#copy-prep-brief")).to_be_hidden()
        page.locator("#batch-map").select_option("de_dust2")
        self.expect(page.locator("#copy-prep-brief")).to_be_hidden()
        page.locator("#batch-team").select_option(TEAM)
        button = page.locator("#copy-prep-brief")
        self.expect(button).to_be_visible()
        self.expect(page.locator("#round-story")).to_be_visible()
        self.expect(page.locator("#round-evidence")).to_have_js_property("open", False)
        self.expect(page.locator("#prep-brief-fallback")).to_be_hidden()
        before_tick = page.locator("#viewer [data-bobby-tick]").inner_text()
        self.assertEqual(self.writes(page), [])
        request_start = len(self.requests)
        button.evaluate("el => el.click()")  # Deliberately untrusted event.
        self.assertEqual(self.writes(page), [])
        self.assertEqual(page.locator("#prep-brief-status").inner_text(), "")
        button.click()
        self.expect(page.locator("#prep-brief-status")).to_have_text("Prep Brief copied.")
        self.expect(page.locator("#prep-brief-fallback")).to_be_hidden()
        [brief] = self.writes(page)
        self.assert_private_free(brief)
        self.assertTrue(brief.startswith("Dust II | Selected team | CT pistol"))
        self.assertIn("4 eligible round observations · 3 classified · 1 unclassified", brief)
        self.assertIn("4 recordings · Match deduplication not verified", brief)
        self.assertRegex(brief, r"Most observed: .+ · 2 of 3 classified\.")
        self.assertRegex(brief, r"Evidence: (?:Recording 01 · R1 · demo tick 110000|Recording 02 · R1 · demo tick 115000)\.")
        self.assertRegex(brief, r"Example exception: .+ · Recording 03 · R13 · demo tick 130000\.")
        self.assertNotIn("120000", brief, "An out-of-scope or invalid referee tick entered the brief")
        self.assertNotIn("Mirage", brief)
        self.expect(page.locator("#viewer [data-bobby-tick]")).to_have_text(before_tick)
        self.expect(page.locator("#round-evidence")).to_have_js_property("open", False)
        self.assert_unchanged(page, request_start)

        # Switching maps/teams must not replay clipboard work or stale counts.
        page.locator("#batch-map").select_option("de_mirage")
        self.expect(page.locator("#copy-prep-brief")).to_be_hidden()
        page.locator("#batch-team").select_option(TEAM)
        self.expect(button).to_be_visible()
        self.assertEqual(len(self.writes(page)), 1)
        button.click()
        [_, only] = self.writes(page)
        self.assertTrue(only.startswith("Mirage | Selected team | CT pistol"))
        self.assertIn("1 eligible round observations · 1 classified · 0 unclassified", only)
        self.assertNotRegex(only, r"Most observed|Example exception")
        self.assert_unchanged(page, request_start)

    def test_denied_mobile_copy_shows_readonly_fallback_and_no_tied_trend(self):
        data = {key.encode("ascii"): [make_round(key, formation=formation)]
                for key, formation in zip("abcd", "aabb")}
        page = self.open_page(data, outcome="denied", mobile=True)
        self.submit(page, "abcd")
        page.locator("#batch-team").select_option(TEAM)
        button = page.locator("#copy-prep-brief")
        self.expect(button).to_be_visible()
        self.expect(page.locator("#prep-brief-fallback")).to_be_hidden()
        self.assertEqual(self.writes(page), [])
        request_start = len(self.requests)
        button.click()
        status = page.locator("#prep-brief-status")
        self.expect(status).to_contain_text("Clipboard unavailable")
        self.expect(status).not_to_contain_text("copied")
        fallback = page.locator("#prep-brief-text")
        self.expect(fallback).to_be_visible()
        self.expect(fallback).to_have_js_property("readOnly", True)
        self.expect(fallback).to_be_focused()
        [text] = self.writes(page)
        self.assertEqual(fallback.input_value(), text)
        self.assertIn("4 eligible round observations · 4 classified · 0 unclassified", text)
        self.assertIn("No clear repeated setup", text)
        self.assertNotRegex(text, r"Most observed|Example exception|demo tick")
        self.assert_private_free(text)
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 376)
        self.assert_unchanged(page, request_start)

        edit = page.locator("#library-edit")
        self.expect(edit).to_have_attribute("aria-expanded", "false")
        edit.click()
        self.expect(edit).to_have_attribute("aria-expanded", "true")
        page.locator("#sample-button").click()
        page.locator("#scout-button").click()
        self.expect(page.locator("#source-pill")).to_have_text("Synthetic")
        self.expect(page.locator("#round-story")).to_be_visible()
        self.expect(page.locator("#copy-prep-brief")).to_be_hidden()
        self.expect(page.locator("#prep-brief-fallback")).to_be_hidden()
        self.assertEqual(len(self.writes(page)), 1)
        self.assert_unchanged(page, request_start)

    def test_missing_clipboard_comes_up_only_after_click_and_unknowns_do_not_make_a_setup(self):
        page = self.open_page({b"a": [make_round("a", known=False)],
                               b"b": [make_round("b", known=False)]}, outcome="absent")
        self.submit(page, "ab")
        page.locator("#batch-team").select_option(TEAM)
        button = page.locator("#copy-prep-brief")
        self.expect(button).to_be_visible()
        self.expect(page.locator("#prep-brief-fallback")).to_be_hidden()
        before = len(self.requests)
        button.click()
        self.expect(page.locator("#prep-brief-status")).to_contain_text("Clipboard unavailable")
        fallback = page.locator("#prep-brief-text")
        self.expect(fallback).to_have_js_property("readOnly", True)
        self.expect(fallback).to_be_focused()
        text = fallback.input_value()
        self.assertIn("2 eligible round observations · 0 classified · 2 unclassified", text)
        self.assertIn("No verified setup in this sample", text)
        self.assertNotRegex(text, r"Most observed|Example exception|demo tick")
        self.assert_private_free(text)
        self.assertEqual(self.writes(page), [])
        self.assert_unchanged(page, before)


    def test_scope_change_discards_pending_copy_status_and_forged_snapshot_has_no_action(self):
        mistaken = make_round("b", map_id="de_mirage")
        mistaken["source"]["snapshotTick"] += 1
        page = self.open_page({b"a": [make_round("a")], b"b": [mistaken]}, outcome="pending")
        self.submit(page, "ab")
        maps = page.locator("#batch-map")
        teams = page.locator("#batch-team")
        maps.select_option("de_dust2")
        teams.select_option(TEAM)
        button = page.locator("#copy-prep-brief")
        self.expect(button).to_be_visible()
        before = len(self.requests)
        button.click()
        self.assertEqual(len(self.writes(page)), 1)
        maps.select_option("de_mirage")
        teams.select_option(TEAM)
        self.expect(page.locator("#replay-map")).to_have_text("Mirage")
        self.expect(button).to_be_hidden()
        page.evaluate("async () => {window.__finishPrepBriefClipboard(); await Promise.resolve();}")
        self.expect(page.locator("#prep-brief-fallback")).to_be_hidden()
        self.assertEqual(page.locator("#prep-brief-text").input_value(), "")
        self.assertEqual(page.locator("#prep-brief-status").inner_text(), "")
        self.assertEqual(len(self.writes(page)), 1)
        self.assert_unchanged(page, before)


    def test_regulation_pistol_can_make_only_single_round_brief_nonpistol_has_no_copy(self):
        rounds = regulation_rounds(4)
        fixture = make_round("a")
        original = rounds[0]
        census = original["source"]["freezeEndTick"] + 320
        opening = {**fixture["moments"][0], "id": "verified-five-second-pin", "tick": census}
        fixture.update(id=original["id"], openingMoment=opening["id"],
                       moments=[original["moments"][0], opening, original["moments"][-1]],
                       source={**fixture["source"], **original["source"], "snapshotTick": census})
        rounds[0] = fixture
        page = self.open_page({b"a": lambda mode: rounds if mode == "regulation" else [make_round("a")]})
        page.locator("#scout-mode").select_option("regulation")
        page.locator("#demo-files").set_input_files({
            "name": "fictional-regulation.dem", "mimeType": "application/octet-stream",
            "buffer": DEMO_MAGIC + b"a",
        })
        self.expect(page.locator("#scout-button")).to_be_enabled()
        page.locator("#scout-button").click()
        self.expect(page.locator("#regulation-browser")).to_be_visible()
        button = page.locator("#copy-prep-brief")
        self.expect(button).to_be_visible()
        before = len(self.requests)
        button.click()
        self.expect(page.locator("#prep-brief-status")).to_have_text("Prep Brief copied.")
        [brief] = self.writes(page)
        self.assertIn("1 eligible round observations · 1 classified · 0 unclassified", brief)
        self.assertNotRegex(brief, r"Most observed|Example exception")
        picker = page.locator("#regulation-round")
        opt = picker.locator("option").filter(has_text=re.compile(r"^R2\b"))
        self.assertEqual(opt.count(), 1)
        picker.select_option(opt.get_attribute("value"))
        self.expect(page.locator("#selected-round")).to_contain_text(re.compile(r"\bRound 2\b"))
        self.expect(page.locator("#copy-prep-brief")).to_be_hidden()
        self.expect(page.locator("#prep-brief-fallback")).to_be_hidden()
        self.assertEqual(self.writes(page), [brief])
        self.assert_unchanged(page, before)
