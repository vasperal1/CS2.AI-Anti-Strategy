"""Wholly fictional browser regression: spawn is timed evidence, never a setup."""
import os
import unittest

from bobby.scout_server import DEMO_MAGIC
from test_scout_batch_http import InjectedServer, fixture_round

CHROMIUM = os.environ.get("BOBBY_TEST_CHROMIUM")


def fixture(path, team, *, mode="pistols"):
    assert mode == "pistols"
    row = fixture_round(1)
    moment = row["moments"][0]
    at = moment["tick"]
    moment.update(id=f"tick-{at}",label="Native callouts at +5 s")
    row["openingMoment"] = moment["id"]
    ct = row["teamOptions"][0]
    tag = path.read_bytes()[-1:]
    if tag == b"c":
        ct.update(setup="5 Long A",known=True,openingSetupRule="same_five_native_labels_at_5_10")
        native, display, count = "LongA", "Long A", 5
    else:
        # Test the legacy contradiction directly: even a stale/incorrect
        # known=True must not poison an app rank or copy.
        ct.update(setup="5 CT Spawn",known=True,openingSetupRule="same_five_native_labels_at_5_10")
        native, display, count = "CTSpawn", "CT Spawn", 2 if tag == b"p" else 5
    ct.update(openingPositionSample=dict(tickClock="demo",offsetSeconds=5,tick=at,moment=moment["id"],
        complete=count==5,labeled=count,spawnCount=0 if tag==b"c" else count,
        labels=[dict(nativeCallout=native,callout=display,count=count)]))
    row["source"].update(tickRate=64,snapshotTick=at,patchVersion="14199",mapName="de_dust2")
    return [row]


@unittest.skipUnless(CHROMIUM, "set BOBBY_TEST_CHROMIUM for private browser regression")
class StartingPositionBrowserTests(unittest.TestCase):
    def test_legacy_spawn_keeps_only_timed_exact_evidence_never_cohort_votes(self):
        from playwright.sync_api import expect, sync_playwright
        from collections import Counter

        app=InjectedServer(fixture)
        self.addCleanup(app.stop)
        pw=sync_playwright().start()
        self.addCleanup(pw.stop)
        browser=pw.chromium.launch(executable_path=CHROMIUM,headless=True)
        self.addCleanup(browser.close)
        page=browser.new_page(viewport={"width":320,"height":800},reduced_motion="reduce")
        loc=page.locator
        clicks=Counter()
        errors=[]
        page.on("request",lambda r:clicks.update([r.method]) if r.url.endswith("/api/scout") else None)
        page.on("pageerror",lambda e:errors.append(type(e).__name__))
        page.goto(app.origin + "/")
        for tag,label in ((b"s","Spawn"),(b"p","Partial"),(b"c","Confirmed")):
            if loc("#library-edit").is_visible(): loc("#library-edit").click()
            loc("#demo-files").set_input_files(
                {"name":label+".dem","mimeType":"application/octet-stream","buffer":DEMO_MAGIC+b"fictional"+tag})
            with page.expect_response("**/api/scout") as response:
                loc("#scout-button").click()
            self.assertEqual(response.value.status,200)
            expect(loc("#round-story .story-row")).to_have_count(1)
            if tag==b"c":
                expect(loc("#round-story")).to_contain_text("same player labels at +5 s and +10 s")
                expect(loc("[data-starting-position]")).to_have_count(0)
            else:
                expect(loc("#round-story")).to_contain_text("Setup not confirmed")
                expect(loc("#round-story")).to_contain_text("Starting positions at +5 s")
                expect(loc("#round-story")).to_contain_text("5 CT Spawn" if tag==b"s" else "2 of 5 labels readable")
                seek=loc("[data-starting-position=spawn]")
                expect(seek).to_have_count(1)
                seek.focus(); page.keyboard.press("Enter")
                expect(loc("#replay-heading")).to_be_focused()
                tick=seek.get_attribute("data-moment-id")
                expect(loc("#viewer .bobby-viewer")).to_have_attribute("data-bobby-selected",tick)
                loc("#replay-back-evidence").click()
                expect(seek).to_be_focused()
                expect(loc("#viewer .bobby-viewer")).to_have_attribute("data-bobby-selected",tick)
            loc("#batch-team").select_option("Sample Team")
            if tag==b"c":
                expect(loc("#finding")).to_contain_text("5 Long A")
            else:
                expect(loc("#finding")).not_to_contain_text("CT Spawn")
                expect(loc("#finding")).to_contain_text("No confirmed setups")
                expect(loc("#evidence-note")).to_contain_text("0 classified")
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"),320)
        self.assertEqual(clicks,Counter(POST=3))
        self.assertEqual(errors,[])
