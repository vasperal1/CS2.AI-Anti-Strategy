"""Shape-only tactical UI QA, not evidence of real game classification."""
import os
import re
import unittest

from bobby.scout_server import DEMO_MAGIC
from test_scout_batch_http import InjectedServer
from test_scout_opening_conversion_browser import fixture

CHROMIUM = os.environ.get("BOBBY_TEST_CHROMIUM")


def tactical_rows(path, team, *, mode="regulation"):
    rows = fixture(path, team, mode=mode)
    for index,row in enumerate(rows):
        source = row["source"]
        freeze = source["freezeEndTick"]
        target = freeze + 640
        kind = "partial" if index == 1 else "unknown" if index == 2 else "observed"
        anchor = f"tick-{target}"
        players = row["roster"]
        ct, t = (next(p for p in players if p["side"] == side) for side in ("CT","T"))
        damage_at = freeze+15 if index == 0 else freeze+30
        damage_anchor = f"tick-{damage_at}"
        if damage_at != freeze+30:
            row["moments"].append({"tick":damage_at,"id":damage_anchor,"label":"Damage","time":"+0.2 s","players":[]})
        event = {"id":f"player_hurt:{index}","source":"player_hurt","sourceOrdinal":index,"moment":damage_anchor,
                 "tick":damage_at,"kind":"damage","tickClock":"demo","attackerSide":"CT","victimSide":"T",
                 "attackerId":ct["id"],"victimId":t["id"]}
        row["contacts"]["coverage"]["damage"] = "observed"
        row["contacts"]["firstDamage"] = [event]
        row["moments"].append({"tick":target,"id":anchor,"label":"Formation","time":"+10.0 s","players":[]})
        row["moments"].sort(key=lambda moment:moment["tick"])
        for option in row["teamOptions"]:
            option["tactics"] = {"ruleset":"bobby-tactics-v1","side":option["side"],"primaryLabel":
                "2A - 1Mid - 2B" if option["side"]=="CT" else "A Split",
                "detail":"Reviewer fixture: observed matched positions at +10 seconds",
                "tempo":None,"targetSite":None,"laneCounts":{"A":2,"MID":1,"B":2},
                "earlyAggression":[],"anchorTick":target,"anchorMoment":anchor,"confidence":kind,
                "evidence":[{"kind":"formed","tick":target,"moment":anchor}]}
            if index == 1 and option["side"] == "CT":
                option["tactics"]["earlyAggression"] = [{
                    "label":"Upper Tunnel Push","zone":"UpperTunnel","players":[ct["label"]],
                    "playerIds":[ct["id"]],"startTick":target,"moment":anchor,
                    "entries":[{"playerId":ct["id"],"tick":target}]}]
            if index == 3:  # A superficially observed read with a forged pin.
                option["tactics"]["anchorMoment"] = "wrong-timeline"
    return rows


@unittest.skipUnless(CHROMIUM, "set BOBBY_TEST_CHROMIUM for private tactical browser cases")
class TacticalUiBrowserTests(unittest.TestCase):
    def test_verified_label_partial_coverage_copy_and_contextual_seeks(self):
        from playwright.sync_api import expect, sync_playwright
        server = InjectedServer(tactical_rows)
        self.addCleanup(server.stop)
        pw = sync_playwright().start()
        self.addCleanup(pw.stop)
        browser = pw.chromium.launch(executable_path=CHROMIUM, headless=True)
        self.addCleanup(browser.close)
        page = browser.new_page(viewport={"width":1210,"height":700},permissions=["clipboard-read","clipboard-write"])
        loc=page.locator
        errors=[]
        page.on("pageerror",lambda error:errors.append(str(error)))
        page.goto(server.origin + "/")
        expect(loc("#parser-status")).to_have_text("Local parser ready")
        loc("#scout-mode").select_option("regulation")
        loc("#demo-files").set_input_files({
            "name":"fixture-not-a-game.dem","mimeType":"application/octet-stream","buffer":DEMO_MAGIC+b"fictional",
        })
        loc("#scout-button").click()
        expect(loc("#source-pill")).to_have_text("Real demo")
        loc("#batch-team").select_option("Sample Team")
        loc("#regulation-side").select_option("CT")
        story=loc("#round-story-list")
        expect(loc("#finding")).to_contain_text("2A - 1Mid - 2B")
        expect(loc("#finding")).to_contain_text("4 eligible rounds · 1 classified · 2 partial · 1 unknown")
        expect(loc("#finding")).not_to_contain_text(re.compile(r"\d+%|0 of"))
        coverage=loc("#findings-method")
        expect(coverage).to_have_js_property("open",False)
        expect(coverage.locator("summary")).to_have_text("Coverage & methodology")
        expect(story).to_contain_text("Play / setup")
        expect(story).to_contain_text("Opening kill")
        expect(story.locator("button")).to_have_count(3)
        link=story.locator("[data-tactical-evidence=play]")
        moment=link.get_attribute("data-moment-id")
        link.click()
        expect(loc("#viewer [aria-current=step]")).to_have_attribute("data-bobby-moment",moment)
        expect(loc("#regulation-first-kill-jump")).to_be_hidden()
        loc("#copy-prep-brief").click()
        content=page.evaluate("navigator.clipboard.readText()")
        self.assertIn("4 eligible rounds · 1 classified · 2 partial · 1 unknown",content)
        self.assertIn("Selected round: 2A - 1Mid - 2B",content)
        self.assertNotIn("fixture-not-a-game.dem",content)
        loc("#regulation-round").select_option(index=1)
        expect(story).to_contain_text("Partial movement evidence")
        expect(story.locator("[data-tactical-evidence=play]")).to_have_count(0)
        expect(story.locator("[data-tactical-evidence=kill]")).to_have_count(0)
        expect(story.locator("[data-tactical-evidence=damage]")).to_have_count(1)
        expect(story).to_contain_text("Upper Tunnel Push")
        expect(story.locator("[data-tactical-evidence=aggression]")).to_have_count(1)
        push=story.locator("[data-tactical-evidence=aggression]")
        push_tick=push.get_attribute("data-moment-id")
        push.click()
        expect(loc("#viewer [aria-current=step]")).to_have_attribute("data-bobby-moment",push_tick)
        old = link.element_handle() if link.count() else None
        self.assertIsNone(old)
        loc("#regulation-round").select_option(index=3)
        expect(story).to_contain_text("Partial movement evidence")
        expect(story.locator("[data-tactical-evidence=play]")).to_have_count(0)
        for width in (320,790,1210):
            page.set_viewport_size({"width":width,"height":710})
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"),width)
            self.assertEqual(page.evaluate("document.scrollingElement.scrollTop"),0)
        self.assertEqual(errors,[])

    def test_verified_settled_ct_is_not_hidden_by_unknown_opening_setup(self):
        from playwright.sync_api import expect, sync_playwright
        def settled_rows(path,team,*,mode="regulation"):
            rows=tactical_rows(path,team,mode=mode)
            first=rows[0];first["known"]=False
            for option in first["teamOptions"]:
                option["known"]=False
                tactic=option["tactics"]
                if option["side"]=="CT":
                    tactic["formationSnapshot"]={"tick":tactic["anchorTick"],"moment":tactic["anchorMoment"],
                        "label":tactic["primaryLabel"],"laneCounts":tactic["laneCounts"],
                        "method":"single-exact-ct-lanes-v2"}
                else:
                    tactic.update(confidence="unknown",primaryLabel="",detail="",laneCounts={},
                                  anchorTick=None,anchorMoment=None,evidence=[])
            return rows
        server=InjectedServer(settled_rows)
        self.addCleanup(server.stop)
        pw=sync_playwright().start()
        self.addCleanup(pw.stop)
        browser=pw.chromium.launch(executable_path=CHROMIUM,headless=True)
        self.addCleanup(browser.close)
        page=browser.new_page(viewport={"width":1210,"height":720})
        loc=page.locator
        page.goto(server.origin+"/")
        expect(loc("#parser-status")).to_have_text("Local parser ready")
        loc("#scout-mode").select_option("regulation")
        loc("#demo-files").set_input_files({"name":"settled-fixture.dem","mimeType":"application/octet-stream",
                                            "buffer":DEMO_MAGIC+b"fictional-formation"})
        loc("#scout-button").click()
        expect(loc("#source-pill")).to_have_text("Real demo")
        loc("#batch-team").select_option("Sample Team")
        loc("#regulation-side").select_option("CT")
        story=loc("#round-story-list")
        expect(loc("#finding")).to_contain_text("Settled CT positions: 2A - 1Mid - 2B")
        expect(story).to_contain_text("Settled CT positions")
        expect(loc("#viewer .bobby-viewer__presence")).to_contain_text("Opening setup unverified")
        pin=story.locator("[data-tactical-evidence=play]")
        expect(pin).to_contain_text("See formation")
        moment=pin.get_attribute("data-moment-id")
        pin.click()
        expect(loc("#viewer [aria-current=step]")).to_have_attribute("data-bobby-moment",moment)
        loc("#batch-team").select_option("")
        loc("#regulation-side").select_option("T")
        loc("#regulation-round").select_option(index=0)
        expect(story).to_contain_text("Tactic not verified")
        expect(story).not_to_contain_text("Settled CT positions")
