"""Run real same-document history and replay restoration in Chromium."""
import os
import unittest
import test_scout_52_tools_ui as support


@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"), "set BOBBY_TEST_CHROMIUM for native workbench UI")
class WorkbenchHistoryTests(unittest.TestCase):
    def setUp(self):
        self.base = support.ToolsBrowserTests()
        self.addCleanup(self.base.doCleanups)
        self.base.setUp()
        self.page,self.expect = self.base.page,self.base.expect
        self.loc = self.page.locator
        self.back, self.forward = self.loc("#workbench-back"), self.loc("#workbench-forward")
        self.expect(self.loc("#workbench-history")).to_be_visible()

    def tick(self,value):
        self.expect(self.loc("#viewer [data-bobby-tick]")).to_have_text("Tick "+str(value))

    def tools(self):
        self.expect(self.loc("#tools-view")).to_be_visible()

    def navigation(self):
        return self.page.evaluate("({url:location.href,state:history.state,len:history.length})")

    def scrub(self,key):
        self.loc("#viewer [data-bobby-scrub]").press(key)

    def mouse(self,button,mask):
        cdp=self.page.context.new_cdp_session(self.page)
        try:
            for kind,buttons in (("mousePressed",mask),("mouseReleased",0)):
                cdp.send("Input.dispatchMouseEvent",{"type":kind,"x":230,"y":145,"button":button,"buttons":buttons})
        finally:
            cdp.detach()

    def test_tools_exact_latest_tick_single_traversal_and_draft(self):
        self.expect(self.back).to_be_disabled()
        self.expect(self.forward).to_be_disabled()
        url=self.page.url
        self.assertNotIn("bobby_token",url)
        self.base.enter()
        self.expect(self.back).to_be_enabled()
        self.loc('[data-review-filter="lurk"]').click()
        self.loc("#review-map").select_option("de_dust2")
        self.loc("#review-hide-unaudited").check()
        row=self.loc("#review-list .review-row").first
        self.expect(row).to_be_visible()
        notes=row.locator("textarea")
        toggle=row.locator(".review-note-toggle")
        if toggle.count():
            toggle.click()
        notes.fill("unsaved navigation fixture")
        row.get_by_role("button",name="Jump to Replay").click()
        self.tick(self.base.tick)
        initial=self.navigation()
        self.assertEqual(set(initial["state"]),{"workbench","index"})
        self.assertEqual(initial["state"]["index"],3)
        self.scrub("Home")
        first_tick=self.base.base.payload["rounds"][0]["moments"][0]["tick"]
        self.assertNotEqual(first_tick,self.base.tick)
        self.tick(first_tick)
        self.assertEqual(self.navigation(),initial)
        self.mouse("back",8)
        self.tools()
        self.assertEqual(self.navigation()["state"]["index"],2)
        self.expect(self.loc('[data-review-filter="lurk"]')).to_have_attribute("aria-pressed","true")
        self.expect(self.loc("#review-map")).to_have_value("de_dust2")
        self.expect(self.loc("#review-hide-unaudited")).to_be_checked()
        self.expect(notes).to_have_value("unsaved navigation fixture")
        self.expect(row.get_by_role("button",name="Jump to Replay")).to_be_focused()
        self.mouse("forward",16)
        self.tick(first_tick)
        self.assertEqual(self.navigation(),initial)
        self.loc("#replay-back-tools").click()
        self.tools()
        self.expect(self.forward).to_be_enabled()
        self.page.evaluate("history.forward()")
        self.tick(first_tick)
        self.assertEqual(self.navigation()["url"],url)
        self.assertEqual(sum(args.get("action")=="open" for name,args in self.base.calls if name=="review-queue"),1)
        self.assertFalse(any(name in ("start","job","open","scout") for name,_ in self.base.base.calls))
        self.assertEqual(self.base.base.errors,[])

    def test_home_search_cache_open_and_history_branch(self):
        fixture=self.base.base
        fixture.saved=True
        fixture.entries[0].update(status="analyzed",availableModes=["pistols"])
        self.loc("#remembered-pick").click()
        search=self.loc("#folder-search")
        self.expect(search).to_be_visible()
        search.fill("game-1")
        self.page.get_by_role("button",name="Open game-1.dem",exact=True).click()
        last_tick=fixture.payload["rounds"][0]["moments"][-1]["tick"]
        self.scrub("End")
        self.tick(last_tick)
        first=self.navigation()
        self.back.click()
        self.expect(search).to_have_value("game-1")
        self.expect(search).to_be_focused()
        self.forward.click()
        self.tick(last_tick)
        self.assertEqual(self.navigation(),first)
        self.back.click()
        self.expect(search).to_have_value("game-1")
        self.base.enter()
        self.expect(self.forward).to_be_disabled()
        self.assertEqual(self.navigation()["state"]["index"],2)
        self.assertEqual([name for name,_ in fixture.calls].count("open"),1)
        self.assertFalse(any(name in ("start","job","scout") for name,_ in fixture.calls))
        self.assertEqual(fixture.errors,[])
