"""Independent loadout-setup card QA with fictional, native-shaped recordings."""

from hashlib import sha256
import os
import re
import unittest
from radar_browser_checks import ensure_no_new_api_activity

from bobby.scout_server import DEMO_MAGIC
from test_scout_batch_http import InjectedServer
from test_scout_first_kill_browser import contact, recording


CHROMIUM = os.environ.get("BOBBY_TEST_CHROMIUM")
SCRIPTED_DISPLAY_ALIAS = "Same display alias"
SETUPS = (
    ("LongA", "LongA", "Middle", "BombsiteB", "BombsiteB"),
    ("LongDoors", "LongDoors", "Middle", "BombsiteB", "BombsiteB"),
    ("CTSpawn", "CTSpawn", "CTSpawn", "CTSpawn", "CTSpawn"),
    ("TSpawn", "TSpawn", "TSpawn", "TSpawn", "TSpawn"),
)
KIT_COUNTS = {
    "full": (4, 5, 3, 1, 8),
    "strict_eco": (0, 0, 0, 0, 1),
    "mixed": (2, 4, 3, 1, 4),
    "not_applicable": (0, 1, 0, 1, 1),
}


def kit(side, bucket):
    if bucket == "unknown":
        return {"side": side, "classification": "unknown", "coverage": "incomplete",
                "reason": "Exact freeze-end kit unavailable",
                "counts": {"rosterPlayers": 5, "observedPlayers": 4, "completePlayers": 4}}
    rifles, armor, helmets, defuse, grenades = KIT_COUNTS[bucket]
    return {"side": side, "classification": bucket, "coverage": "complete", "reason": None,
            "counts": {"rosterPlayers": 5, "observedPlayers": 5, "completePlayers": 5,
                       "armoredRiflesOrHeavySnipers": rifles, "armorPlayers": armor,
                       "helmetPlayers": helmets, "kitPlayers": defuse if side == "CT" else 0,
                       "grenades": grenades}}


def decorate(rows, key, exact_team, *, gear, formations, unknown_setup=()):
    digest = sha256(DEMO_MAGIC + key.encode("ascii")).hexdigest()
    for row in rows:
        n, source = row["round"], row["source"]
        source.update(parser="demoparser2", parserVersion="fixture", demoSha256=digest, clockCheck="same_rate",
                      sourceRoundEvidence={"completedBeforeFreeze": n-1},
                      liveMatchStartTick=rows[0]["source"]["roundStartTick"], patchVersion="fixture")
        row["id"] = f"{digest}:r{n}"
        target = source["freezeEndTick"] + source["tickRate"] * 5
        source["snapshotTick"] = target
        side = next(v["side"] for v in row["teamOptions"] if v["team"] == exact_team)
        other_class = "mixed"
        main_class = "not_applicable" if n in (1, 13) else gear.get(n, "unknown")
        classifications = {s: main_class if s == side else other_class for s in ("CT", "T")}
        row["economy"] = {
            "ruleset": "freeze-loadout-v1", "source": "demoparser2.parse_ticks",
            "phase": source["roundPhase"], "tickClock": "demo", "sampleTick": source["freezeEndTick"],
            "intentInferred": False, "snapshotStatus": "read",
            "sides": {s: kit(s, classifications[s]) for s in ("CT", "T")},
        }
        selected = formations.get(n, SETUPS[0])
        i = 0
        points = []
        for j, actor in enumerate(row["roster"]):
            if actor["side"] == side:
                callout = None if n in unknown_setup and i == 0 else selected[i]
                i += 1
            else:
                callout = "OtherSidePlace"
            points.append({**actor, "isAlive": True, "nativeCallout": callout,
                           "callout": SCRIPTED_DISPLAY_ALIAS, "world": {"x": float(j), "y": 2., "z": 3.},
                           "x": 12 + j * 7, "y": 30 + j * 4})
        pin = f"tick-{target}"
        row["openingMoment"] = pin
        row["moments"].append({"id": pin, "label": "Native +5s", "tick": target, "time": "0:05", "players": points})
        row["moments"].sort(key=lambda m: m["tick"])
        for option in row["teamOptions"]:
            option.update(known=(option["side"] != side or n not in unknown_setup),
                          setup=SCRIPTED_DISPLAY_ALIAS)
        row.update(known=False, setup="Wrong top-level formation")
    return rows


def recordings():
    name = "Sample Team"
    dust = decorate(recording("a", 14), "a", name,
                    gear={2: "full", 3: "full", 4: "full", 7: "strict_eco", 8: "strict_eco", 9: "mixed", 14: "full"},
                    formations={2: SETUPS[0], 3: SETUPS[1], 7: SETUPS[2], 8: SETUPS[2], 14: SETUPS[3]},
                    unknown_setup=(4, 6))
    contact(dust[1], ["CT"])
    contact(dust[2], ["CT"])
    contact(dust[3], ["T"])
    near_name = decorate(recording("b", 2, names=("sample team", "Fictional Other Opponent")), "b", "sample team",
                         gear={2: "full"}, formations={2: SETUPS[2]})
    mirage = decorate(recording("c", 2, map_id="de_mirage"), "c", name,
                      gear={2: "full"}, formations={2: SETUPS[2]})
    return {"a": dust, "b": near_name, "c": mirage}


@unittest.skipUnless(CHROMIUM, "set BOBBY_TEST_CHROMIUM to verify the opening loadout scope card")
class LoadoutOpeningsBrowserTests(unittest.TestCase):
    def setUp(self):
        from playwright.sync_api import expect, sync_playwright

        self.expect = expect
        self.data = recordings()
        self.decoded = []
        self.requests = []
        self.errors = []

        def decode(path, team, *, mode="pistols"):
            self.assertIsNone(team)
            key = chr(path.read_bytes()[-1])
            self.decoded.append((key, mode))
            rows = self.data[key]
            return rows if mode == "regulation" else [row for row in rows if row["round"] in (1, 13)]

        app = InjectedServer(decode)
        self.addCleanup(app.stop)
        self.origin = app.origin + "/"
        pw = sync_playwright().start()
        self.addCleanup(pw.stop)
        browser = pw.chromium.launch(executable_path=CHROMIUM, headless=True,
                                     args=["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
        self.addCleanup(browser.close)
        self.page = browser.new_page(viewport={"width": 375, "height": 790},
                                     reduced_motion="reduce")
        self.page.set_default_timeout(6500)
        self.page.on("request", lambda req: self.requests.append((req.method, req.url)))
        self.page.on("pageerror", lambda err: self.errors.append(type(err).__name__))
        self.page.goto(self.origin)
        self.expect(self.loc("#parser-status")).to_have_text("Local parser ready")

    def loc(self, selector):
        return self.page.locator(selector)

    def submit(self, items, *, mode="regulation"):
        previous = len(self.decoded)
        edit = self.loc("#library-edit")
        if edit.is_visible() and edit.get_attribute("aria-expanded") == "false":
            edit.click()
        scope = self.loc("#scout-mode")
        if scope.input_value() != mode:
            scope.select_option(mode)
        self.loc("#demo-files").set_input_files([
            {"name": name, "mimeType": "application/octet-stream",
             "buffer": DEMO_MAGIC + key.encode("ascii")} for name, key in items
        ])
        self.expect(self.loc("#scout-button")).to_be_enabled()
        self.assertEqual(len(self.decoded), previous, "Choosing a file parsed it before Confirm")
        self.loc("#scout-button").click()
        self.expect(self.loc("#source-pill")).to_have_text("Real demo" if len(items) == 1 else "Real demos")
        self.expect(edit).to_have_attribute("aria-expanded", "false")

    def keyboard(self, control, key="Enter"):
        control.focus()
        self.expect(control).to_be_focused()
        self.page.keyboard.press(key)

    def more(self):
        more = self.loc("#regulation-filters")
        if not more.evaluate("(element) => element.open"):
            self.keyboard(more.locator(":scope > summary"))
        self.expect(more).to_have_js_property("open", True)

    def open_card(self):
        card = self.loc("#loadout-setups")
        if not card.evaluate("(element) => element.open"):
            self.keyboard(card.locator(":scope > summary"))
        self.expect(card).to_have_js_property("open", True)
        return card

    def check_quiet(self, before):
        ensure_no_new_api_activity(self, self.requests, self.origin, before)
        self.assertEqual(self.errors, [])
        self.assertEqual(self.page.url, self.origin)
        self.assertEqual(len(self.page.context.pages), 1)

    def scope_full(self, *, map_id="de_dust2", team="Sample Team", side="CT"):
        maps = self.loc("#batch-map")
        if maps.input_value() != map_id:
            maps.select_option(map_id)
        self.loc("#batch-team").select_option(team)
        self.more()
        self.loc("#regulation-side").select_option(side)
        self.loc("#regulation-economy").select_option("full")
        self.expect(self.loc("#loadout-setups")).to_be_visible()

    def assert_full_dust_counts(self):
        gear = self.loc("#loadout-setups-gear-coverage")
        result = self.loc("#loadout-setups-coverage")
        self.expect(gear).to_have_text("Freeze-end gear: 6 of 11 source rounds readable · 5 unknown.")
        self.expect(result).to_have_text("Rifle-heavy: 2 of 3 +5 s setups verified · 1 unknown.")

    def test_card_gates_exact_map_team_historical_side_and_readable_loadout(self):
        card = self.loc("#loadout-setups")
        self.expect(card).to_be_hidden()
        self.submit([("dust-primary.dem", "a")], mode="pistols")
        self.expect(card).to_be_hidden()
        self.submit([("dust-primary.dem", "a"), ("same-bytes-alias.dem", "a"),
                     ("case-alias-distinct.dem", "b"), ("mirage-same-team.dem", "c")])
        if self.page.evaluate("Boolean(window.crypto?.subtle)"):
            self.assertEqual(self.decoded,
                             [("a", "pistols"), ("a", "regulation"), ("b", "regulation"), ("c", "regulation")])
        self.expect(self.loc("#batch-source-list")).to_contain_text("Exact copy of dust-primary.dem")
        actions_start = len(self.requests)
        self.expect(card).to_be_hidden()
        self.loc("#batch-map").select_option("de_dust2")
        self.expect(card).to_be_hidden()
        self.loc("#batch-team").select_option("Sample Team")
        self.expect(card).to_be_hidden()
        self.more()
        side, loadout = self.loc("#regulation-side"), self.loc("#regulation-economy")
        loadout.select_option("full")
        self.expect(card).to_be_hidden()  # Both sides cannot produce one setup cohort.
        side.select_option("CT")
        self.expect(card).to_be_visible()
        self.expect(card).to_have_js_property("open", False)
        self.open_card()
        self.assert_full_dust_counts()
        finding = self.loc("#loadout-setups-finding")
        self.expect(finding).to_contain_text(re.compile(r"No single leading setup", re.I))
        self.expect(finding).not_to_contain_text(SCRIPTED_DISPLAY_ALIAS)
        self.expect(finding).not_to_contain_text(re.compile("dominant|most observed", re.I))

        loadout.select_option("strict_eco")
        self.open_card()
        self.expect(finding).to_contain_text(re.compile(r"CTSpawn|CT Spawn"))
        self.expect(self.loc("#loadout-setups-caveat")).to_contain_text(re.compile(r"not|one recording|within", re.I))
        loadout.select_option("unknown")
        self.expect(card).to_be_hidden()  # The unknown denominator is visible only from a readable kit.
        loadout.select_option("not_applicable")
        self.expect(card).to_be_hidden()
        loadout.select_option("full")

        side.select_option("T")
        self.open_card()
        self.expect(finding).to_contain_text(re.compile(r"TSpawn|T Spawn"))
        self.expect(self.loc("#regulation-round option")).to_have_count(1)
        self.expect(self.loc("#regulation-round option").first).to_contain_text(re.compile(r"^R14\b"))
        side.select_option("CT")
        self.loc("#batch-team").select_option("sample team")
        self.open_card()
        self.expect(finding).to_contain_text(re.compile(r"CTSpawn|CT Spawn"))
        self.expect(self.loc("#regulation-round option")).to_have_count(1)
        self.expect(self.loc("#selected-round")).to_contain_text("case-alias-distinct.dem")
        self.loc("#batch-map").select_option("de_mirage")
        self.expect(self.loc("#batch-team")).to_have_value("")
        self.expect(card).to_be_hidden()
        self.loc("#batch-team").select_option("Sample Team")
        self.open_card()
        self.expect(finding).to_contain_text(re.compile(r"CTSpawn|CT Spawn"))
        self.expect(self.loc("#regulation-round option")).to_have_count(1)
        self.expect(self.loc("#selected-round")).to_contain_text("mirage-same-team.dem")
        self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), 375)
        self.check_quiet(actions_start)

    def test_first_kill_filter_keeps_scope_counts_and_exact_example_returns_to_its_origin(self):
        self.submit([("local-dust.dem", "a"), ("case-variant-same-round.dem", "b")])
        # Both recordings contain the same R2 and numeric +5 tick. The
        # example still has to resolve to the original exact team/capture.
        self.assertEqual(self.data["a"][1]["source"]["snapshotTick"], self.data["b"][1]["source"]["snapshotTick"])
        requests_before = len(self.requests)
        self.scope_full()
        self.open_card()
        self.assert_full_dust_counts()
        self.expect(self.loc("#loadout-setups-finding")).to_contain_text(re.compile("No single leading setup", re.I))
        filter_ = self.loc("#regulation-first-kill")
        action = self.loc("#loadout-setups-example")
        note = self.loc("#loadout-setups-example-note")
        self.expect(action).to_be_visible()
        self.expect(action).to_be_enabled()
        filter_.select_option("against")
        self.open_card()
        self.assert_full_dust_counts()
        self.expect(filter_).to_have_value("against")
        self.expect(self.loc("#regulation-round option")).to_have_count(1)
        self.expect(self.loc("#regulation-round option").first).to_contain_text(re.compile(r"^R4\b"))
        self.assertTrue(action.is_disabled() or not action.is_visible(), "An excluded source kept an active +5 jump")
        self.expect(note).to_contain_text(re.compile(r"first.kill|filtered|visible round", re.I))

        filter_.select_option("for")
        self.open_card()
        self.assert_full_dust_counts()
        self.expect(action).to_be_visible()
        self.expect(action).to_be_enabled()
        self.expect(self.loc("#regulation-round option")).to_have_count(2)
        self.keyboard(action)
        self.expect(filter_).to_have_value("for")
        self.expect(self.loc("#selected-round")).to_contain_text("local-dust.dem")
        found = re.search(r"\bRound (2|3)\b", self.loc("#selected-round").inner_text())
        self.assertIsNotNone(found, "Example moved outside the verified kit cohort")
        number = int(found.group(1))
        source = self.data["a"][number-1]["source"]
        tick = source["freezeEndTick"] + 320
        self.assertEqual(tick, source["snapshotTick"])
        self.expect(self.loc("#viewer [data-bobby-tick]")).to_have_text(f"Tick {tick}")
        self.expect(self.loc("#viewer [aria-current=step]")).to_have_attribute("data-bobby-moment", f"tick-{tick}")
        self.expect(self.loc("#replay-heading")).to_be_focused()
        back = self.loc("#replay-back-evidence")
        self.expect(back).to_be_visible()
        self.keyboard(back)
        self.expect(action).to_be_focused()
        self.expect(filter_).to_have_value("for")
        self.expect(self.loc("#viewer [data-bobby-tick]")).to_have_text(f"Tick {tick}")
        self.assert_full_dust_counts()
        self.check_quiet(requests_before)
