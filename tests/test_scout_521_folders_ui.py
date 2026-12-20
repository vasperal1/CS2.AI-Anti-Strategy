"""Native-scoped folders and path UI. Fake only the private local API boundary."""
import os
import unittest
import test_scout_51_library_ui as support


@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"), "set BOBBY_TEST_CHROMIUM for local UI tests")
class NativePathsUI(unittest.TestCase):
    def setUp(self):
        self.base=support.LocalDemoLibraryUI()
        self.addCleanup(self.base.doCleanups)
        self.base.setUp()
        self.page,self.expect=self.base.page,self.base.expect
        self.ids=["a"*32,"b"*32]
        self.paths=[r"C:\Users\Test\<img data-untrusted src=x>\Falcons",
                    r"D:\Archive\AnotherVeryLongWindowsDirectoryWithMoreThanSixtyCharacters\Falcons"]
        self.roots=[]
        self.stale=set()
        self.scope="all"
        self.nested=False
        self.extra_names=[]
        self.team_matchups={}
        self.hints={}
        self.eligible=set()
        self.hold_identify=False
        self.held_identify=None
        self.calls=[]
        self.page.unroute("**/api/**")
        self.page.route("**/api/**",self.api)
        self.base.open_window()

    def loc(self,selector):
        return self.page.locator(selector)

    def api(self,route):
        endpoint=route.request.url.rsplit("/",1)[-1]
        if endpoint not in ("pick","inventory","disconnect","review-queue","diagnostics","identify-teams"):
            return self.base.api(route)
        data=route.request.post_data_json if route.request.post_data else {}
        self.assertEqual(route.request.headers.get("x-bobby-library-token"),"c"*64)
        self.calls.append((endpoint,data))
        if endpoint=="identify-teams":
            self.assertEqual(sorted(data),["id"])
            self.assertIn(data["id"],self.eligible)
            names=["Sample Squad","Sample Garnet"] if data["id"]=="1"*32 else None
            result={"teamMatchup":names,"identificationStatus":"identified" if names else "unknown"}
            self.hints[data["id"]]=result
            if self.hold_identify:
                self.held_identify=(route,result)
                return
            return route.fulfill(json=result)
        if endpoint=="review-queue":
            return route.fulfill(json={"items":[],"demos":[],"next_offset":None})
        if endpoint=="diagnostics":
            return route.fulfill(json={"parser_calls_this_session":0,"cache_hits_this_session":0,
                "rescouts_this_session":0,"schema_version":2,"total_db_bytes":3000,
                "team_identifications_this_session":sum(n=="identify-teams" for n,_ in self.calls)})
        if endpoint=="pick":
            choice=next(i for i in self.ids if i not in self.roots)
            self.roots.append(choice)
            if self.scope!="all":
                self.scope=choice
        if endpoint=="disconnect":
            self.roots.remove(data["rootId"])
            if self.scope not in self.roots:self.scope="all"
        if "rootId" in data and endpoint=="inventory":
            self.scope=data["rootId"]
        if "includeSubfolders" in data:
            self.nested=data["includeSubfolders"]
        root_ids=[r for r in self.roots if r==self.scope or self.scope=="all"]
        visible=[r for r in root_ids if r not in self.stale]
        entries=[]
        for root in visible:
            index=self.ids.index(root)
            prefix=self.paths[index]
            entries.append({"id":("1" if index==0 else "2")*32,"name":"same.dem","filePath":prefix+r"\same.dem",
                "rootId":root,"size":64,"lastModified":1700000000000,"status":"not_analyzed","availableModes":[]})
            if self.nested:
                entries.append({"id":("3" if index==0 else "4")*32,"name":"nested.dem","filePath":prefix+r"\2026\nested.dem",
                    "rootId":root,"size":64,"lastModified":1700000000000,"status":"not_analyzed","availableModes":[]})
        if self.extra_names and visible:
            root=visible[0]
            prefix=self.paths[self.ids.index(root)]+r"\2026"
            entries.extend({"id":str(i+5)*32,"name":name,"filePath":prefix+"\\"+name,
                "rootId":root,"size":64,"lastModified":1700000000000,"status":"not_analyzed","availableModes":[]}
                for i,name in enumerate(self.extra_names))
        for entry in entries:
            if entry["name"] in self.team_matchups:
                entry.update(teamMatchup=self.team_matchups[entry["name"]],status="analyzed",availableModes=["pistols"])
            if entry["id"] in self.eligible:
                entry["canIdentifyTeams"]=True
            entry.update(self.hints.get(entry["id"],{}))
        response={"roots":[{"id":r,"folderPath":self.paths[self.ids.index(r)],"name":"Falcons",
                            "status":"stale" if r in self.stale else "ready"} for r in self.roots],
                  "rootId":self.scope,"includeSubfolders":self.nested,
                  "status":"ready" if visible else "stale" if self.roots else "not-configured",
                  "folderName":"All folders" if self.scope=="all" else "Falcons",
                  "entries":entries}
        if self.scope in visible or len(self.roots)==1 and len(visible)==1:
            response["folderPath"]=self.paths[self.ids.index(visible[0])]
        route.fulfill(json=response)

    def add_first(self):
        self.expect(self.loc("#remembered-pick")).to_have_text("Add folder")
        self.loc("#remembered-pick").click()
        self.expect(self.loc("#folder-location-view")).to_have_text(self.paths[0])

    def test_path_details_native_only_and_narrow(self):
        self.add_first()
        self.expect(self.loc("#remembered-root option").first).to_have_text("See All Folders")
        self.expect(self.loc("#remembered-root option").last).to_have_text("Falcons")
        self.expect(self.loc("#folder-table-scroll .inventory-columns .inv-folder")).to_have_text("Path")
        self.assertEqual(self.loc("[data-untrusted]").count(),0)
        self.loc("#folder-location-view").press("Enter")
        self.expect(self.loc("#inventory-path-value")).to_have_value(self.paths[0])
        self.loc("#inventory-path-close").click()
        self.expect(self.loc("#inventory-path-value")).to_have_value("")
        self.page.set_viewport_size({"width":320,"height":650})
        row=self.loc(".folder-file.local-row").first
        self.assertTrue(row.evaluate("el=>el.scrollWidth<=el.clientWidth"))
        button=row.get_by_role("button",name="Show full path for same.dem")
        self.expect(button).to_be_visible()
        self.expect(button).to_have_text(self.paths[0])
        self.expect(button).to_have_attribute("title",self.paths[0])
        path_box=button.bounding_box()
        name_box=row.locator(".inv-name").bounding_box()
        actions_box=row.locator(".library-row-action").bounding_box()
        self.assertGreaterEqual(path_box["y"],name_box["y"]+name_box["height"]-1)
        self.assertLessEqual(path_box["x"]+path_box["width"],actions_box["x"]+1)
        button.press("Enter")
        self.expect(self.loc("#inventory-path-value")).to_have_value(self.paths[0]+r"\same.dem")
        self.expect(self.loc("#inventory-path-copy")).to_have_text("Copy full file path")
        self.page.keyboard.press("Escape")
        self.loc("#tools-open").click()
        self.expect(self.loc("#tools-view")).to_be_visible()
        self.expect(self.loc("#folder-location-view")).to_have_text("")
        self.expect(self.loc("#remembered-root option")).to_have_count(0)
        self.assertEqual(self.loc('.inventory-file-path[title]').count(),0)
        self.assertNotIn(self.paths[0],self.page.content())
        self.assertEqual(self.base.errors,[])

    def test_settings_folders_all_nested_restart_and_remove(self):
        self.add_first()
        self.expect(self.loc("#remembered-subfolders")).not_to_be_checked()
        self.loc("#settings-open").click()
        self.expect(self.loc("#settings-db-tab")).to_be_focused()
        self.loc("#settings-db-tab").press("ArrowDown")
        self.expect(self.loc("#settings-folders-tab")).to_be_focused()
        self.loc("#settings-folder-add").click()
        self.expect(self.loc("#settings-folder-list li")).to_have_count(2)
        for path in self.paths:self.expect(self.loc("#settings-folder-list")).to_contain_text(path)
        self.loc("#settings-close").click()
        rows=self.loc(".folder-file.local-row")
        self.expect(rows).to_have_count(2)
        self.expect(self.loc("#remembered-root")).to_have_value("all")
        self.expect(self.loc("#remembered-root option").nth(1)).to_contain_text("Falcons (")
        self.loc("#remembered-root").select_option(self.ids[1])
        self.expect(self.loc("#folder-location-view")).to_have_text(self.paths[1])
        self.loc("#remembered-root").select_option("all")
        self.expect(rows).to_have_count(2)
        self.expect(self.loc("#folder-location-view")).to_be_hidden()
        self.loc("#remembered-subfolders").check()
        self.expect(rows).to_have_count(4)
        self.assertIn(("inventory",{"includeSubfolders":True}),self.calls)
        self.base.open_window()
        self.expect(self.loc("#remembered-root")).to_have_value("all")
        self.expect(self.loc("#remembered-subfolders")).to_be_checked()
        self.expect(rows).to_have_count(4)
        self.stale.add(self.ids[1])
        self.loc("#remembered-refresh").click()
        self.expect(rows).to_have_count(2)
        self.expect(self.loc("#remembered-status")).to_contain_text("folder is unavailable")
        self.loc("#remembered-manage").click()
        self.expect(self.loc("#settings-folders-tab")).to_have_attribute("aria-selected","true")
        self.loc(f'#settings-folder-list button[data-folder-id="{self.ids[1]}"]').click()
        self.expect(self.loc("#settings-folder-list li")).to_have_count(1)
        self.assertIn(("disconnect",{"rootId":self.ids[1]}),self.calls)
        self.loc("#settings-close").click()
        self.expect(rows).to_have_count(2)
        self.assertFalse(any(name in ("start","scout","open","state") for name,_ in self.base.calls))
        self.assertFalse(any("path" in k.lower() for _,body in self.calls for k in body))
        self.assertEqual(self.base.errors,[])

    def test_native_filename_shortening_keeps_full_search_and_copy(self):
        self.extra_names=["1-00a05e64-1516-abcd-0000-000000000001-1-1.dem",
                          "1-00a05e64-1516-abcd-0000-000000000001-1-2.dem",
                          "1-12345678-1516-abcd-0000-000000000001-1-1.dem.zst",
                          "Warmup with team.dem"]
        self.add_first()
        rows=self.loc(".folder-file.local-row")
        self.expect(rows).to_have_count(5)
        self.expect(rows.locator(".inv-name")).to_have_text(
            ["same.dem","1-00a05e64…-1-1","1-00a05e64…-1-2","1-12345678…","Warmup with team.dem"])
        self.expect(rows.nth(1).locator(".inv-name")).to_have_attribute("title",self.extra_names[0])
        for width in (795,320):
            self.page.set_viewport_size({"width":width,"height":650})
            for label in rows.locator(".inv-name-compact").all():
                self.assertTrue(label.evaluate("el=>el.scrollWidth<=el.clientWidth"))
            rbox=rows.nth(1).bounding_box()
            action_box=rows.nth(1).locator(".library-row-action").bounding_box()
            self.assertLessEqual(action_box["x"]+action_box["width"],rbox["x"]+rbox["width"]+1)
            self.assertTrue(rows.nth(1).evaluate("el=>el.scrollWidth<=el.clientWidth"))
        self.loc("#folder-search").fill(self.extra_names[0])
        self.expect(rows).to_have_count(1)
        self.expect(rows.first.locator(".inv-name")).to_have_text("1-00a05e64…")
        parent=self.paths[0]+r"\2026"
        self.expect(rows.first.locator(".inventory-file-path")).to_have_text(parent)
        rows.first.locator(".inventory-file-path").click()
        full=parent+"\\"+self.extra_names[0]
        self.expect(self.loc("#inventory-path-value")).to_have_value(full)
        self.page.evaluate("""Object.defineProperty(navigator,'clipboard',{configurable:true,
            value:{writeText:async value=>{window.__copiedValue=value}}})""")
        self.loc("#inventory-path-copy").click()
        self.assertEqual(self.page.evaluate("window.__copiedValue"),full)
        self.assertFalse(any(name in ("start","scout","open") for name,_ in self.base.calls))
        self.assertEqual(self.base.errors,[])

    def test_verified_team_matchup_search_keeps_full_names(self):
        verified="1-00a05e64-1516-abcd-0000-000000000001-1-1.dem"
        unknown="Not analyzed - Sample Squad.dem"
        self.extra_names=[verified,unknown]
        self.team_matchups[verified]=["Blüe Squad","Sample-Garnet"]
        self.add_first()
        rows=self.loc(".folder-file.local-row")
        self.expect(rows).to_have_count(3)
        self.expect(self.loc("#folder-table-scroll .inventory-columns .inv-matchup")).to_have_text("Team Matchup")
        self.expect(rows.locator(".inv-matchup")).to_have_text(["—","Blüe Squad vs Sample-Garnet","—"])
        self.expect(rows.nth(1).locator(".inv-name")).to_have_attribute("title",verified)
        for query in ("BLUE! SQUAD","sample garnet","garnet vs blue",verified):
            self.loc("#folder-search").fill(query)
            self.expect(rows).to_have_count(1)
            self.expect(rows.first.locator(".inv-matchup")).to_have_text("Blüe Squad vs Sample-Garnet")
        self.page.set_viewport_size({"width":320,"height":650})
        name,team,path,actions=[rows.first.locator(sel).bounding_box() for sel in
            (".inv-name",".inv-matchup",".inventory-file-path",".library-row-action")]
        self.assertGreaterEqual(team["y"],name["y"]+name["height"]-1)
        self.assertGreaterEqual(path["y"],team["y"]+team["height"]-1)
        self.assertLessEqual(team["x"]+team["width"],actions["x"]+1)
        self.assertFalse(any(name in ("start","scout","open","state") for name,_ in self.base.calls))
        self.assertEqual(self.base.errors,[])

    def test_manual_identify_keeps_scout_status_and_separate_counter(self):
        self.extra_names=["unverified-team.dem","not-eligible.dem"]
        self.eligible={"1"*32,"5"*32}
        self.hold_identify=True
        self.add_first()
        rows=self.loc(".folder-file.local-row")
        self.expect(rows).to_have_count(3)
        self.expect(rows.nth(2).locator(".identify-teams")).to_be_hidden()
        self.loc("#folder-search").fill("same.dem")
        self.expect(rows).to_have_count(1)
        self.assertFalse(any(name=="identify-teams" for name,_ in self.calls))
        rows.first.locator(".identify-teams").click()
        self.expect(rows.first.locator(".matchup-label")).to_have_text("Identifying teams…")
        self.expect(rows.first.get_by_role("button",name="Scout same.dem",exact=True)).to_be_disabled()
        route,result=self.held_identify
        route.fulfill(json=result)
        self.hold_identify=False
        self.expect(rows.first.locator(".matchup-label")).to_have_text("Sample Squad vs Sample Garnet")
        self.expect(rows.first).to_have_attribute("data-analysis-status","not_analyzed")
        self.expect(rows.first.get_by_role("button",name="Scout same.dem",exact=True)).to_be_enabled()
        self.loc("#folder-search").fill("Sample-Garnet")
        self.expect(rows).to_have_count(1)
        self.loc("#folder-search").fill("unverified-team.dem")
        rows.first.locator(".identify-teams").click()
        self.expect(rows.first.locator(".matchup-label")).to_have_text("Teams not verified")
        self.expect(rows.first).to_have_attribute("data-analysis-status","not_analyzed")
        self.assertEqual([body for name,body in self.calls if name=="identify-teams"],[{"id":"1"*32},{"id":"5"*32}])
        self.loc("#tools-open").click()
        self.loc("#tool-card-diagnostics").click()
        diagnostics=self.loc("#tool-diagnostics")
        self.expect(diagnostics.locator("dt").nth(3)).to_have_text("Team identifications this session")
        self.expect(diagnostics.locator("dd").nth(3)).to_have_text("2")
        self.expect(diagnostics.locator("dd").first).to_have_text("0")
        self.base.open_window()
        self.loc("#folder-search").fill("Sample Squad")
        self.expect(rows).to_have_count(1)
        self.expect(rows.first).to_have_attribute("data-analysis-status","not_analyzed")
        self.assertEqual(sum(n=="identify-teams" for n,_ in self.calls),2)
        self.assertFalse(any(n in ("open","start","scout","state") for n,_ in self.base.calls))
        self.assertEqual(self.base.errors,[])
