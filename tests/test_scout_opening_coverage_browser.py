"""Private synthetic browser contract for the separate +10s and measured OT notes.

No real recordings, actor IDs, source paths or clipboard access. The importer is
real loopback HTTP with a fixture decoder; Chromium is opt-in via the usual
BOBBY_TEST_CHROMIUM setting.
"""

import copy
import os
import re
import unittest
from radar_browser_checks import ensure_no_new_api_activity

from bobby.scout_server import DEMO_MAGIC
from test_scout_batch_http import InjectedServer, fixture_round
from test_scout_overtime_http import observed_rounds
from test_scout_regulation_http import regulation_rounds


CHROMIUM = os.environ.get("BOBBY_TEST_CHROMIUM")


def setup_view(*, target, pin, place, native, alive, damage):
    dead = 5 - alive
    relation = ("not_established" if damage is None else "before_snapshot" if damage < target
                else "after_snapshot" if damage > target else "at_snapshot")
    return {
        "offsetSeconds": 10, "targetTick": target, "tickClock": "demo",
        "sampleTick": target, "moment": pin, "status": "observed", "known": True,
        "reason": None, "setup": f"{alive} {place}",
        "labels": [{"callout": place, "nativeCallout": native, "count": alive}],
        "counts": {"roster": 5, "alive": alive, "dead": dead, "labeled": alive, "unknown": 0},
        "firstOpposingDamage": {"relation": relation, "tick": damage,
                                "moment": None if damage is None else f"tick-{damage}"},
    }


def with_snapshots(row, *, requested="valid"):
    src = row["source"]
    freeze, score = src["freezeEndTick"], src["roundEndTick"]
    src["tickRate"] = 64
    census, target = freeze + 320, freeze + 640
    src["snapshotTick"] = census
    src["scoreEndTick"] = score
    first = row["moments"][0]
    start = {"id": f"tick-{freeze}", "label": "Freeze end", "tick": freeze,
             "time": "0:00", "players": first["players"]}
    actors = [{**p, "isAlive": True, "nativeCallout": "MidDoors", "callout": "Mid Doors"}
              for p in first["players"]]
    five = {"id": f"tick-{census}", "label": "+5 seconds", "tick": census,
            "time": "0:05", "players": actors}
    row["openingMoment"] = five["id"]
    row["setup"] = "5 Mid Doors"
    for option in row["teamOptions"]:
        option["setup"] = "5 Mid Doors"
        option["known"] = True
    damage_tick = target - 14
    damage = {"id": f"tick-{damage_tick}", "label": "First opposing damage", "tick": damage_tick,
              "time": "0:10", "players": actors}
    at_ten = []
    for side, place, native, alive in (("CT", "CT Spawn", "CTSpawn", 3), ("T", "B Doors", "BDoors", 5)):
        at_ten.extend({**actor, "nativeCallout": native, "callout": place}
                      for actor in [p for p in actors if p["side"] == side][:alive])
        value = setup_view(target=target, pin=f"tick-{target}", place=place,
                           native=native, alive=alive, damage=damage_tick)
        next(c for c in row["teamOptions"] if c["side"] == side)["setupSnapshots"] = [value]
    row["setupSnapshots"] = copy.deepcopy(next(
        v["setupSnapshots"] for v in row["teamOptions"] if v["side"] == row["side"]
    ))
    opening = {"id": f"tick-{target}", "label": "Setup snapshot at +10s", "tick": target,
               "time": "0:10", "players": at_ten}
    row["moments"] = [start, five, damage, opening, row["moments"][-1]]
    victim, attacker = [next(p for p in actors if p["side"] == s) for s in ("CT", "T")]
    row["contacts"] = {"coverage": {"damage": "observed", "kill": "unknown"},
                       "firstDamage": [{"id": "one-damage", "kind": "damage", "tick": damage_tick,
                                        "attackerId": attacker["id"], "victimId": victim["id"],
                                        "moment": damage["id"]}]}
    if requested == "unverified-contact":
        row["contacts"]["coverage"]["damage"] = "unknown"
        for group in [row, *row["teamOptions"]]:
            group["setupSnapshots"][0]["firstOpposingDamage"] = {
                "relation": "not_established", "tick": None, "moment": None,
            }
    if requested == "forged-contact":
        for group in [row, *row["teamOptions"]]:
            group["setupSnapshots"][0]["firstOpposingDamage"] = {
                "relation": "after_snapshot", "tick": damage_tick, "moment": damage["id"],
            }
    if requested in ("missing", "wrong-clock", "score-boundary", "wrong-moment"):
        for group in [row, *row["teamOptions"]]:
            snap = group["setupSnapshots"][0]
            if requested == "missing":
                snap.update(sampleTick=None, moment=None, status="unknown", known=False,
                            reason="exact_snapshot_unavailable", setup="Unknown", labels=[],
                            counts={"roster": 5, "alive": None, "dead": None, "labeled": None, "unknown": None},
                            firstOpposingDamage={"relation": "not_established", "tick": None, "moment": None})
            elif requested == "wrong-clock":
                snap["tickClock"] = "server"
            elif requested == "wrong-moment":
                snap["moment"] = five["id"]
        if requested == "missing":
            row["moments"].remove(opening)
        if requested == "score-boundary":
            src["roundEndTick"] = src["scoreEndTick"] = target
            row["moments"] = row["moments"][:-1]
    return row


@unittest.skipUnless(CHROMIUM, "set BOBBY_TEST_CHROMIUM for local opening coverage UI")
class OpeningCoverageBrowserTests(unittest.TestCase):
    def open_page(self, datasets, *, mobile=False, response_overrides=None, defer_hash=False):
        from playwright.sync_api import expect, sync_playwright

        self.expect = expect
        self.decoded = []
        self.errors = []
        self.requests = []

        def decode(path, _team, *, mode="pistols"):
            key = chr(path.read_bytes()[-1])
            self.decoded.append((key, mode))
            return datasets[key](mode)

        server = InjectedServer(decode)
        self.addCleanup(server.stop)
        self.origin = server.origin
        pw = sync_playwright().start()
        self.addCleanup(pw.stop)
        browser = pw.chromium.launch(executable_path=CHROMIUM, headless=True,
                                     args=["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
        self.addCleanup(browser.close)
        page = browser.new_page(viewport={"width": 390 if mobile else 1250, "height": 840},
                                reduced_motion="reduce")
        page.on("request", lambda req: self.requests.append((req.method, req.url)))
        page.on("pageerror", lambda error: self.errors.append(type(error).__name__))
        if defer_hash:
            page.add_init_script("""(() => {
              window.__scoutFixtureHashGate = [];
              const nativeDigest = crypto.subtle.digest.bind(crypto.subtle);
              Object.defineProperty(crypto.subtle, "digest", {value(...args) {
                return new Promise((resolve, reject) => {
                  window.__scoutFixtureHashGate.push(() => nativeDigest(...args).then(resolve, reject));
                });
              }});
            })();""")
        if response_overrides:
            import json

            def tamper(route):
                res = route.fetch()
                self.assertEqual(res.status, 200)
                payload = res.json()
                key = payload["sourceName"].split("-")[1][0]
                if key in response_overrides:
                    response_overrides[key](payload)
                route.fulfill(response=res, body=json.dumps(payload))
            page.route(server.origin + "/api/scout", tamper)
        page.goto(server.origin + "/")
        expect(page.locator("#parser-status")).to_have_text("Local parser ready")
        expect(page.locator("#scout-mode")).to_have_value("pistols")
        return page

    def submit(self, page, keys, *, scope="pistols"):
        prior = len(self.decoded)
        edit = page.locator("#library-edit")
        if edit.is_visible() and edit.get_attribute("aria-expanded") == "false":
            edit.click()
        self.expect(page.locator("#library-settings")).to_be_visible()
        selector = page.locator("#scout-mode")
        if selector.input_value() != scope:
            selector.select_option(scope)
        page.locator("#demo-files").set_input_files([
            {"name": f"recording-{key}.dem", "mimeType": "application/octet-stream",
             "buffer": DEMO_MAGIC + key.encode("ascii")} for key in keys
        ])
        self.expect(page.locator("#result-panel")).to_be_hidden()
        self.expect(page.locator("#scout-button")).to_be_enabled()
        self.assertEqual(len(self.decoded), prior, "selection decoded files without Confirm")
        final_name = f"recording-{keys[-1]}.dem"
        with page.expect_response(lambda res: res.url == self.origin + "/api/scout" and
                                  res.request.headers.get("x-bobby-demo-name") == final_name) as posted:
            page.locator("#scout-button").click()
        self.assertEqual(posted.value.status, 200)
        imported = page.locator("#batch-source-list li").filter(has_text=final_name)
        self.expect(imported).to_contain_text(re.compile(r"Parsed|Imported", re.I))
        self.expect(page.locator("#source-pill")).to_have_text("Real demos" if len(keys) > 1 else "Real demo")
        self.expect(edit).to_be_visible()
        self.expect(edit).to_have_attribute("aria-expanded", "false")
        self.assertEqual(self.decoded[prior:], [(key, scope) for key in keys])

    def assert_local_and_quiet(self, page, post_load):
        self.assertEqual(page.url, self.origin + "/")
        self.assertEqual(len(page.context.pages), 1)
        self.assertEqual(self.errors, [])
        ensure_no_new_api_activity(self, self.requests, self.origin + "/", post_load)

    def test_scope_change_during_pending_file_inventory_does_not_disable_scout(self):
        def fixture(mode):
            return (regulation_rounds(4) if mode == "regulation" else [fixture_round(1)])

        page = self.open_page({"q": fixture}, defer_hash=True)
        confirm = page.locator("#scout-button")
        scope = page.locator("#scout-mode")
        page.locator("#demo-files").set_input_files({
            "name": "fictional-pending-inventory.dem", "mimeType": "application/octet-stream",
            "buffer": DEMO_MAGIC + b"q",
        })
        page.wait_for_function("window.__scoutFixtureHashGate.length === 1", timeout=5000)
        self.expect(page.locator("#selection-meta")).to_contain_text("Checking")
        self.expect(confirm).to_be_disabled()
        scope.select_option("regulation")
        self.expect(scope).to_have_value("regulation")
        self.expect(confirm).to_be_disabled()
        self.assertEqual(self.decoded, [])
        self.assertFalse(any(method == "POST" for method, _ in self.requests))

        page.evaluate("() => window.__scoutFixtureHashGate.shift()()")
        self.expect(page.locator("#selection-meta")).to_contain_text("Individual files")
        self.expect(confirm).to_be_enabled()
        self.expect(page.locator("#result-panel")).to_be_hidden()
        self.assertEqual(self.decoded, [])
        self.assertFalse(any(method == "POST" for method, _ in self.requests))

        confirm.click()
        self.expect(page.locator("#regulation-browser")).to_be_visible()
        self.expect(page.locator("#regulation-round option")).to_have_count(4)
        self.expect(page.locator("#library-summary")).to_contain_text("Regulation")
        self.assertEqual(self.decoded, [("q", "regulation")])
        self.assertEqual([(method, url) for method, url in self.requests if method == "POST"],
                         [("POST", self.origin + "/api/scout")])
        self.assert_local_and_quiet(page, len(self.requests))

    def test_plus_ten_exact_seek_historical_side_and_plus_five_unchanged(self):
        page = self.open_page({"v": lambda _mode: [with_snapshots(fixture_round(1)),
                                                    with_snapshots(fixture_round(2, "T"))]},
                              mobile=True)
        self.submit(page, "v")
        before = len(self.requests)
        details = page.locator("#setup-snapshot-details")
        self.expect(details).to_be_visible()
        self.expect(details).to_have_js_property("open", False)
        self.expect(page.locator("#round-evidence")).to_have_js_property("open", False)
        self.expect(page.locator("#round-story")).to_contain_text("5 Mid Doors")
        self.expect(page.locator("#round-story")).not_to_contain_text("3 CT Spawn")
        self.expect(page.locator("#copy-prep-brief")).to_be_visible()
        tick = page.locator("#viewer [data-bobby-tick]")
        expected = with_snapshots(fixture_round(1))["setupSnapshots"][0]
        self.expect(tick).to_contain_text(str(expected["targetTick"] - 320))
        details.locator("summary").focus()
        page.keyboard.press("Enter")
        self.expect(details).to_have_js_property("open", True)
        self.expect(page.locator("#setup-snapshot-readout")).to_contain_text("3 CT Spawn")
        self.expect(details).to_contain_text(re.compile(r"2 (?:recorded )?dead", re.I))
        self.expect(page.locator("#setup-snapshot-contact")).to_contain_text(
            re.compile(r"before|earlier", re.I))
        self.expect(page.locator("#setup-snapshot-jump")).to_have_count(1)
        page.locator("#setup-snapshot-jump").focus()
        page.keyboard.press("Enter")
        self.expect(tick).to_contain_text(str(expected["targetTick"]))
        self.expect(page.locator("#viewer [aria-current=step]")).to_have_attribute(
            "data-bobby-moment", expected["moment"])
        self.expect(page.locator("#copy-prep-brief")).to_be_visible()
        self.expect(page.locator("#round-story")).to_contain_text("5 Mid Doors")
        self.expect(page.locator("#round-evidence")).to_have_js_property("open", False)

        page.locator("#route-details > summary").click()
        page.locator("#route-team").select_option("T")
        self.expect(page.locator("#setup-snapshot-readout")).to_contain_text("5 B Doors")
        self.expect(details).not_to_contain_text("3 CT Spawn")
        page.locator("#setup-snapshot-jump").click()
        self.expect(tick).to_contain_text(str(expected["targetTick"]))
        self.expect(page.locator("#selected-round")).to_contain_text(re.compile(r"Round 1\b"))
        self.assert_local_and_quiet(page, before)

    def test_unreadable_forged_or_nonlive_plus_ten_does_not_label_or_seek(self):
        variants = {"m": "missing", "c": "wrong-clock", "n": "score-boundary", "k": "wrong-moment",
                    "u": "unverified-contact", "f": "forged-contact"}
        page = self.open_page({
            location: (lambda _mode, variant=variant:
                       [with_snapshots(fixture_round(1), requested=variant)])
            for location, variant in variants.items()
        })
        for key, variant in variants.items():
            with self.subTest(variant=variant):
                self.submit(page, key)
                before = len(self.requests)
                details = page.locator("#setup-snapshot-details")
                contact = page.locator("#setup-snapshot-contact")
                if variant in ("unverified-contact", "forged-contact"):
                    self.expect(details).to_be_visible()
                    if not details.evaluate("(node) => node.open"):
                        details.locator("summary").click()
                    self.expect(page.locator("#setup-snapshot-readout")).to_contain_text("3 CT Spawn")
                    self.expect(page.locator("#setup-snapshot-jump")).to_be_visible()
                    self.expect(contact).to_be_hidden()
                    self.expect(contact).to_have_text("")
                    self.expect(contact).not_to_contain_text(re.compile(r"before|after|earlier|later", re.I))
                else:
                    self.expect(details).to_be_hidden()
                    self.expect(page.locator("#setup-snapshot-jump")).to_be_hidden()
                    page.locator("#round-evidence > summary").click()
                    note = page.locator("#pistol-snapshot-status")
                    self.expect(note).to_be_visible()
                    self.expect(note).not_to_contain_text("3 CT Spawn")
                    self.expect(note).to_contain_text(re.compile(r"unknown|not verified|unavailable|no live", re.I))
                self.expect(page.locator("#round-story")).to_contain_text("5 Mid Doors")
                self.assert_local_and_quiet(page, before)

    def test_overtime_positive_only_one_recording_note_no_round_or_seek(self):
        def dataset(mode):
            return (observed_rounds() if mode == "regulation" else
                    [fixture_round(1), fixture_round(2, "T")])

        def early(_mode):
            rows = regulation_rounds(19, complete=True)
            for row in rows:
                row.update(map="Mirage", mapKey="de_mirage")
                row["source"].update(mapName="de_mirage", projection="mirage-world-northup-v1")
            return rows

        page = self.open_page({"v": dataset, "e": early})
        self.submit(page, "v")
        overtime = page.locator("[data-overtime-observed]")
        self.expect(overtime).to_have_count(0)
        self.submit(page, "ve", scope="regulation")
        before = len(self.requests)
        map_picker = page.locator("#batch-map")
        self.expect(map_picker).to_have_value("")
        self.expect(overtime).to_have_count(0)
        map_picker.select_option("de_dust2")
        self.expect(overtime).to_have_count(1)
        coverage = page.locator("#regulation-coverage")
        self.expect(coverage).to_have_js_property("open", False)
        before_tick = page.locator("#viewer [data-bobby-tick]").inner_text()
        coverage.locator("summary").click()
        self.expect(overtime).to_be_visible()
        self.expect(overtime).to_contain_text(re.compile(r"overtime (?:was )?(?:observed|detected|recorded)", re.I))
        self.expect(overtime).to_contain_text(re.compile(r"not included", re.I))
        self.expect(overtime.locator("..")).to_contain_text(re.compile(r"24 verified regulation rounds", re.I))
        self.expect(overtime.locator("button,a,[role=button],[tabindex]")).to_have_count(0)
        self.expect(page.locator("#viewer [data-bobby-tick]")).to_have_text(before_tick)
        selector = page.locator("#regulation-round")
        self.expect(selector.locator("option")).to_have_count(24)
        self.expect(selector.locator("option").last).to_contain_text(re.compile(r"\bR24\b"))
        self.expect(selector.locator("option", has_text=re.compile(r"\bR25\b|overtime", re.I))).to_have_count(0)
        self.assertNotIn(str(observed_rounds()[-1]["source"]["overtimeCoverage"]["evidence"]["freezeEndTick"]),
                         page.locator("#viewer").inner_text())
        map_picker.select_option("de_mirage")
        self.expect(overtime).to_have_count(0)
        self.expect(selector.locator("option")).to_have_count(19)
        map_picker.select_option("de_dust2")
        self.expect(overtime).to_have_count(1)
        self.assert_local_and_quiet(page, before)

    def test_unknown_and_forged_overtime_do_not_become_positive_or_negative_claims(self):
        def unknown(_mode):
            rows = observed_rounds()
            for row in rows:
                row["source"]["overtimeCoverage"] = {
                    "state": "not_established",
                    "reason": "contiguous_native_overtime_boundary_unverified",
                    "evidence": None,
                }
            return rows

        def forged(_mode):
            rows = observed_rounds()
            rows[-1]["source"]["overtimeCoverage"]["evidence"]["nativeProperty"] = "game_phase"
            return rows

        def tamper(payload):
            flag = payload["recording"]["coverage"]["overtimeCoverage"]
            self.assertEqual(flag["state"], "observed", "Fixture must pass the actual server before response test")
            flag["evidence"]["regulationScoreEndTick"] -= 1

        def raw_round_only(payload):
            note = payload["recording"].pop("coverage")["overtimeCoverage"]
            payload["rounds"][-1]["source"]["overtimeCoverage"] = note

        page = self.open_page({
            "u": unknown, "f": forged, "l": lambda _mode: regulation_rounds(24, complete=True),
            "x": lambda _mode: observed_rounds(), "r": lambda _mode: observed_rounds(),
        }, response_overrides={"x": tamper, "r": raw_round_only})
        for key in "uflxr":
            with self.subTest(key=key):
                self.submit(page, key, scope="regulation")
                before = len(self.requests)
                regulation = page.locator("#regulation-coverage")
                if not regulation.evaluate("(node) => node.open"):
                    regulation.locator("summary").click()
                self.expect(page.locator("[data-overtime-observed]")).to_have_count(0)
                self.expect(regulation).not_to_contain_text(re.compile(
                    r"no overtime|overtime did not occur|overtime not played|overtime (?:was )?(?:observed|detected|recorded)", re.I))
                self.expect(page.locator("#regulation-round option")).to_have_count(24)
                self.assert_local_and_quiet(page, before)
