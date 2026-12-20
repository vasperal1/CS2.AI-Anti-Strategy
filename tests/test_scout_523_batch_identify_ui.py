"""Bulk Identify uses exact local tickets while keeping the Scout path untouched."""
import os
import unittest
import test_scout_51_library_ui as support


@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"), "set BOBBY_TEST_CHROMIUM for local UI tests")
class BatchIdentifyUI(unittest.TestCase):
    def setUp(self):
        self.ui=support.LocalDemoLibraryUI()
        self.addCleanup(self.ui.doCleanups)
        self.ui.setUp()
        self.page,self.expect=self.ui.page,self.ui.expect
        self.alpha="a"*32
        self.bravo="b"*32
        self.scope=self.alpha
        self.limited=False
        self.requests=[]
        self.hold=None
        self.pending=None
        self.reads=[]
        self.hints={}
        self.replies={}
        self.rows={self.alpha:[self.make_row(i) for i in range(28)],self.bravo:[self.make_row(100)]}
        for index in (0,1,2,3,5,27):
            self.rows[self.alpha][index]["canIdentifyTeams"]=True
        self.rows[self.alpha][2]["teamMatchup"]=["Already","Verified"]
        self.rows[self.alpha][3]["status"]="changed"
        self.hints[self.ident(1)]={"teamMatchup":None,"identificationStatus":"unknown"}
        self.rows[self.bravo][0]["canIdentifyTeams"]=True
        self.replies[self.ident(5)]=(422,{"error":"Cannot read this recording."})
        self.replies[self.ident(27)]=(200,{"teamMatchup":None,"identificationStatus":"unknown"})
        self.page.unroute("**/api/**")
        self.page.route("**/api/**",self.api)

    def ident(self, number):
        return f"{number+1:032x}"

    def make_row(self, number):
        return {"id":self.ident(number),"name":f"demo-{number:03d}.dem","size":72,"lastModified":10000,
                "availableModes":[],"status":"not_analyzed","canIdentifyTeams":False,"filePath":rf"C:\\Demo\\demo-{number:03d}.dem"}

    def api(self,route):
        action=route.request.url.rsplit("/",1)[-1]
        if action not in ("inventory","identify-teams","review-queue","diagnostics"):
            return self.ui.api(route)
        body=route.request.post_data_json if route.request.post_data else {}
        self.assertEqual(route.request.headers["x-bobby-library-token"],"c"*64)
        self.requests.append((action,body))
        if action=="inventory":
            self.scope=body.get("rootId",self.scope)
            entries=self.rows[self.alpha]+self.rows[self.bravo] if self.scope=="all" else self.rows[self.scope]
            entries=[{**entry,**self.hints.get(entry["id"],{})} for entry in entries]
            return route.fulfill(json={"status":"ready","rootId":self.scope,"roots":[
                {"id":self.alpha,"name":"North","folderPath":r"C:\Demo","status":"ready"},
                {"id":self.bravo,"name":"South","folderPath":r"D:\Demo","status":"ready"}],
                "folderName":"All folders" if self.scope=="all" else "North",
                "entries":entries,"limited":self.limited})
        if action=="identify-teams":
            self.assertEqual(list(body),["id"])
            identifier=body["id"]
            self.reads.append(identifier)
            status,result=self.replies.get(identifier,(200,{"teamMatchup":["Found Club","Other Club"],"identificationStatus":"identified"}))
            if self.hold==identifier:
                self.pending=(route,status,result)
                return
            if status==200:self.hints[identifier]=result
            return route.fulfill(status=status,json=result)
        if action=="review-queue":
            return route.fulfill(json={"items":[],"demos":[],"next_offset":None})
        return route.fulfill(json={"parser_calls_this_session":0,"cache_hits_this_session":0,
            "rescouts_this_session":0,"schema_version":2,"total_db_bytes":100000,"team_identifications_this_session":len(self.reads)})

    def loc(self, selector):
        return self.page.locator(selector)

    def ready(self):
        self.ui.open_window()
        self.expect(self.loc("#identify-all-teams")).to_be_visible()
        self.expect(self.loc("#identify-all-teams")).to_be_enabled()

    def no_scout(self):
        self.assertFalse(any(n in ("start","scout","open","state") for n,_ in self.ui.calls))
        self.assertEqual(self.ui.errors,[])

    def test_listing_scope_ignores_filters_and_pagination_and_skips_checked_unknown(self):
        self.limited=True
        self.ready()
        self.expect(self.loc("#identify-all-teams")).to_have_text("Identify listed demos")
        self.expect(self.loc("#identify-batch-note")).to_contain_text("Only listed demos are included (up to 160)")
        self.expect(self.loc("#folder-more")).to_be_visible()
        self.loc("#folder-search").fill("not-in-this-list")
        self.expect(self.loc(".folder-file")).to_have_count(0)
        self.loc("#folder-analysis-filter").select_option("analyzed")
        self.assertEqual(self.reads,[])
        self.loc("#identify-all-teams").click()
        self.expect(self.loc("#identify-batch-status")).to_contain_text("1 identified · 1 not verified · 1 failed")
        self.assertEqual(self.reads,[self.ident(0),self.ident(5),self.ident(27)])
        self.loc("#folder-search").fill("Found Club")
        self.loc("#folder-analysis-filter").select_option("all")
        self.expect(self.loc(".folder-file")).to_have_count(1)
        self.expect(self.loc(".folder-file").first).to_have_attribute("data-analysis-status","not_analyzed")
        self.no_scout()

    def test_stop_finishes_current_and_can_resume_all_without_repeating_unknowns(self):
        self.hold=self.ident(0)
        self.ready()
        self.expect(self.loc("#identify-all-teams")).to_have_text("Identify all teams")
        with self.page.expect_request("**/api/library/identify-teams"):
            self.loc("#identify-all-teams").click()
        self.expect(self.loc("#identify-batch-status")).to_contain_text("Identifying 1 of 3")
        self.expect(self.loc("#remembered-root")).to_be_disabled()
        self.expect(self.loc("#scout-mode")).to_be_disabled()
        self.loc("#identify-batch-stop").click()
        self.expect(self.loc("#identify-batch-status")).to_contain_text("Stopping after the current demo")
        self.assertEqual(self.reads,[self.ident(0)])
        route,status,result=self.pending
        self.hold=None
        self.hints[self.ident(0)]=result
        route.fulfill(status=status,json=result)
        self.expect(self.loc("#identify-batch-status")).to_contain_text("Stopped. 1 identified · 0 not verified · 0 failed. 2 not attempted.")
        self.assertEqual(self.reads,[self.ident(0)])
        self.expect(self.loc("#remembered-root")).to_be_enabled()
        self.loc("#remembered-root").select_option("all")
        self.expect(self.loc("#identify-batch-note")).to_contain_text("See All Folders")
        self.expect(self.loc("#identify-all-teams")).to_be_enabled()
        self.loc("#identify-all-teams").click()
        self.expect(self.loc("#identify-batch-status")).to_contain_text("1 identified · 1 not verified · 1 failed")
        self.assertEqual(self.reads,[self.ident(i) for i in (0,5,27,100)])
        self.loc("#tools-open").click()
        self.loc("#tool-card-diagnostics").click()
        diagnostics=self.loc("#tool-diagnostics")
        self.expect(diagnostics.locator("dd").first).to_have_text("0")
        self.expect(diagnostics.locator("dd").nth(3)).to_have_text("4")
        self.no_scout()

    def test_stale_ticket_stops_and_requires_refresh(self):
        self.replies[self.ident(0)]=(422,{"error":"The recording changed or is unavailable. Refresh the folder before scouting."})
        self.ready()
        self.loc("#identify-all-teams").click()
        self.expect(self.loc("#identify-batch-status")).to_contain_text("Refresh the folder before continuing.")
        self.assertEqual(self.reads,[self.ident(0)])
        self.expect(self.loc("#identify-all-teams")).to_be_disabled()
        self.expect(self.loc("#remembered-refresh")).to_be_enabled()
        self.no_scout()
