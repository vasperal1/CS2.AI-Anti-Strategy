"""Batch 3 UI checks on fictional test data, not public matches or a map profile."""
import os
import unittest

from bobby.scout_server import DEMO_MAGIC
from test_scout_batch_http import InjectedServer
from test_scout_opening_conversion_browser import fixture


def smoke_fixture(path, team, *, mode="regulation"):
    rows=fixture(path,team,mode=mode)
    for row in rows:
        n=row["round"]
        src=row["source"]
        old=src["freezeEndTick"]
        start=10000+8000*(n-1)
        freeze=start+640
        end=start+6500
        row["map"]="Mirage"
        src.update(mapName="de_mirage",projection="mirage-world-northup-v1",roundStartTick=start,liveMatchStartTick=10000,
                   freezeEndTick=freeze,scoreEndTick=end,roundEndTick=end)
        for m in row["moments"]:
            t=freeze+(m["tick"]-old) if m is not row["moments"][-1] else end
            m.update(tick=t,id=f"tick-{t}")
        row["openingMoment"]=row["moments"][0]["id"]
        evt=row["contacts"]["firstKill"][0]
        t=freeze+(evt["tick"]-old)
        evt.update(tick=t,moment=f"tick-{t}")
        if n==1:
            continue
        where="A" if n in (2,3) else "B"
        plant=freeze+41*64
        row["plant"]={"site":where,"tick":plant,"nativeCallout":"Bombsite"+where,
                      "evidence":{"source":"bomb_planted","sitePrecision":"native_event_planter_callout",
                                  "anchorCoverage":"event_only"}}
        row["plantEvidenceCoverage"]={"status":"observed","source":"bomb_planted"}
        row["economy"]={"sides":{"T":{"coverage":"complete","classification":"full"}}}
        person=next(p for p in row["roster"] if p["side"]=="T")
        tick=freeze+10*64
        spot="WINDOW" if n==3 else None
        moment=f"tick-{tick}"
        profile="fixture-review-v1" if n>=3 else None
        landings=[{"id":f"qa-native:{n}","kind":"smoke","source":"smokegrenade_detonate",
                   "zone":spot,"zoneStatus":"verified" if spot else "unresolved","actorId":person["id"],
                   "sourceOrdinal":n,"side":"T",
                   "world":{"x":50,"y":75,"z":-100},"coordinateSource":"native_effect_xyz","tick":tick,
                   "moment":moment if n==2 else f"tick-{tick+8000}"}] if n in (2,3) else []
        if n in (2,3):
            row["moments"].insert(-1,{"id":moment,"tick":tick,"label":"Fictional exact detonation tick",
                                      "time":"+10.0 s","players":[]})
        option=next(v for v in row["teamOptions"] if v["side"]=="T")
        option["tactics"]={"ruleset":"bobby-tactics-v1","side":"T","confidence":"unknown","loadoutTier":"full",
            "batch3":{"ruleset":"bobby-scout-batch3-v1","eligible":True,"loadoutTier":"full","windowSeconds":25,
                      "spawnWindowSeconds":12,"smokeCoverage":"observed" if profile else "unknown",
                      "plantOutcome":where,"landingProfile":profile,"observedLandings":landings,
                      "tokens":[{"kind":"smoke","zone":"WINDOW","landingId":landings[0]["id"],"tick":tick,
                                 "moment":f"tick-{tick+8000}"}] if n==3 else []}}
    return rows


@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"),"set BOBBY_TEST_CHROMIUM for Batch 3 browser smoke")
class ScoutBatchThreeBrowserTests(unittest.TestCase):
    def test_selected_native_smoke_and_scoped_copy(self):
        from playwright.sync_api import sync_playwright,expect
        server=InjectedServer(smoke_fixture);self.addCleanup(server.stop)
        pw=sync_playwright().start();self.addCleanup(pw.stop)
        browser=pw.chromium.launch(executable_path=os.environ["BOBBY_TEST_CHROMIUM"],headless=True)
        self.addCleanup(browser.close)
        page=browser.new_page(viewport={"width":320,"height":730},permissions=["clipboard-read","clipboard-write"])
        requests=[];errors=[]
        page.on("pageerror",lambda error:errors.append(str(error)))
        page.on("request",lambda request:requests.append((request.method,request.url)))
        loc=page.locator
        page.goto(server.origin+"/")
        expect(loc("#parser-status")).to_have_text("Local parser ready")
        loc("#scout-mode").select_option("regulation")
        loc("#demo-files").set_input_files({"name":"Fixture-Batch3.dem","mimeType":"application/octet-stream",
                                           "buffer":DEMO_MAGIC+b"batch3"})
        loc("#scout-button").click()
        expect(loc("#source-pill")).to_have_text("Real demo")
        loc("#batch-team").select_option("Sample Opponent")
        loc("#regulation-side").select_option("T")
        card=loc("#scout-brief-card")
        expect(card).to_contain_text("Opening Utility")
        expect(card).to_contain_text("1/2 checked rounds with a Window smoke")
        expect(card).to_contain_text("limited comparable evidence")
        expect(loc("#scout-brief-coverage")).to_have_js_property("open",False)
        story=loc("#round-story-list")
        loc("#regulation-round").select_option(index=1)
        expect(story).to_contain_text("1 early smoke landing recorded. Named landing zone not verified.")
        anchor=story.locator("[data-tactical-evidence=opening-utility]")
        expect(anchor).to_have_count(1)
        target=anchor.get_attribute("data-moment-id")
        anchor.click()
        expect(loc("#viewer [aria-current=step]")).to_have_attribute("data-bobby-moment",target)
        loc("#regulation-round").select_option(index=2)
        expect(story).to_contain_text("Window smoke at +10.0 s · later A plant")
        expect(anchor).to_have_count(0)
        expect(loc("#copy-prep-brief")).to_have_count(1)
        loc("#copy-prep-brief").click()
        copied=page.evaluate("navigator.clipboard.readText()")
        self.assertIn("Opening Utility",copied)
        self.assertIn("A 1/2, B 1/2",copied)
        self.assertNotIn("Fixture-Batch3.dem",copied)
        self.assertNotIn("elevated",copied)
        loc("#regulation-side").select_option("CT")
        expect(card).to_be_hidden()
        loc("#regulation-side").select_option("T")
        expect(card).to_contain_text("1/2 checked rounds")
        for width in (320,789,1210):
            page.set_viewport_size({"width":width,"height":730})
            self.assertEqual(page.evaluate("document.documentElement.scrollWidth"),width)
            self.assertEqual(page.evaluate("document.scrollingElement.scrollTop"),0)
        self.assertEqual(sum(m=="POST" and u.endswith("/api/scout") for m,u in requests),1)
        self.assertTrue(all(u.startswith((server.origin,"blob:","data:")) for _,u in requests))
        self.assertEqual(errors,[])


def multi_recording_smoke_fixture(path, team, *, mode="regulation"):
    """Two byte-distinct local recordings with the same T roster, different opponents."""
    from copy import deepcopy
    data=path.read_bytes()
    raw_only=b"raw-only" in data
    other="Fixture CT "+("One" if data.endswith(b"-a") else "Two")
    rows=smoke_fixture(path,team,mode=mode)
    last=deepcopy(rows[-1])
    last["round"]=5
    last["id"]=last["id"].split(":r")[0]+":r5"
    src=last["source"]
    src["roundNumber"]=5
    src["sourceRoundEvidence"]={"completedBeforeFreeze":4}
    delta=8000
    for key in ("roundStartTick","freezeEndTick","roundEndTick","scoreEndTick"):
        src[key]+=delta
    for m in last["moments"]:
        m["tick"]+=delta
        m["id"]=f"tick-{m['tick']}"
    last["openingMoment"]=last["moments"][0]["id"]
    event=last["contacts"]["firstKill"][0]
    event["tick"]+=delta
    event["moment"]=f"tick-{event['tick']}"
    last["plant"]["tick"]+=delta
    rows.append(last)
    for row in rows:
        n=row["round"]
        row["source"]["roundLedgerCoverage"]["verifiedRounds"]=5
        row["source"]["roundLedgerCoverage"]["nextRoundNumber"]=6
        row["source"]["roundLedgerCoverage"]["initialSideWins"]={"CT":0,"T":5}
        row.update(team=other,ctTeam=other)
        for p in row["roster"]:
            if p["side"]=="CT":
                p.update(team=other,teamName=other)
        for view in row["teamOptions"]:
            if view["side"]=="CT":
                view["team"]=other
        if n==1:
            continue
        signals=next(v["tactics"]["batch3"] for v in row["teamOptions"] if v["side"]=="T")
        signals.update(landingProfile=None if raw_only else "fictional-profile-v1",
                       smokeCoverage="unknown" if raw_only else "observed")
        if n in (2,3):
            [landing]=signals["observedLandings"]
            landing.update(zone=None if raw_only else "WINDOW",zoneStatus="unresolved" if raw_only else "verified",
                           moment=f"tick-{landing['tick']}")
            signals["tokens"]=[] if raw_only else [{"kind":"smoke","zone":"WINDOW","landingId":landing["id"],
                "tick":landing["tick"],"moment":landing["moment"]}]
    return rows


@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"),"set BOBBY_TEST_CHROMIUM for local recording fallback")
class ScoutBatchFourLocalRecordingsTests(unittest.TestCase):
    def test_two_unverified_recordings_keep_exact_copy_and_distinguish_raw_coverage(self):
        from playwright.sync_api import sync_playwright,expect
        server=InjectedServer(multi_recording_smoke_fixture);self.addCleanup(server.stop)
        pw=sync_playwright().start();self.addCleanup(pw.stop)
        browser=pw.chromium.launch(executable_path=os.environ["BOBBY_TEST_CHROMIUM"],headless=True)
        self.addCleanup(browser.close)
        for raw in (False,True):
            with self.subTest(raw=raw):
                page=browser.new_page(viewport={"width":320,"height":730},permissions=["clipboard-read","clipboard-write"])
                loc=page.locator; errors=[]; requests=[]
                page.on("pageerror",lambda error:errors.append(str(error)))
                page.on("request",lambda request:requests.append((request.method,request.url)))
                page.goto(server.origin+"/")
                expect(loc("#parser-status")).to_have_text("Local parser ready")
                loc("#scout-mode").select_option("regulation")
                loc("#demo-files").set_input_files([
                    {"name":f"Local-{x}.dem","mimeType":"application/octet-stream",
                     "buffer":DEMO_MAGIC+(b"raw-only" if raw else b"reviewed")+b"-"+x.encode()} for x in ("a","b")])
                loc("#scout-button").click()
                expect(loc("#source-pill")).to_have_text("Real demos")
                loc("#batch-team").select_option("Sample Opponent")
                loc("#regulation-side").select_option("T")
                phrase="unverified match uniqueness across 2 recordings"
                data=loc("#scout-brief-card")
                expect(data).to_contain_text(phrase)
                if raw:
                    expect(data).to_contain_text("4/8 eligible gun rounds with a verified landing")
                    expect(data).to_contain_text("Raw coverage only")
                    expect(data).not_to_contain_text("Window smoke")
                else:
                    expect(data).to_contain_text("4/8 checked rounds with a Window smoke")
                    expect(data).to_contain_text("descriptive pattern only")
                    expect(data).to_contain_text("after smoke: A 4/4, B 0/4")
                expect(data).not_to_contain_text("elevated in this sample")
                expect(loc("#copy-prep-brief")).to_have_count(1)
                loc("#copy-prep-brief").click()
                copied=page.evaluate("navigator.clipboard.readText()")
                self.assertIn(phrase,copied)
                self.assertIn("Raw coverage only" if raw else "descriptive pattern only",copied)
                self.assertNotIn("elevated in this sample",copied)
                if raw: self.assertNotIn("Window smoke",copied)
                else: self.assertIn("0 verified distinct matches with resolved plants",copied)
                self.assertNotIn("Local-a.dem",copied)
                self.assertEqual(page.evaluate("document.documentElement.scrollWidth"),320)
                self.assertEqual(sum(m=="POST" and u.endswith("/api/scout") for m,u in requests),2)
                self.assertTrue(all(u.startswith((server.origin,"blob:","data:")) for _,u in requests))
                self.assertEqual(errors,[])
                page.close()
