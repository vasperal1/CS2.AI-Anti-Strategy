"""Synthetic fixtures validate scope/aggregation, not real game movement."""
from hashlib import sha256
import os
import re
import unittest

from bobby.scout_server import DEMO_MAGIC
from test_scout_batch_http import InjectedServer, fixture_round


def mirrored(path, team, *, mode="pistols"):
    assert mode == "pistols"
    data = path.read_bytes()
    branch = "a" if data.endswith(b"a") else "b"
    build = "14196" if branch == "a" else "14201"
    digest = sha256(data).hexdigest()
    rows = [fixture_round(1,"CT",key=branch),fixture_round(2,"T",key=branch)]
    live = rows[0]["source"]["roundStartTick"]
    for i,row in enumerate(rows,1):
        source = row["source"]
        row["id"] = f"{digest}:r{row['round']}"
        source.update(demoSha256=digest, mapName="de_dust2", patchVersion=build,
                      roundNumber=row["round"], parser="demoparser2", tickRate=64,
                      liveMatchStartTick=live, firstPistolFireTick=source["freezeEndTick"]+32,
                      verifiedRosterSwap=i==2)
        for actor in row["roster"]:
            actor["id"] = str(int(actor["label"].split()[-1])+1+(0 if actor["team"]=="Sample Team" else 5))
        if branch == "b":
            for actor in row["roster"]:
                if actor["team"] == "Sample Opponent":
                    actor["team"] = actor["teamName"] = "Another Opponent"
            for option in row["teamOptions"]:
                if option["team"] == "Sample Opponent":
                    option["team"] = "Another Opponent"
            for name in ("team","opponent","ctTeam","tTeam"):
                if row[name] == "Sample Opponent":
                    row[name] = "Another Opponent"
        at = source["snapshotTick"]
        moment = f"tick-{at}"
        row["openingMoment"] = row["moments"][0]["id"] = moment
        for pos, actor in zip(row["moments"][0]["players"],row["roster"]):
            pos["id"] = actor["id"]
        for option in row["teamOptions"]:
            side=option["side"]
            option["tactics"]={
                "ruleset":"bobby-tactics-v1","batch1Ruleset":"bobby-scout-batch1-v1",
                "loadoutTier":"pistol","awpCoverage":"unknown","awpPositions":[],
                "side":side,"primaryLabel":"2A - 1Mid - 2B" if side=="CT" else "A Split",
                "detail":"Fictional QA anchor","confidence":"observed","anchorTick":at,"anchorMoment":moment,
                "evidence":[{"tick":at,"moment":moment,"kind":"fixture"}],
                "laneCounts":{"A":2,"MID":1,"B":2} if side=="CT" else {"A_SHORT":3,"A_LONG":2},
                "earlyAggression":[]}
    return rows


@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"),"optional private Playwright check")
class TargetedFixesBrowserTests(unittest.TestCase):
    def test_two_builds_and_historical_pistol_side_follow_scope_and_copy(self):
        from playwright.sync_api import sync_playwright,expect

        server=InjectedServer(mirrored);self.addCleanup(server.stop)
        pw=sync_playwright().start();self.addCleanup(pw.stop)
        browser=pw.chromium.launch(executable_path=os.environ["BOBBY_TEST_CHROMIUM"],headless=True)
        self.addCleanup(browser.close)
        page=browser.new_page(viewport={"width":320,"height":720},reduced_motion="reduce",
                              permissions=["clipboard-read","clipboard-write"])
        errors=[]; posts=[]
        page.on("pageerror",lambda err:errors.append(str(err)))
        page.on("request",lambda req:posts.append(req.url) if req.method=="POST" else None)
        loc=page.locator
        page.goto(server.origin + "/")
        expect(loc("#parser-status")).to_have_text("Local parser ready")
        loc("#demo-files").set_input_files([
            {"name":"branch-a.dem","mimeType":"application/octet-stream","buffer":DEMO_MAGIC+b"qa-a"},
            {"name":"branch-b.dem","mimeType":"application/octet-stream","buffer":DEMO_MAGIC+b"qa-b"},
        ])
        loc("#scout-button").click()
        expect(loc("#source-pill")).to_have_text("Real demos")
        expect(loc("#pistol-side")).to_be_visible()
        expect(loc("#regulation-side")).to_be_hidden()
        loc("#batch-team").select_option("Sample Team")
        expect(loc("#pistol-side")).to_have_value("CT")
        for side,number,label in (("CT",1,"2A - 1Mid - 2B"),("T",13,"A Split"),("CT",1,"2A - 1Mid - 2B")):
            loc("#pistol-side").select_option(side)
            expect(loc("#round-list button")).to_have_count(2)
            expect(loc(f"#round-list [data-round-id$='-r{number}']")).to_have_count(2)
            expect(loc("#selected-round")).to_contain_text(re.compile(rf"\bRound {number}\b"))
            expect(loc("#route-team")).to_have_value(side)
            expect(loc("#finding")).to_contain_text(label)
            expect(loc("#finding")).to_contain_text("2 eligible rounds")
            expect(loc("#finding .tactical-cohort")).to_have_count(1)
            expect(loc("#scout-brief-cohort-choice")).to_be_hidden()
            expect(loc("#scout-brief-scope")).to_contain_text(f"· {side} · Pistols · 2 eligible rounds")
            expect(loc("#scout-brief-card")).to_contain_text(label + " 2/2")
            expect(loc("#findings-method")).to_have_js_property("open",False)
            expect(loc("#findings-method-content")).to_contain_text("14196 (1 eligible")
            expect(loc("#findings-method-content")).to_contain_text("14201 (1 eligible")
            expect(loc("#scout-brief-note")).to_contain_text("Builds: 14196 (1 eligible), 14201 (1 eligible)")
            link=loc("[data-tactical-evidence=play]")
            moment=link.get_attribute("data-moment-id")
            link.click()
            expect(loc("#viewer [aria-current=step]")).to_have_attribute("data-bobby-moment",moment)
            loc("#copy-prep-brief").click()
            copied=page.evaluate("navigator.clipboard.readText()")
            self.assertIn(f"Dust II · {side} · 2 rounds",copied)
            self.assertIn(label+" 2/2",copied)
            self.assertIn("Builds: 14196 (1 eligible), 14201 (1 eligible)",copied)
            self.assertNotIn("branch-a.dem",copied)
        self.assertEqual(len(posts),2)
        self.assertEqual(errors,[])
        self.assertEqual(page.evaluate("document.documentElement.scrollWidth"),320)
        self.assertEqual(page.evaluate("document.scrollingElement.scrollTop"),0)
