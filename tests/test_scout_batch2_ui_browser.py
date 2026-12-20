"""Wholly fictional Batch 2 UI regressions against the app's loopback entry point."""
import os
import unittest

from bobby.scout_server import DEMO_MAGIC
from test_scout_batch_http import InjectedServer
from test_scout_opening_conversion_browser import fixture


def sample(path, team, *, mode="regulation"):
    rows=fixture(path,team,mode=mode)
    for i,row in enumerate(rows):
        src=row["source"]
        freeze,end=src["freezeEndTick"],src["roundEndTick"]
        sample_tick,pressure,leave,plant= (freeze+64*s for s in (8,8,11,12))
        posture=plant+64*8+8
        def exact(at):
            return f"tick-{at}"
        if i!=3:
            for tick in sorted({sample_tick,pressure,leave,plant,posture}):
                row["moments"].insert(-1,{"id":exact(tick),"tick":tick,"label":"Fixture evidence",
                                         "time":"0:00","players":[]})
        for option in row["teamOptions"]:
            side=option["side"]
            tactic={"ruleset":"bobby-tactics-v1","side":side,"confidence":"unknown"}
            option["tactics"]=tactic
            if i==3:
                continue
            signals={"ruleset":"bobby-scout-batch2-v1","soloCoverage":"unknown","soloAnchors":[],
                     "rotationResponse":None,"postPlant":None}
            tactic["batch2"]=signals
            if side=="CT":
                actor=next(p for p in row["roster"] if p["side"]=="CT")
                death=freeze+64*11
                signals.update(soloCoverage="observed",soloSiteCoverage={"A":"observed","B":"observed"},
                    soloAnchors=[{"site":"B","playerId":actor["id"],"settleTick":sample_tick,"diedBeforeSupport":True,
                                 "deathTick":death,"deathCoverage":"observed","untraded":True,"tradeCoverage":"observed"}] if i<2 else [],
                    rotationResponse={"triggerSite":"A","triggerKind":"combat","triggerTick":pressure,
                       "triggerCoverage":"observed","classification":"fast","fastestLeaveSeconds":3,
                       "fastestObservedLeaveSeconds":3,"timingCoverage":"observed",
                       "triggerMoment":exact(pressure) if i==0 else exact(pressure+2000),
                       "rotators":[{"playerId":actor["id"],"leftSite":True,"leaveTick":leave,"leaveDelaySeconds":3}]})
            row["plant"]={"site":"A","tick":plant,"moment":exact(plant),"nativeCallout":"BombsiteA",
                          "evidence":{"source":"bomb_planted","sitePrecision":"native_event_planter_callout",
                                      "anchorCoverage":"exact_tick_retained"}}
            row["plantEvidenceCoverage"]={"status":"observed","source":"bomb_planted"}
            signals["postPlant"]={"site":"A","plantTick":plant,"plantMoment":exact(plant),
                 "ctAliveAtPlant":3,"tAliveAtPlant":4,"ctDownPlayers":True,
                 "tPosture":"off_site","postureTick":posture,"onSiteCount":1,"offSiteCount":2,"topOffSiteLanes":["A_LONG"],
                 "ctDecision":"retake" if i==0 else "save" if i==1 else "unknown",
                 "ctDecisionCoverage":"observed" if i<2 else "unknown",
                 "ctDecisionBasis":"site_entry" if i==0 else "disengagement" if i==1 else None,
                 "postPlantCombat":"none_observed" if i==1 else "unknown"}
    return rows


@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"),"set BOBBY_TEST_CHROMIUM for Batch 2 browser smoke")
class ScoutBatchTwoBrowserTests(unittest.TestCase):
    def test_round_only_links_and_copy_follow_the_verified_scope(self):
        from playwright.sync_api import sync_playwright,expect
        server=InjectedServer(sample);self.addCleanup(server.stop)
        pw=sync_playwright().start();self.addCleanup(pw.stop)
        browser=pw.chromium.launch(executable_path=os.environ["BOBBY_TEST_CHROMIUM"],headless=True)
        self.addCleanup(browser.close)
        page=browser.new_page(viewport={"width":320,"height":730},permissions=["clipboard-read","clipboard-write"])
        failed=[]; requests=[]
        page.on("pageerror",lambda error:failed.append(str(error)))
        page.on("request",lambda request:requests.append((request.method,request.url)))
        loc=page.locator
        page.goto(server.origin+"/")
        expect(loc("#parser-status")).to_have_text("Local parser ready")
        card=loc("#scout-brief-card")
        expect(card).to_be_hidden()
        loc("#scout-mode").select_option("regulation")
        loc("#demo-files").set_input_files({"name":"Batch2-fixture.dem","mimeType":"application/octet-stream",
                                           "buffer":DEMO_MAGIC+b"batch2"})
        loc("#scout-button").click()
        expect(loc("#source-pill")).to_have_text("Real demo")
        loc("#batch-team").select_option("Sample Team")
        loc("#regulation-side").select_option("CT")
        expect(card).to_contain_text("Solo Anchors & Rotations")
        expect(card).to_contain_text("Retake & Save Signals")
        expect(card).to_contain_text("1/2 retake, 1/2 save · 2/3 verified")
        expect(card).not_to_contain_text("Post-Plant Habits")
        expect(loc("#scout-brief-coverage")).to_have_js_property("open",False)
        story=loc("#round-story-list")
        expect(story).to_contain_text("Fast departure")
        expect(story).to_contain_text("3 CT vs 4 T at plant")
        for kind in ("rotation-pressure","post-plant"):
            link=story.locator(f"[data-tactical-evidence={kind}]")
            expect(link).to_have_count(1)
            target=link.get_attribute("data-moment-id")
            link.click()
            expect(loc("#viewer [aria-current=step]")).to_have_attribute("data-bobby-moment",target)
            expect(story.locator(f"[data-moment-id='{target}']")).to_have_count(1)
        expect(loc("#copy-prep-brief")).to_have_count(1)
        loc("#copy-prep-brief").click()
        copied=page.evaluate("navigator.clipboard.readText()")
        self.assertIn("Retake & Save Signals",copied)
        self.assertIn("1/2 retake, 1/2 save · 2/3 verified",copied)
        self.assertNotIn("Batch2-fixture.dem",copied)
        loc("#regulation-round").select_option(index=1)
        expect(story).to_contain_text("save signal")
        expect(story.locator("[data-tactical-evidence=rotation-pressure]")).to_have_count(0)
        loc("#regulation-round").select_option(index=3)
        expect(story).not_to_contain_text("CT rotation")
        expect(story.locator("[data-tactical-evidence=post-plant]")).to_have_count(0)
        loc("#regulation-side").select_option("T")
        expect(card).to_be_hidden()
        loc("#batch-team").select_option("Sample Opponent")
        expect(card).to_contain_text("Post-Plant Habits")
        expect(card).to_contain_text("3/3 plants with verified posture")
        expect(story).to_contain_text("off-site majority at +8.125 s after plant")
        expect(loc("#scout-brief-batch2-note")).to_contain_text("strictly before a verified defuse, explosion, or round end")
        expect(card).not_to_contain_text("Solo Anchors & Rotations")
        expect(loc("#copy-prep-brief")).to_have_count(1)
        loc("#copy-prep-brief").click()
        copied=page.evaluate("navigator.clipboard.readText()")
        self.assertIn("Off-site majority 3/3",copied)
        self.assertNotIn("Retake & Save Signals",copied)
        for width in (320,790,1210):
            page.set_viewport_size({"width":width,"height":730})
            self.assertEqual(page.evaluate("document.documentElement.scrollWidth"),width)
            self.assertEqual(page.evaluate("document.scrollingElement.scrollTop"),0)
        self.assertEqual(sum(m=="POST" and u.endswith("/api/scout") for m,u in requests),1)
        self.assertTrue(all(u.startswith((server.origin,"blob:","data:")) for _,u in requests))
        self.assertEqual(failed,[])
