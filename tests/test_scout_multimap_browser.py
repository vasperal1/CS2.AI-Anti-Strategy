"""Loopback Chromium QA for strictly one-map reports and replay projections."""

import os
import re
import unittest

from bobby.scout_extract import _projection_source
from bobby.scout_server import DEMO_MAGIC
from radar_browser_checks import ensure_local_traffic
from test_scout_batch_http import InjectedServer, fixture_round

CHROMIUM = os.environ.get("BOBBY_TEST_CHROMIUM")


def game_round(half, key, map_id, name, opponent, *, known=True, x=15):
    rnd = fixture_round(half, key=key, known=known)
    previous = "Sample Opponent"
    rnd.update(map=name, mapName=map_id, opponent=opponent)
    for option in rnd["teamOptions"]:
        if option["team"] == previous:
            option["team"] = opponent
    for person in rnd["roster"]:
        if person["team"] == previous:
            person["team"] = person["teamName"] = opponent
    patch = {"de_dust2": "14199", "de_mirage": "14201", "de_ancient": "14189", "de_anubis": "14191", "de_cache": "14191"}[map_id]
    projection = _projection_source(map_id, patch)
    config = projection["projectionConfig"]
    for player in rnd["moments"][0]["players"]:
        if player["team"] == previous:
            player["team"] = player["teamName"] = opponent
        player["x"] = x
        span = config["scale"] * config["referencePixels"]
        player["world"] = {"x": config["originX"] + span * x / 100,
                           "y": config["originY"] - span * player["y"] / 100,
                           "z": 128.5}
    rnd["source"].update(mapName=map_id, patchVersion=patch, **projection)
    return rnd


@unittest.skipUnless(CHROMIUM, "set BOBBY_TEST_CHROMIUM to opt into mixed-map browser tests")
class MultimapBrowserTests(unittest.TestCase):
    def test_mixed_map_batch_never_blends_and_each_view_uses_its_map_projection(self):
        from playwright.sync_api import expect, sync_playwright

        data = {
            b"a": [game_round(1, "a", "de_mirage", "Mirage", "Mirage Alpha", x=15)],
            b"b": [game_round(1, "b", "de_mirage", "Mirage", "Mirage Beta", known=False, x=15)],
            b"c": [game_round(1, "c", "de_ancient", "Ancient", "Ancient Opponent", x=75)],
        }
        decoded = []

        def analyzer(path, team):
            label = path.read_bytes()[-1:]
            decoded.append(label)
            return data[label]

        app = InjectedServer(analyzer)
        self.addCleanup(app.stop)
        with sync_playwright() as driver:
            browser = driver.chromium.launch(
                executable_path=CHROMIUM, headless=True,
                args=["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"],
            )
            try:
                page = browser.new_page(viewport={"width": 1250, "height": 850})
                errors, requests = [], []
                page.on("pageerror", lambda exc: errors.append(type(exc).__name__))
                page.on("request", lambda request: requests.append((request.method, request.url)))
                page.goto(app.origin + "/")
                expect(page.locator("#parser-status")).to_have_text("Local parser ready")
                page.locator("#demo-files").set_input_files([
                    {"name": "mirage-one.dem", "mimeType": "application/octet-stream", "buffer": DEMO_MAGIC + b"a"},
                    {"name": "mirage-two.dem", "mimeType": "application/octet-stream", "buffer": DEMO_MAGIC + b"b"},
                    {"name": "ancient-one.dem", "mimeType": "application/octet-stream", "buffer": DEMO_MAGIC + b"c"},
                ])
                expect(page.locator("#scout-button")).to_be_enabled()
                self.assertFalse(decoded)
                page.locator("#scout-button").click()
                expect(page.locator("#source-pill")).to_have_text("Real demos")
                map_picker = page.locator("#batch-map")
                team_picker = page.locator("#batch-team")
                rounds = page.locator("#round-list button")
                expect(map_picker).to_have_value("")
                expect(rounds).to_have_count(0)
                map_picker.select_option("de_mirage")
                expect(team_picker).to_have_value("")
                self.assertNotIn("Ancient Opponent", team_picker.locator("option").all_text_contents())
                team_picker.select_option("Sample Team")
                expect(rounds).to_have_count(2)
                expect(page.locator("#evidence-note")).to_contain_text(
                    re.compile(r"2 eligible.*1 classified.*1 unknown"))
                expect(page.locator("#replay-map")).to_have_text("Mirage")
                expect(page.locator("#viewer [role=img]")).to_have_attribute("aria-label", re.compile("Mirage"))
                expect(page.locator("#viewer [data-bobby-art]")).to_have_attribute("data-bobby-art", "aligned")
                marker = page.locator("#viewer [data-bobby-player-id] circle").first
                expect(marker).to_be_visible()
                self.assertLess(float(marker.get_attribute("cx")), 200,
                                "Mirage fixture did not use its normalized projection")
                expect(page.locator("#selected-round")).to_contain_text("mirage-one.dem")

                map_picker.select_option("de_ancient")
                expect(team_picker).to_have_value("")
                expect(rounds).to_have_count(0)
                self.assertNotIn("Mirage Alpha", team_picker.locator("option").all_text_contents())
                team_picker.select_option("Sample Team")
                expect(rounds).to_have_count(1)
                expect(page.locator("#evidence-note")).to_contain_text(
                    re.compile(r"1 eligible.*1 classified.*0 unknown"))
                expect(page.locator("#replay-map")).to_have_text("Ancient")
                expect(page.locator("#viewer [role=img]")).to_have_attribute("aria-label", re.compile("Ancient"))
                expect(page.locator("#viewer [data-bobby-art]")).to_have_attribute("data-bobby-art", "aligned")
                marker = page.locator("#viewer [data-bobby-player-id] circle").first
                expect(marker).to_be_visible()
                self.assertGreater(float(marker.get_attribute("cx")), 400,
                                   "Ancient fixture did not use its normalized projection")
                expect(page.locator("#selected-round")).to_contain_text("ancient-one.dem")

                self.assertEqual(decoded, [b"a", b"b", b"c"])
                self.assertEqual(sum(method == "POST" for method, _ in requests), 3)
                ensure_local_traffic(self, requests, app.origin + "/")
                self.assertEqual(page.url, app.origin + "/")
                self.assertEqual(len(page.context.pages), 1)
                self.assertEqual(errors, [])
            finally:
                browser.close()

    def test_contact_buttons_seek_exact_native_ticks_and_do_not_fabricate_positions(self):
        from playwright.sync_api import expect, sync_playwright

        rnd = game_round(1, "a", "de_mirage", "Mirage", "Fictional opponent")
        actor, second_attacker = rnd["roster"][:2]
        victim, second_victim = rnd["roster"][5:7]
        opening = rnd["moments"][0]["tick"]
        damage_tick, kill_tick, end = opening + 10, opening + 20, rnd["source"]["roundEndTick"]
        rnd["moments"].extend([
            {"id": "damage", "label": "First damage", "tick": damage_tick, "time": "+5.1 s", "players": []},
            {"id": "kills", "label": "Same-tick kills", "tick": kill_tick, "time": "+5.3 s", "players": []},
        ])

        def pinned(a, v, tick, moment, x):
            return {"tick": tick, "moment": moment, "weapon": "glock", "damageHealth": 27,
                    "attackerId": a["id"], "victimId": v["id"],
                    "attackerPosition": {"x": x, "y": 40, "positionSampleTick": tick,
                                         "positionSource": "parse_ticks_exact"},
                    "victimPosition": {"x": 50, "y": 40, "positionSampleTick": tick - 1,
                                       "positionSource": "parse_ticks_exact"}}

        rnd["contacts"] = {
            "coverage": {"damage": "observed", "kill": "observed", "finalKill": "observed"},
            "firstDamage": [pinned(actor, victim, damage_tick, "damage", 20)],
            "firstKill": [pinned(actor, victim, kill_tick, "kills", 20),
                          pinned(second_attacker, second_victim, kill_tick, "kills", 70)],
            "finalKills": [pinned(second_attacker, second_victim, end, rnd["moments"][1]["id"], 60),
                           pinned(actor, victim, end, "damage", 30)],  # tick/ID mismatch
        }
        app = InjectedServer(lambda path, team: [rnd])
        self.addCleanup(app.stop)
        with sync_playwright() as driver:
            browser = driver.chromium.launch(
                executable_path=CHROMIUM, headless=True,
                args=["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"],
            )
            try:
                page = browser.new_page()
                page.goto(app.origin + "/")
                expect(page.locator("#parser-status")).to_have_text("Local parser ready")
                page.locator("#demo-files").set_input_files({
                    "name": "fictional-contact.dem", "mimeType": "application/octet-stream",
                    "buffer": DEMO_MAGIC + b"contact fixture",
                })
                page.locator("#scout-button").click()
                expect(page.locator("#round-evidence")).to_have_js_property("open", False)
                page.locator("#round-evidence > summary").click()
                expect(page.locator("#contact-panel")).to_be_visible()
                expect(page.locator("#contact-evidence")).to_contain_text("order is not inferred")
                expect(page.locator("#round-evidence button:visible")).to_have_count(0)
                tick_text = page.locator("#viewer [data-bobby-tick]")
                damage = page.locator("[data-contact-kind=damage]")
                kills = page.locator("[data-contact-kind=kill]")
                final = page.locator("[data-contact-kind=finalKill]")
                expect(damage).to_have_count(1)
                expect(kills).to_have_count(1)
                expect(final).to_have_count(1)
                page.locator("[data-contact-group=damage] > summary").click()
                expect(page.locator("#round-evidence button:visible")).to_have_count(1)
                damage.click()
                expect(tick_text).to_have_text(f"Tick {damage_tick}")
                kill_group = page.locator("[data-contact-group=kill]")
                kill_group.locator("summary").click()
                expect(damage).to_be_hidden()
                expect(final).to_be_hidden()
                kills.click()
                expect(tick_text).to_have_text(f"Tick {kill_tick}")
                marker = page.locator("#viewer [data-contact-marker=attacker] circle")
                expect(page.locator("#viewer [data-bobby-art]")).to_have_attribute("data-bobby-art", "aligned")
                expect(marker).to_be_visible()
                first_x = float(marker.get_attribute("cx"))
                expect(page.locator("#viewer [data-contact-marker=victim]")).to_have_count(0)
                kill_group.locator("select").select_option(index=1)
                kills.click()
                expect(tick_text).to_have_text(f"Tick {kill_tick}")
                self.assertGreater(float(marker.get_attribute("cx")), first_x + 200)
                final_group = page.locator("[data-contact-group=finalKill]")
                final_group.locator("summary").click()
                expect(kills).to_be_hidden()
                final.click()
                final_group.locator("select").select_option(index=1)
                expect(final).to_have_count(0)
                expect(final_group).to_contain_text("Exact replay sample unavailable")
                expect(tick_text).to_have_text(f"Tick {end}")
                self.assertEqual(page.url, app.origin + "/")
            finally:
                browser.close()
