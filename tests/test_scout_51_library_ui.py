"""Local library 5.1 behavior in Chromium. Mock only the native chooser/job/storage boundary."""
import os
import unittest
from test_scout_batch_http import InjectedServer, fixture_round
from bobby.scout_server import DEMO_MAGIC

@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"), "set BOBBY_TEST_CHROMIUM for local UI tests")
class LocalDemoLibraryUI(unittest.TestCase):
    def setUp(self):
        from playwright.sync_api import sync_playwright, expect
        self.expect=expect
        self.server=InjectedServer(lambda path, team: [fixture_round(1),fixture_round(2,"T")])
        self.addCleanup(self.server.stop)
        st,self.payload=self.server.submit(DEMO_MAGIC+b"Bobby51 demo fixture")
        self.assertEqual(st,200)
        driver=sync_playwright().start(); self.addCleanup(driver.stop)
        self.browser=driver.chromium.launch(executable_path=os.environ["BOBBY_TEST_CHROMIUM"],headless=True)
        self.addCleanup(self.browser.close)
        self.entries=[{"id":("1" if i==0 else "2")*32,"name":f"game-{i+1}.dem","size":64,"lastModified":2000,
                       "status":"not_analyzed","availableModes":[]} for i in range(2)]
        self.calls=[]; self.state=None; self.configured=False; self.saved=False
        self.fresh=False;self.snapshots=[];self.folder_status="ready";self.fail_next=False
        self.db_size=3400000
        self.page=self.browser.new_page(viewport={"width":1140,"height":760})
        self.errors=[];self.page.on("pageerror", lambda exc:self.errors.append(str(exc)))
        self.page.route("**/api/**",self.api)
        self.open_window()
    def open_window(self):
        self.page.goto("about:blank")
        self.page.goto(self.server.origin+"/#bobby_token="+("c"*64))
        self.expect(self.loc("#parser-status")).to_have_text("Local parser ready")
        self.expect(self.loc("#remembered-library")).to_be_visible()
    def loc(self,x):return self.page.locator(x)
    def api(self,route):
        req=route.request
        name=req.url.rsplit("/",1)[-1]
        if name=="health":
            h=route.fetch().json()
            h.update(rememberedLibraryAvailable=True,localDemoLibraryAvailable=True)
            route.fulfill(json=h); return
        body=req.post_data_json if req.post_data else {}
        self.calls.append((name,body))
        self.assertEqual(req.headers.get("x-bobby-library-token"),"c"*64)
        if name in ("inventory","pick","disconnect"):
            if name=="pick":self.configured=True
            if name=="disconnect":self.configured=False
            res={"status":self.folder_status if self.configured else "not-configured","entries":self.entries,"folderName":"Demo folder"}
        elif name=="start":
            self.entries[0]["status"]="analyzing";res={"jobId":"demo-test","status":"analyzing"}
        elif name=="job":
            if self.fail_next:
                self.fail_next=False; self.entries[0]["status"]="failed"; self.entries[0]["error"]="Recording is incomplete."
                res={"status":"failed","error":"Recording is incomplete."}
            else:
                self.entries[0].update(status="analyzed",availableModes=["pistols"],mapName="de_dust2")
                self.saved=True;res={"status":"complete"}
        elif name=="open":
            self.assertTrue(self.saved)
            res={**self.payload,"replayState":self.state}
        elif name=="state":
            self.state=body;res={"ok":True}
        elif name in ("storage","optimize"):
            if name=="optimize": self.db_size=2800000 if self.saved else 4096
            res={"dbBytes":self.db_size,"analyzedCount":int(self.saved),"missingCount":0}
        elif name=="cleanup-preview": res={"token":"scoped","count":int(self.saved)}
        elif name=="cleanup":
            self.assertEqual(body,{"token":"scoped"});self.saved=False
            self.entries[0].update(status="not_analyzed",availableModes=[])
            self.state=None;self.db_size=4096
            res={"removed":1}
        else: raise AssertionError("unexpected route "+name)
        route.fulfill(json=res)
    def test_pick_save_restore_and_safe_cleanup(self):
        p=self.page
        self.expect(self.loc("#sample-button")).to_be_hidden()
        self.expect(self.loc("#folder-picker-label")).to_be_hidden()
        self.loc("#remembered-pick").click()
        rows=self.loc(".local-row")
        self.expect(rows).to_have_count(2)
        self.assertFalse(any(name=="start" for name,_ in self.calls))
        self.loc("#folder-analysis-filter").select_option("analyzed")
        self.expect(rows).to_have_count(0);self.expect(self.loc("#folder-empty-filter")).to_be_visible()
        self.loc("#folder-analysis-filter").select_option("all")
        p.get_by_role("button",name="Scout game-1.dem",exact=True).click()
        self.expect(self.loc("#source-pill")).to_have_text("Real demo")
        moment=self.payload["rounds"][0]["moments"][-1]
        self.loc("#viewer [data-bobby-scrub]").evaluate("e=>{e.value=e.max;e.dispatchEvent(new Event('input',{bubbles:true}))}")
        self.page.wait_for_timeout(100)
        self.assertIsNotNone(self.state,(self.calls, self.errors, self.payload.get("recording"), self.payload["rounds"][0].get("source"), self.loc("#selected-round").text_content()))
        self.assertEqual(self.state["tick"],moment["tick"])
        self.open_window()
        self.expect(p.get_by_role("button",name="Open game-1.dem")).to_be_visible()
        p.get_by_role("button",name="Open game-1.dem").click()
        self.expect(self.loc("#viewer [data-bobby-tick]")).to_contain_text(str(moment["tick"]))
        self.assertEqual([name for name,_ in self.calls].count("start"),1)
        self.loc("#settings-open").click()
        self.expect(self.loc("#storage-summary")).to_have_text("3.4 MB on disk · 1 saved · 0 confirmed missing")
        self.loc("#db-optimize").click(); self.expect(self.loc("#storage-notice")).to_contain_text("Optimization complete")
        self.expect(self.loc("#storage-summary")).to_contain_text("2.8 MB")
        self.loc("#storage-advanced summary").click()
        self.loc("#prune-old").click(); self.expect(self.loc("#prune-confirm")).to_be_visible()
        self.loc("#prune-cancel").click()
        self.loc("#db-reset").click(); self.expect(self.loc("#prune-cancel")).to_be_focused()
        self.expect(self.loc("#prune-impact")).to_contain_text("findings, and replay positions")
        self.assertFalse(any(name=="cleanup" for name,_ in self.calls))
        self.loc("#prune-cancel").click()
        self.expect(self.loc("#db-reset")).to_be_focused()
        self.loc("#db-reset").click()
        self.loc("#prune-apply").click()
        self.expect(self.loc("#storage-notice")).to_contain_text("Your remembered folder and demo files were kept")
        self.expect(self.loc("#storage-summary")).to_contain_text("<0.1 MB on disk · 0 saved")
        self.loc("#settings-close").click()
        self.expect(rows.first).to_have_attribute("data-analysis-status","not_analyzed")
        self.assertTrue(self.configured)
        self.assertEqual(self.errors,[])
    def test_mixed_selection_opens_cached_and_scouts_only_new(self):
        self.entries[1].update(status="analyzed",availableModes=["pistols"])
        self.loc("#remembered-pick").click()
        self.expect(self.loc(".local-row")).to_have_count(2)
        for checkbox in self.loc(".local-row input[type=checkbox]").all(): checkbox.check()
        self.expect(self.loc("#scout-label")).to_contain_text("Scout & open")
        self.loc("#scout-button").click()
        self.expect(self.loc("#source-pill")).to_have_text("Real demos")
        starts=[body["id"] for name,body in self.calls if name=="start"]
        opens=[body["id"] for name,body in self.calls if name=="open"]
        self.assertEqual(starts,[self.entries[0]["id"]]);self.assertEqual(opens,[entry["id"] for entry in self.entries])
        self.assertEqual(self.errors,[])
    def test_workspace_navigation_is_a_48px_permanent_rail(self):
        nav=self.page.get_by_role("navigation",name="Workspace navigation")
        for width in (1140,320):
            self.page.set_viewport_size({"width":width,"height":620})
            self.expect(nav).to_be_visible()
            buttons=[nav.get_by_role("button",name=name,exact=True) for name in ("Home","Tools","Settings")]
            for button in buttons:
                self.expect(button).to_have_count(1)
                icon=button.locator("svg")
                self.expect(icon).to_be_visible()
                self.expect(icon).to_have_attribute("aria-hidden","true")
                self.expect(icon).to_have_attribute("focusable","false")
                self.expect(icon).to_have_attribute("stroke","currentColor")
                self.expect(icon).to_have_css("pointer-events","none")
            self.expect(self.loc("header :is(#home-button,#settings-open)")).to_have_count(0)
            self.assertEqual(self.loc("#workspace-controls > section.intake").get_attribute("aria-labelledby"),"library-heading")
            self.expect(self.loc("#workspace-controls #remembered-pick")).to_be_visible()
            self.expect(self.loc("#workspace-controls #scout-mode")).to_be_visible()
            self.assertLessEqual(self.loc("#library-heading").bounding_box()["height"],1)
            self.page.mouse.move(width-12,100)
            buttons[0].focus()
            buttons[0].press("Tab")
            self.expect(buttons[1]).to_be_focused()
            buttons[1].press("Tab")
            self.expect(buttons[2]).to_be_focused()
            self.expect(self.loc("#library-nav .rail-tooltip").nth(2)).to_be_visible()
            buttons[2].press("Escape")
            self.expect(self.loc("#library-nav .rail-tooltip").nth(2)).to_be_hidden()
            buttons[0].hover()
            self.expect(self.loc("#library-nav .rail-tooltip").first).to_be_visible()
            rail=self.loc("#library-pane").bounding_box()
            workspace=self.loc("#workbench-canvas").bounding_box()
            self.assertEqual(rail["width"],48)
            self.assertEqual(workspace["x"],rail["x"]+48)
            coords=[b.bounding_box() for b in buttons]
            self.assertTrue(all(r["x"]==coords[0]["x"] and r["x"]+r["width"]<=rail["x"]+48 for r in coords))
            self.assertLess(coords[0]["y"],coords[1]["y"])
            self.assertLess(coords[1]["y"],coords[2]["y"])
            self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"),width)
    def test_home_and_settings_preserve_replay_without_parsing(self):
        self.loc("#remembered-pick").click()
        self.page.get_by_role("button",name="Scout game-1.dem",exact=True).click()
        self.expect(self.loc("#source-pill")).to_have_text("Real demo")
        self.expect(self.loc("#library-edit")).to_be_hidden()
        self.expect(self.loc("#settings-db-panel")).to_be_hidden()
        moment=self.payload["rounds"][0]["moments"][-1]
        self.loc("#viewer [data-bobby-scrub]").press("End")
        self.expect(self.loc("#viewer [data-bobby-tick]")).to_contain_text(str(moment["tick"]))
        self.loc("#settings-open").press("Enter")
        self.expect(self.page.get_by_role("dialog",name="Settings")).to_be_visible()
        self.expect(self.page.get_by_role("tab",name="Database",selected=True)).to_be_focused()
        self.page.keyboard.press("Escape")
        self.expect(self.loc("#settings-open")).to_be_focused()
        self.expect(self.loc("#viewer [data-bobby-tick]")).to_contain_text(str(moment["tick"]))
        before=len([n for n,_ in self.calls if n in ("start","open","scout")])
        self.loc("#home-button").press("Enter")
        self.expect(self.loc("#folder-search")).to_be_focused()
        self.expect(self.loc("#report-view")).to_be_hidden()
        self.assertEqual(len([n for n,_ in self.calls if n in ("start","open","scout")]),before)
        self.page.get_by_role("button",name="Open game-1.dem").click()
        self.expect(self.loc("#viewer [data-bobby-tick]")).to_contain_text(str(moment["tick"]))
        self.assertEqual([n for n,_ in self.calls].count("start"),1)
        self.assertEqual(self.errors,[])
    def test_delayed_settings_close_does_not_steal_home_focus(self):
        self.loc("#remembered-pick").click()
        self.page.get_by_role("button",name="Scout game-1.dem",exact=True).click()
        self.expect(self.loc("#source-pill")).to_have_text("Real demo")
        self.loc("#settings-open").click()
        self.expect(self.loc("#storage-summary")).to_contain_text("1 saved")
        self.expect(self.loc("#settings-close")).to_be_visible()
        # Run both transitions in the same browser task, so the dialog's
        # queued close event fires only after Home establishes its focus.
        focus=self.page.evaluate("""() => new Promise(resolve => {
          const settings=document.getElementById("settings-dialog");
          settings.addEventListener("close",()=>requestAnimationFrame(()=>resolve(document.activeElement.id)),{once:true});
          settings.close();
          document.getElementById("home-button").click();
        })""")
        self.assertEqual(focus,"folder-search")
        self.expect(self.loc("#folder-search")).to_be_focused()
    def test_empty_database_reset_still_requires_confirmation(self):
        self.page.set_viewport_size({"width":320,"height":620})
        self.loc("#settings-open").click()
        self.expect(self.loc("#storage-summary")).to_contain_text("0 saved")
        self.assertTrue(self.loc("#settings-dialog").evaluate("el=>el.scrollWidth <= el.clientWidth"))
        self.loc("#db-reset").click()
        self.expect(self.loc("#prune-confirm")).to_be_visible()
        self.assertIn(("cleanup-preview",{"kind":"reset"}),self.calls)
        self.assertFalse(any(n=="cleanup" for n,_ in self.calls))
        self.page.keyboard.press("Escape")
        self.expect(self.loc("#settings-open")).to_be_focused()
        self.assertFalse(any(n in ("cleanup","start","open","scout") for n,_ in self.calls))
    def test_changed_failed_stale_and_mobile(self):
        self.page.set_viewport_size({"width":375,"height":760})
        self.entries[0]["status"]="changed"; self.loc("#remembered-pick").click()
        self.fail_next=True
        self.page.get_by_role("button",name="Re-scout game-1.dem").click()
        self.expect(self.page.get_by_role("button",name="Retry game-1.dem")).to_be_visible()
        self.expect(self.loc(".local-row").first).to_contain_text("Recording is incomplete")
        self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        self.folder_status="stale";self.loc("#remembered-refresh").click()
        self.expect(self.loc("#remembered-status")).to_contain_text("unavailable")
        self.expect(self.loc("#folder-inventory")).to_be_hidden()
        self.assertEqual(self.errors,[])

if __name__=="__main__":unittest.main()
