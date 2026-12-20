"""Fictional source-specific opening-contact summary checks on real local HTTP."""
import os
import unittest

from bobby.scout_server import DEMO_MAGIC
from test_scout_batch_http import InjectedServer, fixture_round

CHROMIUM = os.environ.get("BOBBY_TEST_CHROMIUM")


def fixture(path, team, *, mode="pistols"):
    assert mode == "pistols"
    row = fixture_round(1)
    source = row["source"]
    source.update(tickRate=64, mapName="de_dust2", patchVersion="14199")
    ct,t = (next(p for p in row["roster"] if p["side"]==s) for s in ("CT","T"))
    tag = path.read_bytes()[-1:]
    contacts={}
    for ordinal,(kind,field,stream,at,where) in enumerate((
            ("damage","firstDamage","player_hurt",source["freezeEndTick"]+400,"Mid Doors"),
            ("kill","firstKill","player_death",source["freezeEndTick"]+500,"B Doors"))):
        event=dict(kind=kind,source=stream,sourceOrdinal=ordinal,id=f"{stream}:{ordinal}",tick=at,
                   tickClock="demo",moment=f"tick-{at}",attackerId=ct["id"],victimId=t["id"],
                   attackerSide="CT",victimSide="T",
                   victimPosition=dict(id=t["id"],side="T",positionSource="parse_ticks_exact",
                                       positionSampleTick=at,nativeCallout=where,callout=where))
        if tag==b"k" and kind=="damage":
            event["victimPosition"]["positionSampleTick"]-=1
        if tag==b"x":
            event["victimPosition"]["side"]="CT"
        contacts[field]=[event]
        if tag==b"t" and kind=="damage":
            contacts[field].append(dict(event,id=f"{stream}:17",sourceOrdinal=17))
        row["moments"].insert(-1,dict(id=f"tick-{at}",tick=at,label="Recorded contact",
                                     time="+7 s",players=row["moments"][0]["players"]))
    row["contacts"]={**contacts,"coverage":{"damage":"observed","kill":"observed"}}
    return [row]


@unittest.skipUnless(CHROMIUM, "set BOBBY_TEST_CHROMIUM to test the opening-contact summary")
class PistolContactBrowserTests(unittest.TestCase):
    def test_first_damage_or_explicit_kill_fallback_no_duplicate_or_invented_location(self):
        from playwright.sync_api import expect,sync_playwright
        app=InjectedServer(fixture)
        self.addCleanup(app.stop)
        pw=sync_playwright().start()
        self.addCleanup(pw.stop)
        browser=pw.chromium.launch(executable_path=CHROMIUM)
        self.addCleanup(browser.close)
        page=browser.new_page(viewport={"width":320,"height":780},reduced_motion="reduce")
        loc=page.locator
        page.goto(app.origin+"/")
        for tag,title,kind,where in ((b"d","Damage","damage","Mid Doors"),(b"k","Fallback","kill","B Doors"),
                                     (b"t","Tie","kill","B Doors"),(b"x","Invalid",None,None)):
            if loc("#library-edit").is_visible():loc("#library-edit").click()
            loc("#demo-files").set_input_files({"name":title+".dem","mimeType":"application/octet-stream",
                                                "buffer":DEMO_MAGIC+b"fictional"+tag})
            with page.expect_response("**/api/scout") as response:
                loc("#scout-button").click()
            self.assertEqual(response.value.status,200)
            button=loc("#round-story [data-pistol-contact]")
            if kind is None:
                expect(button).to_have_count(0)
                continue
            expect(button).to_have_count(1)
            expect(button).to_have_attribute("data-pistol-contact",kind)
            expect(loc("#round-story")).to_contain_text(where)
            native=button.get_attribute("data-moment-id")
            button.focus();page.keyboard.press("Enter")
            expect(loc("#viewer .bobby-viewer")).to_have_attribute("data-bobby-selected",native)
            expect(loc("#replay-heading")).to_be_focused()
            loc("#replay-back-evidence").click()
            expect(button).to_be_focused()
            loc("#route-details > summary").click()
            loc("#route-team").select_option("T")
            expect(button).to_have_count(1)
            expect(button).to_have_attribute("data-moment-id",native)
            loc("#round-evidence > summary").click()
            group=loc(f'#contact-evidence [data-contact-group="{kind}"]')
            group.locator("summary").click()
            expect(group.locator("button")).to_have_count(0)
            expect(group).to_contain_text("Replay link in Opening contact")
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"),320)
