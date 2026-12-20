"""Local Chromium tests for five-map isolation and patch-independent overviews."""

import os
import re
import unittest

from radar_browser_checks import ensure_local_traffic, radar_fetch
from bobby.scout_server import DEMO_MAGIC
from bobby.scout_extract import _projection_source
from test_scout_batch_http import InjectedServer
from test_scout_multimap_browser import game_round


CHROMIUM = os.environ.get("BOBBY_TEST_CHROMIUM")
MAPS = (
    (b"a", "de_dust2", "Dust II"),
    (b"b", "de_mirage", "Mirage"),
    (b"c", "de_ancient", "Ancient"),
    (b"d", "de_cache", "Cache"),
    (b"e", "de_anubis", "Anubis"),
)
CONFIG = {
    "de_dust2": ("14199", -2476, 3239, 4.4, "verified"),
    "de_mirage": ("14201", -3230, 1713, 5, "verified"),
    "de_ancient": ("14189", -2953, 2164, 5, "verified"),
    "de_cache": ("14191", -2000, 3250, 5.5, "candidate"),
    "de_anubis": ("14191", -2796, 3328, 5.22, "candidate"),
}


def candidate_round(letter, map_id, name, *, profile_ready=True):
    key = letter.decode("ascii")
    round_row = game_round(1, key, map_id, name, f"Only {name} Opponent")
    pattern = f"{name} fictional setup"
    round_row["setup"] = round_row["teamOptions"][0]["setup"] = pattern
    checked_patch, x0, y0, scale, mode = CONFIG[map_id]
    source = round_row["source"]
    patch = checked_patch if profile_ready else "14166"
    source.update(patchVersion=patch, **_projection_source(map_id, patch))
    opening = round_row["moments"][0]
    status = "candidate_projected" if mode == "candidate" else "projected"
    for p in opening["players"]:
        p["projectionStatus"] = status
        p["world"] = {"x": x0 + 0.2 * 1024 * scale, "y": y0 - 0.2 * 1024 * scale, "z": 1608.125}
        # Same exact XY on both builds; only the review note may differ.
        p["x"] = p["y"] = 20
    outside = {"id": f"{key}-outside", "label": "Outside overview fixture", "time": "+6 s",
               "tick": opening["tick"] + 64,
               "players": [{**p, "x": None, "y": None,
                            "projectionStatus": "outside_overview",
                            "world": {"x": x0 - 1, "y": y0 - 50, "z": 1608.125}}
                           for p in opening["players"]]}
    round_row["moments"].insert(1, outside)
    actor, victim = round_row["roster"][0], round_row["roster"][5]
    round_row["contacts"] = {
        "coverage": {"damage": "observed", "kill": "none_observed", "finalKill": "none_observed"},
        "firstDamage": [{"id": "fictional-contact", "tick": outside["tick"], "moment": outside["id"],
                         "attackerId": actor["id"], "victimId": victim["id"], "damageHealth": 17,
                         "attackerPosition": {**outside["players"][0], "positionSource": "parse_ticks_exact",
                                              "positionSampleTick": outside["tick"]}}],
        "firstKill": [], "finalKills": [],
    }
    return round_row


@unittest.skipUnless(CHROMIUM, "set BOBBY_TEST_CHROMIUM for candidate map browser coverage")
class CandidateMapBrowserTests(unittest.TestCase):
    def setUp(self):
        self.records = {marker: candidate_round(marker, map_id, name) for marker, map_id, name in MAPS}
        self.records.update({marker.upper(): candidate_round(marker, map_id, name, profile_ready=False)
                             for marker, map_id, name in MAPS})

    def test_five_map_batch_separate_and_unprojectable_native_events_remain_seekable(self):
        from playwright.sync_api import expect, sync_playwright

        parsed = []
        def analyze(path, team):
            marker = path.read_bytes()[-1:]
            parsed.append(marker)
            return [self.records[marker]]

        app = InjectedServer(analyze)
        self.addCleanup(app.stop)
        with sync_playwright() as driver:
            browser = driver.chromium.launch(
                executable_path=CHROMIUM, headless=True,
                args=["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"],
            )
            try:
                page = browser.new_page(viewport={"width": 1200, "height": 850})
                page.set_default_timeout(5500)
                errors, traffic = [], []
                page.on("pageerror", lambda e: errors.append(type(e).__name__))
                page.on("request", lambda req: traffic.append((req.method, req.url)))
                page.goto(app.origin + "/")
                expect(page.locator("#parser-status")).to_have_text("Local parser ready")
                files = page.locator("#demo-files")
                scout = page.locator("#scout-button")

                def uploaded(marker, filename):
                    return {"name": filename, "mimeType": "application/octet-stream", "buffer": DEMO_MAGIC + marker}

                origin = app.origin + "/"
                maps = page.locator("#batch-map")
                team = page.locator("#batch-team")
                rounds = page.locator("#round-list button")
                viewer = page.locator("#viewer .bobby-viewer")
                tick_text = page.locator("#viewer [data-bobby-tick]")
                marker_pin = page.locator("#viewer [data-bobby-player-id]")
                canvas = page.locator("#viewer .bobby-viewer__schematic")
                asset = canvas.locator("image")
                original_art = {}
                self.assertEqual(parsed, [])
                for checked in (True,False):
                    if not checked:
                        page.locator("#library-edit").click()
                    files.set_input_files([uploaded(marker if checked else marker.upper(),
                                                    f"{'reviewed' if checked else 'reference'}-{map_id}.dem")
                                           for marker, map_id, _ in MAPS])
                    expect(scout).to_be_enabled()
                    self.assertEqual(len(parsed), 0 if checked else 5, "Selection bypassed explicit confirmation")
                    scout.click()
                    expect(page.locator("#source-pill")).to_have_text("Real demos")
                    expect(maps).to_have_value("")
                    expect(rounds).to_have_count(0)
                    self.assertEqual(set(maps.locator("option").evaluate_all("(els) => els.map(e=>e.value)")),
                                     {"", *(key for _, key, _ in MAPS)})
                    for marker, map_id, name in MAPS:
                        with self.subTest(map=map_id, checked_alignment=checked):
                            maps.select_option(map_id)
                            expect(team).to_have_value("")
                            expect(rounds).to_have_count(0)
                            options = team.locator("option").all_text_contents()
                            self.assertIn(f"Only {name} Opponent", options)
                            for _, other_id, other_name in MAPS:
                                if other_id != map_id:
                                    self.assertNotIn(f"Only {other_name} Opponent", options)
                            team.select_option("Sample Team")
                            expect(rounds).to_have_count(1)
                            expect(page.locator("#finding")).to_contain_text(f"{name} fictional setup")
                            expect(page.locator("#evidence-note")).to_contain_text(
                                re.compile(r"1 eligible.*1 classified.*0 unknown", re.I))
                            expect(page.locator("#replay-map")).to_have_text(name)
                            expect(viewer).to_have_attribute("data-bobby-art", "aligned" if checked else "overview-unverified")
                            expect(canvas).to_be_visible()
                            expect(asset).to_have_count(1)
                            art_url = asset.get_attribute("href")
                            self.assertTrue(art_url.startswith("blob:" + origin))
                            if checked:
                                original_art[map_id] = art_url
                                self.assertEqual(len(set(original_art.values())), len(original_art), "Maps share a wrong asset")
                                expect(viewer).to_have_attribute("data-bobby-projection", CONFIG[map_id][-1])
                                expect(viewer).to_have_attribute("data-bobby-space", "present")
                                self.assertGreater(marker_pin.count(), 0)
                            else:
                                self.assertEqual(art_url, original_art[map_id], "Unreviewed build changed the map image")
                                expect(viewer).to_have_attribute("data-bobby-projection", "overview")
                                expect(viewer).to_have_attribute("data-bobby-space", "present")
                                self.assertGreater(marker_pin.count(), 0)
                                note = page.locator("#radar-diagnostic")
                                expect(note).to_have_attribute("data-dot-state", "build-unverified")
                                expect(note).to_contain_text("overview alignment unverified for this patch")
                            if not page.locator("#round-evidence").evaluate("e => e.open"):
                                page.locator("#round-evidence > summary").click()
                            page.locator("[data-contact-group=damage] > summary").click()
                            page.locator("[data-contact-kind=damage]").click()
                            target = self.records[marker if checked else marker.upper()]["moments"][1]
                            expect(tick_text).to_have_text(f"Tick {target['tick']}")
                            expect(page.locator("#viewer [aria-current=step]")).to_have_attribute(
                                "data-bobby-moment", target["id"])
                            expect(canvas).to_be_visible()
                            expect(asset).to_have_attribute("href", art_url)
                            if checked and CONFIG[map_id][-1] == "candidate":
                                expect(viewer).to_have_attribute("data-bobby-space", "outside")
                            expect(marker_pin).to_have_count(0)
                            expect(page.locator("[data-contact-marker]")).to_have_count(0)
                self.assertEqual(parsed, [marker for marker, _, _ in MAPS] +
                                 [marker.upper() for marker, _, _ in MAPS])
                self.assertEqual(sum(method == "POST" for method, _ in traffic), 10)
                self.assertEqual([url for method, url in traffic if radar_fetch(method, url, origin)],
                                 [origin + "radar/" + k.removeprefix("de_") + "-1024.png" for _, k, _ in MAPS])
                ensure_local_traffic(self, traffic, origin)
                self.assertEqual(page.url, app.origin + "/")
                self.assertEqual(errors, [])
            finally:
                browser.close()
