"""First-kill browser QA: fictional recordings through real loopback HTTP.

Optional Chromium test, set BOBBY_TEST_CHROMIUM. All file bytes, roster IDs,
tick counts, recording names and contact evidence below are synthetic.
"""

import os
import re
import unittest
from radar_browser_checks import ensure_no_new_api_activity

from bobby.scout_server import DEMO_MAGIC
from test_scout_batch_http import InjectedServer
from test_scout_regulation_http import regulation_rounds


CHROMIUM = os.environ.get("BOBBY_TEST_CHROMIUM")


def recording(key, count, *, map_id="de_dust2", names=()):
    rows = regulation_rounds(count, complete=(count == 19), key=key)
    for row in rows:
        number = row["round"]
        names_by_team = dict(zip(("Sample Team", "Sample Opponent"), names))
        ids = {}
        for i, p in enumerate(row["roster"]):
            old_id = p["id"]
            ids[old_id] = f"{key}-{'blue' if p['team'] == 'Sample Team' else 'red'}-{i % 5}"
            p["id"] = ids[old_id]
            p["team"] = names_by_team.get(p["team"], p["team"])
        for option in row["teamOptions"]:
            option["team"] = names_by_team.get(option["team"], option["team"])
        for field in ("team", "opponent", "ctTeam", "tTeam"):
            row[field] = names_by_team.get(row[field], row[field])
        for moment in row["moments"]:
            for p in moment["players"]:
                p["id"] = ids[p["id"]]
                p["team"] = names_by_team.get(p["team"], p["team"])
        if map_id == "de_mirage":
            row.update(map="Mirage", mapKey=map_id)
            row["source"].update(mapName=map_id, projection="mirage-world-northup-v1")
        classification = ("not_applicable" if number in (1, 13) else
                          "strict_eco" if number in (2, 4, 5) else
                          "full" if number in (3, 8) else "mixed")
        row["economy"] = {"sampleTick": row["source"]["freezeEndTick"], "ruleset": "freeze-loadout-v1",
                          "sides": {side: {"side": side, "classification": classification,
                                           "displayLabel": classification, "coverage": "complete"}
                                    for side in ("CT", "T")}}
        row["contacts"] = {"coverage": {"damage": "unknown", "kill": "unknown"},
                           "coverageReason": {"kill": "unreadable"}, "firstDamage": [], "firstKill": []}
    return rows


def contact(row, attack_sides, *, kind="kill", delta=210, with_pin=True, at_score=False):
    src = row["source"]
    tick = src["roundEndTick"] if at_score else src["freezeEndTick"] + delta
    moment_id = f"tick-{tick}"
    existing = next((m for m in row["moments"] if m["tick"] == tick), None)
    freeze_players = row["moments"][0]["players"]
    if with_pin:
        if existing:
            existing.update(id=moment_id, players=freeze_players)
        else:
            row["moments"].append({"id": moment_id, "label": f"Recorded {kind}", "tick": tick,
                                   "players": freeze_players, "time": "0:03"})
            row["moments"].sort(key=lambda m: m["tick"])
    players = {side: [p for p in row["roster"] if p["side"] == side] for side in ("CT", "T")}
    evidence = []
    for i, side in enumerate(attack_sides):
        other = "T" if side == "CT" else "CT"
        evidence.append({"id": f"{kind}-{row['round']}-{i}", "kind": kind,
                         "source": "player_death" if kind == "kill" else "player_hurt", "sourceOrdinal": i,
                         "tick": tick, "tickClock": "demo", "moment": moment_id,
                         "attackerId": players[side][i]["id"], "victimId": players[other][i]["id"],
                         "attackerSide": side, "victimSide": other,
                         "sourceEventKey": f"evt-{kind}-{i}"})
    row["contacts"]["coverage"][kind] = "observed"
    row["contacts"]["coverageReason"][kind] = None
    row["contacts"]["firstKill" if kind == "kill" else "firstDamage"] = evidence
    return tick


def no_observed_kill(row):
    row["contacts"]["coverage"]["kill"] = "none_observed"
    row["contacts"]["coverageReason"]["kill"] = None


def data_sets():
    main = recording("a", 19)
    contact(main[0], ["CT"], kind="damage", delta=90)
    contact(main[0], ["T"])  # Opposing side got the first kill despite earlier CT damage.
    contact(main[1], ["CT"])
    contact(main[2], ["CT", "T"])  # Earliest opposing kills tied on one tick.
    no_observed_kill(main[3])
    contact(main[4], ["CT"], kind="damage", delta=90)  # No readable kill coverage.
    contact(main[5], ["CT"], with_pin=False)
    contact(main[6], ["CT"])
    main[6]["contacts"]["firstKill"][0]["source"] = "player_hurt"  # forged semantics
    contact(main[7], ["CT", "CT"], at_score=True)  # Two same-side kills do classify once.
    contact(main[12], ["T"])
    alternate = recording("b", 3, names=("Alternate Team", "Alternate Opponent"))
    contact(alternate[0], ["T"])
    no_observed_kill(alternate[1])
    mirage = recording("c", 2, map_id="de_mirage")
    contact(mirage[0], ["CT"])
    no_observed_kill(mirage[1])
    return {"a": main, "b": alternate, "c": mirage}


@unittest.skipUnless(CHROMIUM, "set BOBBY_TEST_CHROMIUM to verify local first-kill UX")
class FirstKillBrowserTests(unittest.TestCase):
    def setUp(self):
        from playwright.sync_api import expect, sync_playwright
        self.expect = expect
        self.data = data_sets()
        self.decoded = []
        self.errors = []
        self.requests = []

        def decode(path, team, *, mode="pistols"):
            self.assertIsNone(team, "Fixture expects an exact historical team choice after local parse")
            key = chr(path.read_bytes()[-1])
            self.decoded.append((key, mode))
            rows = self.data[key]
            return rows if mode == "regulation" else [r for r in rows if r["round"] in (1, 13)]

        app = InjectedServer(decode)
        self.addCleanup(app.stop)
        self.origin = app.origin
        pw = sync_playwright().start()
        self.addCleanup(pw.stop)
        browser = pw.chromium.launch(executable_path=CHROMIUM, headless=True,
                                     args=["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
        self.addCleanup(browser.close)
        self.page = browser.new_page(viewport={"width": 1220, "height": 820}, reduced_motion="reduce")
        self.page.on("request", lambda req: self.requests.append((req.method, req.url)))
        self.page.on("pageerror", lambda error: self.errors.append(type(error).__name__))
        self.page.goto(self.origin + "/")
        self.expect(self.loc("#parser-status")).to_have_text("Local parser ready")
        self.expect(self.loc("#regulation-first-kill-control")).to_be_hidden()

    def loc(self, selector):
        return self.page.locator(selector)

    def submit(self, choices, *, mode="regulation"):
        prior = len(self.decoded)
        edit = self.loc("#library-edit")
        if edit.is_visible() and edit.get_attribute("aria-expanded") == "false":
            edit.click()
        self.loc("#scout-mode").select_option(mode)
        self.loc("#demo-files").set_input_files([
            {"name": name, "mimeType": "application/octet-stream",
             "buffer": DEMO_MAGIC + key.encode("ascii")} for name, key in choices
        ])
        self.expect(self.loc("#scout-button")).to_be_enabled()
        self.assertEqual(len(self.decoded), prior, "selection decoded files before Confirm")
        self.loc("#scout-button").click()
        self.expect(self.loc("#batch-source-list li").filter(has_text=choices[-1][0])).to_contain_text(
            re.compile(r"Parsed", re.I))
        self.expect(self.loc("#source-pill")).to_have_text("Real demos" if len(choices) > 1 else "Real demo")

    def choose_round(self, number):
        picker = self.loc("#regulation-round")
        label = re.compile(r"^R" + str(number) + r"\b")
        option = picker.locator("option", has_text=label)
        self.expect(option).to_have_count(1)
        picker.select_option(value=option.get_attribute("value"))
        self.expect(self.loc("#selected-round")).to_contain_text(re.compile(r"\bRound " + str(number) + r"\b"))

    def assert_counts(self, total, for_, against, unresolved):
        panel = self.loc("#first-kill-coverage")
        self.expect(panel).to_be_visible()
        self.expect(panel).to_contain_text(re.compile(
            rf"\b{total} source rounds? in scope\s*·\s*{for_} for\s*·\s*{against} against\s*·\s*{unresolved} unresolved\b",
            re.I))

    def assert_quiet(self, after):
        ensure_no_new_api_activity(self, self.requests, self.origin + "/", after)
        self.assertEqual(self.page.url, self.origin + "/")
        self.assertEqual(len(self.page.context.pages), 1)
        self.assertEqual(self.errors, [])

    def test_first_kill_respects_historical_side_and_jumps_to_the_exact_death_tick(self):
        self.submit([("local-one.dem", "a")], mode="pistols")
        self.expect(self.loc("#regulation-first-kill-control")).to_be_hidden()
        self.submit([("local-regulation.dem", "a")])
        self.expect(self.loc("#regulation-first-kill-control")).to_be_hidden()
        self.expect(self.loc("#first-kill-coverage")).to_be_hidden()
        after = len(self.requests)
        self.loc("#batch-team").select_option("Sample Team")
        self.expect(self.loc("#regulation-first-kill-control")).to_be_visible()
        self.assert_counts(19, 4, 1, 14)
        result = self.loc("#regulation-first-kill-result")
        jump = self.loc("#regulation-first-kill-jump")
        tick = self.loc("#viewer [data-bobby-tick]")

        self.choose_round(1)
        self.expect(result).to_contain_text(re.compile(r"against selected team.*historical CT", re.I))
        self.expect(self.loc("#round-story")).to_contain_text("Opposing damage")
        damage_tick = self.data["a"][0]["contacts"]["firstDamage"][0]["tick"]
        kill_tick = self.data["a"][0]["contacts"]["firstKill"][0]["tick"]
        self.assertLess(damage_tick, kill_tick)
        self.expect(jump).to_contain_text(str(kill_tick))
        self.expect(jump).not_to_contain_text(str(damage_tick))
        jump.focus()
        self.page.keyboard.press("Enter")
        self.expect(tick).to_have_text(f"Tick {kill_tick}")
        self.expect(self.loc("#viewer [aria-current=step]")).to_have_attribute("data-bobby-moment", f"tick-{kill_tick}")
        self.expect(self.loc("#replay-heading")).to_be_focused()
        self.expect(self.loc("#round-evidence")).to_have_js_property("open", False)

        self.choose_round(13)
        self.expect(result).to_contain_text(re.compile(r"for selected team.*historical T", re.I))
        self.loc("#route-details > summary").click()
        self.expect(self.loc("#route-team")).to_have_value("T")
        self.loc("#route-team").select_option("CT")
        self.expect(result).to_contain_text(re.compile(r"for selected team.*historical T", re.I))
        self.loc("#batch-team").select_option("Sample Opponent")
        self.choose_round(13)
        self.expect(result).to_contain_text(re.compile(r"against selected team.*historical CT", re.I))

        self.loc("#batch-team").select_option("Sample Team")
        self.choose_round(6)
        self.expect(result).to_contain_text(re.compile(r"for selected team.*historical CT", re.I))
        self.expect(jump).to_be_hidden()
        self.choose_round(7)
        self.expect(result).to_contain_text(re.compile(r"Unresolved|not verified", re.I))
        self.expect(jump).to_be_hidden()
        self.choose_round(8)
        self.expect(result).to_contain_text(re.compile(r"for selected team.*historical CT", re.I))
        jump.click()
        self.expect(tick).to_have_text(f"Tick {self.data['a'][7]['source']['roundEndTick']}")
        self.assert_quiet(after)

    def test_one_map_one_team_scope_deduplication_and_unresolved_split(self):
        self.submit([
            ("dust-blue.dem", "a"), ("same-bytes-copy.dem", "a"),
            ("dust-other.dem", "b"), ("mirage-blue.dem", "c"),
        ])
        picker = self.loc("#regulation-first-kill")
        choose_map = self.loc("#batch-map")
        team = self.loc("#batch-team")
        rounds = self.loc("#regulation-round option")
        self.expect(self.loc("#batch-source-list")).to_contain_text(re.compile(r"Exact copy of dust-blue\.dem", re.I))
        if self.page.evaluate("Boolean(window.crypto?.subtle)"):
            self.assertEqual(self.decoded, [("a", "regulation"), ("b", "regulation"), ("c", "regulation")])
        self.expect(choose_map).to_have_value("")
        self.expect(self.loc("#first-kill-coverage")).to_be_hidden()
        after = len(self.requests)

        choose_map.select_option("de_dust2")
        self.expect(self.loc("#first-kill-coverage")).to_be_hidden()
        team.select_option("Sample Team")
        self.assert_counts(19, 4, 1, 14)
        self.expect(rounds).to_have_count(19)
        self.loc("#regulation-filters > summary").click()
        historical = self.loc("#regulation-side")
        gear = self.loc("#regulation-economy")
        historical.select_option("CT")
        gear.select_option("strict_eco")
        self.assert_counts(3, 1, 0, 2)
        self.expect(rounds).to_have_count(3)
        coverage = self.loc("#first-kill-coverage")
        self.expect(coverage).to_contain_text(re.compile(r"1 (?:not observed|no opposing kill recorded|no recorded kill)", re.I))
        self.expect(coverage).to_contain_text(re.compile(r"1 (?:unknown|unverified|not verified)", re.I))
        picker.select_option("unresolved")
        self.assert_counts(3, 1, 0, 2)
        self.expect(rounds).to_have_count(2)
        result = self.loc("#regulation-first-kill-result")
        jump = self.loc("#regulation-first-kill-jump")
        self.choose_round(4)
        self.expect(result).to_contain_text(re.compile(r"no opposing kill recorded|no recorded opposing kill", re.I))
        self.expect(jump).to_be_hidden()
        self.choose_round(5)
        self.expect(result).to_contain_text(re.compile(r"unknown|not verified|unverified|could not verify", re.I))
        self.expect(result).not_to_contain_text(re.compile(r"no opposing kill recorded", re.I))
        self.expect(jump).to_be_hidden()

        gear.select_option("full")
        self.assert_counts(2, 1, 0, 1)
        self.expect(rounds).to_have_count(1)
        self.choose_round(3)
        self.expect(result).to_contain_text(re.compile(r"same tick|share one tick", re.I))
        self.expect(result).not_to_contain_text(re.compile(r"for selected team|against selected team", re.I))
        picker.select_option("for")
        self.assert_counts(2, 1, 0, 1)
        self.expect(rounds).to_have_count(1)
        self.choose_round(8)
        picker.select_option("against")
        self.assert_counts(2, 1, 0, 1)
        self.expect(rounds).to_have_count(0)
        self.expect(self.loc("#regulation-first-kill-proof")).to_be_hidden()
        self.expect(jump).to_be_hidden()

        historical.select_option("")
        gear.select_option("")
        team.select_option("Alternate Team")
        self.expect(picker).to_have_value("")
        self.assert_counts(3, 0, 1, 2)
        self.expect(rounds).to_have_count(3)
        choose_map.select_option("de_mirage")
        self.expect(team).to_have_value("")
        self.expect(self.loc("#first-kill-coverage")).to_be_hidden()
        self.expect(team.locator("option", has_text="Alternate Team")).to_have_count(0)
        team.select_option("Sample Team")
        self.assert_counts(2, 1, 0, 1)
        self.expect(rounds).to_have_count(2)
        self.choose_round(1)
        self.expect(result).to_contain_text(re.compile(r"for selected team.*historical CT", re.I))
        self.expect(self.loc("#selected-round")).to_contain_text("mirage-blue.dem")
        self.assert_quiet(after)
