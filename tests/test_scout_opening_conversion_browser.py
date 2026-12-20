"""Private loopback opening conversion UI exclusions, with wholly fictional data."""
from hashlib import sha256
import os
import unittest

from bobby.scout_server import DEMO_MAGIC
from test_scout_batch_http import InjectedServer
from test_scout_regulation_http import regulation_rounds

CHROMIUM = os.environ.get("BOBBY_TEST_CHROMIUM")


def fixture(path, team, *, mode="regulation"):
    assert mode == "regulation"
    body = path.read_bytes()
    digest = sha256(body).hexdigest()
    rows = regulation_rounds(4)
    for row in rows:
        n = row["round"]
        s = row["source"]
        row["id"] = f"{digest}:r{n}"
        s.update(demoSha256=digest, parser="demoparser2", liveMatchStartTick=rows[0]["source"]["roundStartTick"],
                 patchVersion="14199", sourceRoundEvidence={"completedBeforeFreeze":n-1})
        players = row["roster"]
        for i, p in enumerate(players, 1):
            p["id"] = str(i)
        if body.endswith(b"m") and n > 2:  # Same named team, a verified alternate lineup.
            players[0]["id"] = "20"
        at = s["freezeEndTick"] + 30
        ct, t = (next(p for p in players if p["side"] == side) for side in ("CT","T"))
        row["moments"].insert(1, {
            "id": f"tick-{at}", "tick": at, "label": "First opposing kill", "time": "0:01",
            "players": [{**ct, "x": 25, "y": 25}],
        })
        row["moments"][-1]["id"] = f"tick-{s['scoreEndTick']}"
        row["contacts"] = {"coverage":{"kill":"observed"}, "firstKill":[{
            "id":f"player_death:{n}", "source":"player_death", "sourceOrdinal":n,
            "moment":f"tick-{at}", "tick":at, "tickClock":"demo", "kind":"kill",
            "attackerId":ct["id"],"victimId":t["id"],"attackerSide":"CT","victimSide":"T",
        }]}
        if body.endswith(b"z"):
            row["contacts"] = {"coverage":{"kill":"unknown"},"firstKill":[]}
    return rows


@unittest.skipUnless(CHROMIUM, "set BOBBY_TEST_CHROMIUM for private browser regression")
class OpeningConversionBrowserTests(unittest.TestCase):
    def test_split_lineups_are_not_pooled_and_unresolved_outcomes_hide_metric(self):
        from playwright.sync_api import expect, sync_playwright
        server = InjectedServer(fixture)
        self.addCleanup(server.stop)
        pw = sync_playwright().start()
        self.addCleanup(pw.stop)
        browser = pw.chromium.launch(executable_path=CHROMIUM, headless=True)
        self.addCleanup(browser.close)
        page = browser.new_page(viewport={"width":320, "height":780})
        loc = page.locator
        errors = []
        page.on("pageerror", lambda error: errors.append(type(error).__name__))
        page.goto(server.origin + "/")
        expect(loc("#parser-status")).to_have_text("Local parser ready")
        for label, tag in (("Comparable",b"c"),("Split",b"m"),("Unknown",b"z")):
            if loc("#library-edit").is_visible() and loc("#library-edit").get_attribute("aria-expanded") == "false":
                loc("#library-edit").click()
            loc("#scout-mode").select_option("regulation")
            loc("#demo-files").set_input_files({
                "name":label + ".dem","mimeType":"application/octet-stream","buffer":DEMO_MAGIC + b"fictional " + tag,
            })
            with page.expect_response("**/api/scout") as response:
                loc("#scout-button").click()
            self.assertEqual(response.value.status,200)
            loc("#batch-team").select_option("Sample Team")
            loc("#regulation-side").select_option("CT")
            card,note=loc("#opening-conversion"),loc("#opening-conversion-coverage")
            if tag == b"c":
                expect(card).to_be_visible()
                expect(card).to_contain_text("0 of 4 won")
            else:
                expect(card).to_be_hidden()
                if tag == b"m":
                    expect(note).to_be_visible()
                    expect(note).to_contain_text("not combined")
                else:
                    expect(note).to_be_hidden()
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"),320)
        self.assertEqual(errors,[])
