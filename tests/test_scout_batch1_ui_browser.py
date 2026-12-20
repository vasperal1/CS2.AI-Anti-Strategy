"""Synthetic UI shape check for Batch 1; never claim this is a physical demo."""
import os
import re
import unittest

from bobby.scout_server import DEMO_MAGIC
from test_scout_batch_http import InjectedServer
from test_scout_opening_conversion_browser import fixture


def sample(path, team, *, mode="regulation"):
    raw=fixture(path,team,mode=mode)
    for i,row in enumerate(raw):
        source=row["source"]
        tick=source["freezeEndTick"]+768
        pos=f"tick-{tick}"
        row["moments"].insert(-1,{"id":pos,"tick":tick,"label":"Fixture at +12 s","time":"+12 s","players":[]})
        buy=["pistol","full","mixed","strict_eco"][i]
        row["economy"]={"sides":{"CT":{"classification":buy,"coverage":"complete"}}}
        first=row["contacts"]["firstKill"][0]
        member=next(p for p in row["roster"] if p["side"]=="CT")
        damage={**first,"id":"player_hurt:"+str(i),"sourceOrdinal":i,"source":"player_hurt","kind":"damage",
            "tick":first["tick"]-5,"moment":"tick-"+str(first["tick"]-5)}
        row["contacts"]["firstDamage"]=[damage]
        row["contacts"]["coverage"]["damage"]="observed"
        for option in row["teamOptions"]:
            if option["side"]!="CT": continue
            option["tactics"]={
                "ruleset":"bobby-tactics-v1","batch1Ruleset":"bobby-scout-batch1-v1","side":"CT",
                "loadoutTier":buy,"primaryLabel":"2A - 1Mid - 2B","confidence":"observed","detail":"QA only",
                "laneCounts":{"A":2,"MID":1,"B":2},"anchorTick":tick,"anchorMoment":pos,
                "evidence":[{"tick":tick,"moment":pos,"kind":"formed"}],
                "awpCoverage":"observed" if i<3 else "partial",
                "awpPositions":[] if i!=1 else [{"playerId":member["id"],"earlyLane":"MID",
                    "earlyTick":tick,"earlyBasis":"exact"}],
                "earlyAggression":[] if i!=1 else [{"label":"Upper Tunnel Push","zone":"UpperTunnel","startTick":tick,"moment":pos,
                    "playerIds":[member["id"]],"entries":[{"playerId":member["id"],"tick":tick}]}],
                "openingDuel":{"firstContactPlayerId":member["id"],"firstContactRole":"attacker","firstContactLane":"MID",
                    "contactCoverage":"observed","contactTick":damage["tick"],"killCoverage":"observed",
                    "killTick":first["tick"],"firstKillAttackerId":first["attackerId"],"firstKillVictimId":first["victimId"],
                    "teamGotFirstKill":True},
            }
    return raw


@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"),"set BOBBY_TEST_CHROMIUM for optional Batch 1 UI")
class ScoutBatchOneBrowserTests(unittest.TestCase):
    def test_card_copy_and_narrow_scope_reset(self):
        from playwright.sync_api import sync_playwright,expect
        server=InjectedServer(sample);self.addCleanup(server.stop)
        pw=sync_playwright().start();self.addCleanup(pw.stop)
        browser=pw.chromium.launch(executable_path=os.environ["BOBBY_TEST_CHROMIUM"],headless=True)
        self.addCleanup(browser.close)
        page=browser.new_page(viewport={"width":320,"height":730},permissions=["clipboard-read","clipboard-write"])
        failed=[]
        page.on("pageerror",lambda error:failed.append(str(error)))
        loc=page.locator
        page.goto(server.origin + "/")
        expect(loc("#parser-status")).to_have_text("Local parser ready")
        card=loc("#scout-brief-card")
        expect(card).to_be_hidden()
        loc("#scout-mode").select_option("regulation")
        loc("#demo-files").set_input_files({"name":"QA-only.dem","mimeType":"application/octet-stream","buffer":DEMO_MAGIC+b"batch1"})
        loc("#scout-button").click()
        expect(loc("#source-pill")).to_have_text("Real demo")
        expect(card).to_be_hidden()
        loc("#batch-team").select_option("Sample Team")
        expect(card).to_be_hidden()
        loc("#regulation-side").select_option("CT")
        expect(card).to_be_visible()
        for tier in ("Pistol:","Full:","Mixed:","Eco:"):
            expect(card).to_contain_text(tier)
        expect(card).to_contain_text("2A - 1Mid - 2B 1/1")
        expect(card).to_contain_text("1 AWP-held round")
        expect(card).to_contain_text("Early Aggression")
        expect(card).to_contain_text("attributable first damage")
        expect(card).not_to_contain_text("Tempo & Lurk")
        expect(loc("#scout-brief-coverage")).to_have_js_property("open",False)
        self.assertEqual(page.evaluate("document.documentElement.scrollWidth"),320)
        self.assertEqual(page.evaluate("document.scrollingElement.scrollTop"),0)
        expect(loc("#copy-prep-brief")).to_have_count(1)
        loc("#copy-prep-brief").click()
        copied=page.evaluate("navigator.clipboard.readText()")
        self.assertRegex(copied,r"^CS2\.AI 5-MIN SCOUT BRIEF — Sample Team \(Dust II · CT · 4 rounds\)")
        self.assertIn("Coverage:",copied)
        self.assertIn("2A - 1Mid - 2B 1/1",copied)
        self.assertNotIn("QA-only.dem",copied)
        loc("#regulation-side").select_option("T")
        expect(card).to_be_hidden()
        loc("#regulation-side").select_option("CT")
        expect(card).to_be_visible()
        expect(card).to_contain_text("4 eligible rounds")
        self.assertEqual(failed,[])
