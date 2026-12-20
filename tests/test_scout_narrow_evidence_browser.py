"""Narrow round-picker and exact evidence-return tests with fictional demos."""

import os
import re
import unittest
from radar_browser_checks import ensure_no_new_api_activity

from bobby.scout_server import DEMO_MAGIC
from test_scout_batch_http import InjectedServer
from test_scout_first_kill_browser import data_sets
from test_scout_flash_ui_browser import add_moment, impact
from test_scout_opening_coverage_browser import with_snapshots


CHROMIUM = os.environ.get("BOBBY_TEST_CHROMIUM")
LONG = "recordingreviewlabel" * 9 + ".dem"


def references():
    data = data_sets()
    left = data["a"][0]
    src = left["source"]
    freeze = src["freezeEndTick"]
    rel, effect = freeze + 64, freeze + 128
    src["openingEndTick"] = freeze + 640
    add_moment(left, rel, "Native flash release")
    # First opposing damage already occurs at freeze +90, on a distinct pin.
    add_moment(left, effect, "Native flash detonation")
    ct = next(player for player in left["roster"] if player["side"] == "CT")
    flash = {
        "item": "Flashbang", "player": ct["label"], "player_id": ct["id"], "side": "CT",
        "bought": None, "carried": None, "thrown": True, "detonated": True,
        "throwTick": rel, "detonationTick": effect,
        "evidenceMoments": {"throwTick": f"tick-{rel}", "detonationTick": f"tick-{effect}"},
        "evidence": {"effect": [{"source": "flashbang_detonate", "tick": effect}]},
        "flashImpacts": [impact(1, effect)],
    }
    left["utility"] = [flash]
    next(view for view in left["teamOptions"] if view["side"] == "CT")["utility"] = [flash]
    next(view for view in left["teamOptions"] if view["side"] == "T")["utility"] = []

    row = data["a"][1]
    second_contacts = row["contacts"]
    second_pins = list(row["moments"])
    with_snapshots(row)
    row["contacts"] = second_contacts
    for moment in second_pins:
        if moment["tick"] not in {m["tick"] for m in row["moments"]}:
            row["moments"].append(moment)
    row["moments"].sort(key=lambda m: m["tick"])
    return data


@unittest.skipUnless(CHROMIUM, "set BOBBY_TEST_CHROMIUM to verify the narrow evidence UX")
class NarrowEvidenceBrowserTests(unittest.TestCase):
    def setUp(self):
        from playwright.sync_api import expect, sync_playwright

        self.expect = expect
        self.data = references()
        self.decodes = []
        self.requests = []
        self.errors = []

        def decode(path, team, *, mode="pistols"):
            self.assertIsNone(team)
            key = chr(path.read_bytes()[-1])
            self.decodes.append((key, mode))
            return self.data[key] if mode == "regulation" else [
                row for row in self.data[key] if row["round"] in (1, 13)]

        app = InjectedServer(decode)
        self.addCleanup(app.stop)
        self.origin = app.origin + "/"
        pw = sync_playwright().start()
        self.addCleanup(pw.stop)
        browser = pw.chromium.launch(executable_path=CHROMIUM, headless=True,
                                     args=["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
        self.addCleanup(browser.close)
        self.page = browser.new_page(viewport={"width": 320, "height": 680},
                                     reduced_motion="reduce")
        self.page.set_default_timeout(6000)
        self.page.on("request", lambda req: self.requests.append((req.method, req.url)))
        self.page.on("pageerror", lambda err: self.errors.append(type(err).__name__))
        self.page.goto(self.origin)
        self.expect(self.loc("#parser-status")).to_have_text("Local parser ready")

    def loc(self, selector):
        return self.page.locator(selector)

    def submit(self, sources, *, mode):
        edit = self.loc("#library-edit")
        if edit.is_visible() and edit.get_attribute("aria-expanded") == "false":
            edit.click()
        scope = self.loc("#scout-mode")
        if scope.input_value() != mode:
            scope.select_option(mode)
        before = len(self.decodes)
        self.loc("#demo-files").set_input_files([
            {"name": name, "mimeType": "application/octet-stream",
             "buffer": DEMO_MAGIC + key.encode("ascii")} for name, key in sources
        ])
        self.expect(self.loc("#scout-button")).to_be_enabled()
        self.assertEqual(len(self.decodes), before, "Inventory activated parser without Confirm")
        self.loc("#scout-button").click()
        self.expect(self.loc("#source-pill")).to_have_text("Real demo" if len(sources) == 1 else "Real demos")
        self.expect(edit).to_have_attribute("aria-expanded", "false")
        self.assertEqual(self.decodes[before:], [(key, mode) for _, key in sources])

    def choose_round(self, number):
        picker = self.loc("#regulation-round")
        option = picker.locator("option", has_text=re.compile(r"^R" + str(number) + r"\b"))
        self.expect(option).to_have_count(1)
        picker.select_option(value=option.get_attribute("value"))
        self.expect(self.loc("#selected-round")).to_contain_text(re.compile(r"\bRound " + str(number) + r"\b"))

    def exact_tick(self, tick, moment_id=None):
        self.expect(self.loc("#viewer [data-bobby-tick]")).to_have_text(f"Tick {tick}")
        self.expect(self.loc("#viewer [aria-current=step]")).to_have_attribute(
            "data-bobby-moment", moment_id or f"tick-{tick}")

    def exact_first_kill_tick(self, key, index):
        return self.data[key][index]["contacts"]["firstKill"][0]["tick"]

    def assert_quiet(self, before):
        ensure_no_new_api_activity(self, self.requests, self.origin, before)
        self.assertEqual(self.page.url, self.origin)
        self.assertEqual(len(self.page.context.pages), 1)
        self.assertEqual(self.errors, [])

    def keyboard(self, control, key="Enter"):
        control.focus()
        self.expect(control).to_be_focused()
        self.page.keyboard.press(key)

    def counts(self, total, for_, against, unresolved):
        self.expect(self.loc("#first-kill-coverage")).to_contain_text(re.compile(
            rf"\b{total} source rounds? in scope\s*·\s*{for_} for\s*·\s*{against} against\s*·\s*{unresolved} unresolved\b",
            re.I))

    def test_source_round_is_above_fold_and_collapsed_filters_keep_fixed_scope(self):
        self.expect(self.loc("#regulation-round-control")).to_be_hidden()
        self.submit([(LONG, "a")], mode="pistols")
        self.expect(self.loc("#regulation-round-control")).to_be_hidden()
        self.expect(self.loc("#regulation-filters")).to_be_hidden()

        self.submit([(LONG, "a"), ("fictional-mirage.dem", "c")], mode="regulation")
        request_start = len(self.requests)
        maps, teams = self.loc("#batch-map"), self.loc("#batch-team")
        picker = self.loc("#regulation-round")
        self.expect(maps).to_have_value("")
        maps.select_option("de_dust2")
        teams.select_option("Sample Team")
        self.expect(self.loc("#regulation-round-control")).to_be_visible()
        self.expect(picker).to_be_enabled()
        self.expect(picker.locator("option")).to_have_count(19)
        self.counts(19, 4, 1, 14)
        self.page.evaluate("scrollTo(0,0)")
        box = picker.bounding_box()
        self.assertIsNotNone(box)
        self.assertLess(box["y"] + box["height"], 680, "Source round selector starts below the narrow fold")
        self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), 320)
        maps.focus()
        self.page.keyboard.press("Tab")
        self.expect(teams).to_be_focused()
        self.page.keyboard.press("Tab")
        self.expect(self.loc("#regulation-side")).to_be_focused()
        self.page.keyboard.press("Tab")
        self.expect(picker).to_be_focused()

        self.choose_round(8)
        more = self.loc("#regulation-filters")
        self.expect(more).to_have_js_property("open", False)
        side, gear = self.loc("#regulation-side"), self.loc("#regulation-economy")
        self.expect(side).to_be_visible()
        self.expect(gear).to_be_hidden()
        filter_summary = more.locator(":scope > summary")
        self.keyboard(filter_summary)
        self.expect(more).to_have_js_property("open", True)
        self.expect(side).to_be_visible()
        self.expect(gear).to_be_visible()
        self.expect(self.loc("#selected-round")).to_contain_text(re.compile(r"\bRound 8\b"))
        self.counts(19, 4, 1, 14)

        side.select_option("CT")
        gear.select_option("full")
        self.counts(2, 1, 0, 1)
        self.expect(picker.locator("option")).to_have_count(2)
        self.expect(picker.locator("option").first).to_contain_text(re.compile(r"^R3\b"))
        self.expect(picker.locator("option").last).to_contain_text(re.compile(r"^R8\b"))
        indicator = self.loc("#regulation-filter-count")
        self.expect(indicator).to_contain_text("1 active")
        self.keyboard(filter_summary, "Space")
        self.expect(more).to_have_js_property("open", False)
        self.expect(self.loc("#selected-round")).to_contain_text(re.compile(r"\bRound 8\b"))
        self.counts(2, 1, 0, 1)

        maps.select_option("de_mirage")
        self.expect(teams).to_have_value("")
        self.expect(self.loc("#first-kill-coverage")).to_be_hidden()
        teams.select_option("Sample Team")
        self.counts(0, 0, 0, 0)
        self.expect(picker).to_be_disabled()
        if not more.evaluate("(el) => el.open"):
            self.keyboard(filter_summary)
        self.expect(side).to_have_value("CT")
        self.expect(gear).to_have_value("full")
        gear.select_option("")
        self.counts(2, 1, 0, 1)
        self.expect(picker.locator("option")).to_have_count(2)
        self.choose_round(1)
        self.expect(self.loc("#selected-round")).to_contain_text("fictional-mirage.dem")
        self.assert_quiet(request_start)

    def test_desktop_toolbar_sits_above_replay_and_findings(self):
        self.page.set_viewport_size({"width": 1250, "height": 760})
        self.submit([(LONG, "a")], mode="regulation")
        scope = self.loc(".worksheet-scope").bounding_box()
        finding = self.loc(".scout-panel").bounding_box()
        replay = self.loc("#replay-panel").bounding_box()
        self.assertIsNotNone(scope)
        self.assertIsNotNone(finding)
        self.assertIsNotNone(replay)
        self.assertLessEqual(scope["y"] + scope["height"], replay["y"] + 1)
        self.assertAlmostEqual(scope["x"], replay["x"], delta=2)
        self.assertGreaterEqual(scope["x"] + scope["width"], finding["x"] + finding["width"] - 1)
        self.assertLessEqual(scope["height"],48)
        pills=self.loc("#regulation-pills button")
        self.expect(pills).to_have_count(self.loc("#regulation-round option").count())
        self.expect(pills.first).to_be_visible()
        self.assertLess(pills.first.bounding_box()["y"],replay["y"])
        self.assertAlmostEqual(finding["y"], replay["y"], delta=2)
        self.assertLessEqual(replay["x"] + replay["width"], finding["x"] + 1)
        self.expect(self.loc("#library-settings")).to_be_hidden()
        self.expect(self.loc("#regulation-side")).to_be_visible()

    def test_recording_and_round_pills_jump_without_arbitrary_scope_change(self):
        self.page.set_viewport_size({"width":1920,"height":1032})
        self.submit([("sample-a.dem","a"),("sample-b.dem","b")], mode="regulation")
        source=self.loc("#report-recording")
        pills=self.loc("#regulation-pills button")
        picker=self.loc("#regulation-round")
        self.expect(source).to_have_value("1")
        options=source.locator("option")
        self.expect(options).to_have_text([re.compile(r"^(?:.+ · )?Dust II · sample-a$"),
                                          re.compile(r"^(?:.+ · )?Dust II · sample-b$")])
        self.expect(options.nth(0)).to_have_attribute("title","sample-a.dem")
        self.expect(options.nth(1)).to_have_attribute("title","sample-b.dem")
        self.expect(picker.locator("option").first).to_have_text(re.compile(r"^R1 · (?:.+ · )?Dust II · sample-a$"))
        self.expect(pills).to_have_count(picker.locator("option").count())
        before=len(self.requests)
        source.select_option("2")
        self.expect(self.loc("#selected-round")).to_contain_text("sample-b.dem")
        self.expect(pills.filter(has_text="sample-b.dem").first).to_have_attribute("aria-pressed","true")
        second=pills.filter(has_text="sample-b.dem").nth(1)
        self.keyboard(second)
        row=self.data["b"][1]
        opening=next(moment for moment in row["moments"] if moment["id"]==row["openingMoment"])
        self.expect(self.loc("#replay-heading")).to_contain_text(f'Round {row["round"]} ·')
        self.expect(self.loc("#replay-heading")).to_contain_text(f'Tick {opening["tick"]}')
        self.expect(self.loc("#viewer [data-bobby-header]")).to_have_count(0)
        self.expect(second).to_have_attribute("aria-pressed","true")
        self.expect(source).to_have_value("2")
        self.expect(self.loc("#batch-map")).to_have_value("de_dust2")
        self.assert_quiet(before)

    def test_mobile_back_returns_to_exact_origin_or_current_picker_without_changed_evidence(self):
        self.submit([(LONG, "a"), ("fictional-mirage.dem", "c")], mode="regulation")
        request_start = len(self.requests)
        self.loc("#batch-map").select_option("de_dust2")
        self.loc("#batch-team").select_option("Sample Team")
        self.choose_round(1)
        back = self.loc("#replay-back-evidence")
        self.expect(back).to_be_hidden()
        self.expect(self.loc("#round-evidence")).to_have_js_property("open", False)

        first = self.loc("#regulation-first-kill-jump")
        first_tick = self.exact_first_kill_tick("a", 0)
        self.keyboard(first)
        self.exact_tick(first_tick)
        self.expect(self.loc("#replay-heading")).to_be_focused()
        self.expect(back).to_be_visible()
        self.expect(back).to_have_accessible_name(re.compile("Back to evidence", re.I))
        self.keyboard(back)
        self.expect(first).to_be_focused()
        self.exact_tick(first_tick)
        self.expect(back).to_be_hidden()

        full = self.loc("#round-evidence")
        self.keyboard(full.locator(":scope > summary"))
        self.expect(full.locator("button:visible")).to_have_count(0)
        self.keyboard(full.locator("[data-contact-group=damage] > summary"))
        damage = self.loc("[data-contact-kind=damage]")
        self.expect(full.locator("button:visible")).to_have_count(1)
        damage_tick = self.data["a"][0]["contacts"]["firstDamage"][0]["tick"]
        self.assertLess(damage_tick, first_tick)
        self.keyboard(damage)
        self.exact_tick(damage_tick)
        self.expect(back).to_be_visible()
        self.keyboard(back)
        self.expect(damage).to_be_focused()
        self.exact_tick(damage_tick)

        self.keyboard(full.locator("#utility-panel > summary"))
        self.expect(full).to_have_js_property("open", True)
        self.expect(damage).to_be_hidden()
        self.expect(full.locator("button:visible")).to_have_count(2)
        effect = self.locator_flash()
        flash = self.data["a"][0]["utility"][0]
        self.keyboard(effect)
        self.exact_tick(flash["detonationTick"])
        self.assertNotEqual(flash["detonationTick"], flash["throwTick"])
        self.expect(back).to_be_visible()
        self.keyboard(back)
        self.expect(effect).to_be_focused()
        self.exact_tick(flash["detonationTick"])

        # A manual resize clears the old answer; it should not reappear
        # when the browser is made narrow again.
        self.keyboard(effect)
        self.expect(back).to_be_visible()
        self.page.set_viewport_size({"width": 1024, "height": 768})
        self.expect(back).to_be_hidden()
        # CSS hides this immediately; let the browser deliver its media query
        # transition before changing sizes again in the same automation frame.
        self.expect(back).to_have_js_property("hidden", True)
        self.page.set_viewport_size({"width": 320, "height": 680})
        self.expect(back).to_be_hidden()
        self.exact_tick(flash["detonationTick"])

        self.choose_round(2)
        details = self.loc("#setup-snapshot-details")
        if not details.evaluate("(el) => el.open"):
            self.keyboard(details.locator(":scope > summary"))
        jump_ten = self.loc("#setup-snapshot-jump")
        snapshot_tick = self.data["a"][1]["source"]["freezeEndTick"] + 640
        self.keyboard(jump_ten)
        self.exact_tick(snapshot_tick)
        self.expect(back).to_be_visible()
        # The origin is now hidden by a same-round disclosure, not a new
        # source. Return to the visible current source chooser instead.
        self.keyboard(details.locator(":scope > summary"))
        self.expect(jump_ten).to_be_hidden()
        self.expect(back).to_be_visible()
        self.keyboard(back)
        self.expect(self.loc("#regulation-round")).to_be_focused()
        self.exact_tick(snapshot_tick)

        # A new round and then a different map/capture invalidate a pending
        # origin, rather than falling back on a stale button from another case.
        self.keyboard(self.loc("#regulation-first-kill-jump"))
        self.expect(back).to_be_visible()
        self.choose_round(1)
        self.expect(back).to_be_hidden()
        self.keyboard(first)
        self.expect(back).to_be_visible()
        self.loc("#batch-map").select_option("de_mirage")
        self.expect(back).to_be_hidden()
        self.loc("#batch-team").select_option("Sample Team")
        self.choose_round(1)
        self.expect(self.loc("#selected-round")).to_contain_text("fictional-mirage.dem")
        self.expect(back).to_be_hidden()
        mirage_kill = self.exact_first_kill_tick("c", 0)
        self.keyboard(self.loc("#regulation-first-kill-jump"))
        self.exact_tick(mirage_kill)
        self.expect(back).to_be_visible()
        self.keyboard(back)
        self.expect(self.loc("#regulation-first-kill-jump")).to_be_focused()
        self.exact_tick(mirage_kill)
        self.assert_quiet(request_start)

    def assert_replay_controls(self, replay, *, scrubbers):
        controls = replay.get_by_role("group", name="Minimap zoom", exact=True)
        self.expect(controls).to_be_visible()
        self.expect(controls.locator("button")).to_have_count(4)
        for name in ("Zoom minimap out", "Zoom minimap in", "Reset minimap zoom (100%)", "Player status HUD"):
            self.expect(controls.get_by_role("button", name=name, exact=True)).to_be_visible()
        self.expect(controls.locator("details[data-bobby-layers] summary")).to_have_text("Layers")
        # Only the four map buttons, Layers, and the new collapsed map-info
        # disclosure may appear here. Event jumps remain in Findings.
        self.expect(replay.locator("details[data-bobby-replay-info]")).to_have_js_property("open",False)
        self.expect(replay.locator("button, select, details")).to_have_count(6)
        self.expect(replay.locator("[data-bobby-scrub]")).to_have_count(scrubbers)

    def test_pistol_proof_keeps_dense_samples_offscreen_and_sparse_control_absent(self):
        first, second = self.data["a"][0], self.data["a"][12]
        expected = first["source"]["freezeEndTick"]
        for tick in range(expected + 656, expected + 784, 2):
            add_moment(first, tick, "Manual sample")
        first["moments"].sort(key=lambda moment: moment["tick"])
        second["moments"] = second["moments"][:1]
        second["openingMoment"] = second["moments"][0]["id"]
        second["contacts"] = {"coverage": {"damage": "unknown", "kill": "unknown"},
                              "firstDamage": [], "firstKill": []}
        self.submit([(LONG, "a")], mode="pistols")
        before = len(self.requests)
        replay = self.loc("#viewer")
        full = self.loc("#round-evidence")
        self.assert_replay_controls(replay, scrubbers=1)
        self.expect(replay.locator("[data-bobby-moment]")).to_have_count(1)
        self.expect(self.loc("#round-story .story-row")).to_have_count(1)
        scrub = replay.locator("[data-bobby-scrub]")
        self.expect(scrub).to_have_attribute("max", str(len(first["moments"]) - 1))
        self.assertGreater(int(scrub.get_attribute("max")), 60)
        self.keyboard(scrub, "End")
        self.exact_tick(first["moments"][-1]["tick"], first["moments"][-1]["id"])
        self.expect(scrub).to_be_focused()

        self.keyboard(full.locator(":scope > summary"))
        self.expect(full.locator("button:visible")).to_have_count(0)
        damage = full.locator("[data-contact-group=damage]")
        kill = full.locator("[data-contact-group=kill]")
        self.keyboard(damage.locator("summary"))
        self.expect(full.locator("button:visible")).to_have_count(1)
        self.expect(kill).to_have_js_property("open", False)
        jump = damage.locator("button")
        self.keyboard(jump)
        self.exact_tick(first["contacts"]["firstDamage"][0]["tick"])
        self.keyboard(self.loc("#replay-back-evidence"))
        self.expect(jump).to_be_focused()
        old = jump.element_handle()
        self.keyboard(full.locator(":scope > summary"))
        self.expect(damage).to_have_js_property("open", False)
        self.keyboard(full.locator(":scope > summary"))
        self.expect(full.locator("button:visible")).to_have_count(0)
        self.keyboard(kill.locator("summary"))
        self.expect(full.locator("button:visible")).to_have_count(1)
        self.expect(damage).to_have_js_property("open", False)
        saved_input = scrub.element_handle()
        self.loc("#round-list").get_by_role("button", name=re.compile(r"\bR13\b")).click()
        self.expect(full).to_have_js_property("open", False)
        self.assert_replay_controls(replay, scrubbers=0)
        self.expect(self.loc("#replay-back-evidence")).to_be_hidden()
        old.evaluate("el => el.click()")
        saved_input.evaluate("el => { el.value = el.max; el.dispatchEvent(new Event('input')); }")
        self.exact_tick(second["moments"][0]["tick"], second["moments"][0]["id"])
        self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), 320)
        self.assert_quiet(before)

    def locator_flash(self):
        return self.loc(".utility-flash-impact [data-flash-impact-tick]")
