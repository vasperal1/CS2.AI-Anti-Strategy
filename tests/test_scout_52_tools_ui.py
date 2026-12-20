"""Focused Chromium coverage for the cache-only Tools user flow."""
import json
import os
import unittest
import test_scout_51_library_ui as support


@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"), "set BOBBY_TEST_CHROMIUM for local UI tests")
class ToolsBrowserTests(unittest.TestCase):
    def setUp(self):
        self.base = support.LocalDemoLibraryUI()
        self.addCleanup(self.base.doCleanups)
        self.base.setUp()
        self.page, self.expect = self.base.page, self.base.expect
        self.calls = []
        self.saved = None
        self.bad_tick = False
        payload = self.base.payload
        pin = payload["rounds"][0]["moments"][-1]
        self.tick, self.pin = pin["tick"], pin["id"]
        self.demo = {"demo_sha256": payload["demoSha256"], "coverage_key":"pistols",
                     "filename":"match.dem","map_name":"de_dust2","parser_version":"P1",
                     "evidence_version":"E1","rules_version":"R1"}
        self.item = {**self.demo,"round_number":1,"rule_key":"lurk:T","target_tick":self.tick,
                     "moment_id":self.pin,"side":"T","reason":"Coverage partial","can_jump":True,
                     "reviewable":True,"bobby_label":"Opposite-lane candidate","flagged_players":["Review Player"],
                     "existing_verdict":None,"note":""}
        self.page.unroute("**/api/**")
        self.page.route("**/api/**",self.from_api)

    def loc(self, selector):
        return self.page.locator(selector)

    def from_api(self, route):
        name=route.request.url.rsplit("/",1)[-1]
        if name not in ("review-queue","review-save","diagnostics","export-audit","cleanup-preview"):
            return self.base.api(route)
        self.assertEqual(route.request.headers.get("x-bobby-library-token"),"c"*64)
        args=route.request.post_data_json if route.request.post_data else {}
        self.calls.append((name,args))
        if name=="review-queue":
            if args.get("action")=="open":
                response={"report":self.base.payload,"round_number":1,"target_tick":self.tick+(1 if self.bad_tick else 0),
                          "moment_id":self.pin,"side":"T","team":"Sample Opponent"}
            else:
                review={**self.item,**({"existing_verdict":self.saved["verdict"],"note":self.saved["note"]} if self.saved else {})}
                rows=[review] if args.get("filter")!="reviewed" or self.saved else []
                if args.get("filter")=="unsure":
                    rows.append({**self.item,"rule_key":"round_coverage:T","round_number":13,"target_tick":None,
                                 "moment_id":None,"can_jump":False,"reviewable":False,"bobby_label":"Not recorded"})
                response={"items":rows,"next_offset":None,"demos":[self.demo]}
        elif name=="review-save":
            self.assertEqual(args["target_tick"],self.tick)
            self.assertNotIn("bobby_label",args)
            self.saved={**args,"bobby_label":"Opposite-lane candidate · Review Player"}
            response={"label":self.saved}
        elif name=="export-audit":
            response={"review_labels":[self.saved] if self.saved else []} if args.get("mode")=="verdicts" else {
                **self.demo,"coverage_summary":{"sampled_tick_count":2,"has_xyz":True,"has_last_place_name":None},
                **({} if args.get("metadata_only") else {"parsed_evidence":{"source":self.base.payload},
                    "rule_findings":{"rounds":[{"ids":[1,13]}]}})}
        elif name=="cleanup-preview":
            if args.get("kind")!="missing":
                return self.base.api(route)
            response={"count":1,"token":"scoped","review_labels_count":2,"review_notes_count":1}
        else:
            response={"parser_calls_this_session":0,"cache_hits_this_session":sum(a.get("action")=="open" for _,a in self.calls),
                      "rescouts_this_session":0,"schema_version":2,"db_bytes":300000,"wal_bytes":400000,"total_db_bytes":700000}
        route.fulfill(json=response)

    def enter(self, tool="review"):
        self.loc("#tools-open").press("Enter")
        self.expect(self.loc("#tools-view")).to_be_visible()
        self.expect(self.loc("#report-view")).to_be_hidden()
        self.expect(self.loc("#inventory-desk")).to_be_hidden()
        self.expect(self.loc("#workbench-crumb")).to_have_text("Tools")
        self.expect(self.loc("#tools-heading")).to_be_focused()
        if tool!="hub":
            self.loc("#tool-card-"+tool).click()

    def test_cache_jump_restore_verdict_and_exports(self):
        self.enter()
        self.expect(self.loc("#review-list .review-row")).to_have_count(2)
        unavailable=self.loc("#review-list .review-row").nth(1)
        self.expect(unavailable).to_contain_text("Not recorded")
        self.expect(unavailable.get_by_role("button",name="Jump to Replay")).to_have_count(0)
        self.expect(unavailable.get_by_role("button",name="Correct")).to_have_count(0)
        self.loc('[data-review-filter="lurk"]').click()
        row=self.loc("#review-list .review-row").first
        self.expect(row).to_contain_text("Flagged: Review Player")
        jump=row.get_by_role("button",name="Jump to Replay")
        jump.click()
        self.expect(self.loc("#tools-view")).to_be_hidden()
        self.expect(self.loc("#viewer [data-bobby-tick]")).to_have_text("Tick "+str(self.tick))
        self.loc("#replay-back-tools").click()
        self.expect(self.loc('[data-review-filter="lurk"]')).to_have_attribute("aria-pressed","true")
        self.expect(jump).to_be_focused()
        self.expect(row.locator("textarea")).to_be_hidden()
        row.get_by_role("button",name="Add note").click()
        row.locator("textarea").fill("Was too close to the main pack.")
        verdict=row.get_by_role("button",name="False Positive")
        verdict.click()
        self.expect(verdict).to_have_attribute("aria-pressed","true")
        self.loc('[data-review-filter="reviewed"]').click()
        self.expect(row.locator("textarea")).to_have_value("Was too close to the main pack.")
        self.loc("#tools-crumb").click()
        self.loc("#tool-card-inspector").click()
        self.loc("#audit-demo").select_option("1")
        self.expect(self.loc("#audit-versions")).to_contain_text("P1")
        self.expect(self.loc("#audit-coverage")).to_contain_text("Sampled tick count")
        self.expect(self.loc("#audit-coverage")).to_contain_text("Unavailable")
        for selector, key in [("#audit-download-evidence","source"),("#audit-download-findings","rounds")]:
            with self.page.expect_download() as advertised:
                self.loc(selector).click()
            result=advertised.value
            self.assertTrue(result.suggested_filename.startswith("CS2.AI - "))
            with open(result.path(),encoding="utf-8") as handle:
                content=json.load(handle)
            self.assertIn(key,content)
        self.loc("#tools-crumb").click()
        self.loc("#tool-card-diagnostics").click()
        with self.page.expect_download() as advertised:
            self.loc("#audit-download-verdicts").click()
        with open(advertised.value.path(),encoding="utf-8") as handle:
            self.assertIn("Review Player",json.load(handle)["review_labels"][0]["bobby_label"])
        self.expect(self.loc("#tool-diagnostics")).to_contain_text("0.7 MB")
        self.expect(self.loc("#tool-diagnostics dt").first).to_have_text("Parser calls this session")
        self.expect(self.loc("#tool-diagnostics dd").first).to_have_text("0")
        self.assertFalse(any(name in ("start","scout","open","state") for name,_ in self.base.calls))
        self.assertEqual(self.base.errors,[])

    def test_mismatched_tick_refused_home_and_orphan_warning(self):
        self.base.configured=True
        self.base.open_window()
        self.enter()
        self.bad_tick=True
        self.loc("#review-list .review-row").first.get_by_role("button",name="Jump to Replay").click()
        self.expect(self.loc("#review-status")).to_contain_text("no longer matches")
        self.expect(self.loc("#tools-view")).to_be_visible()
        self.expect(self.loc("#report-view")).to_be_hidden()
        self.loc("#tools-crumb").click()
        self.loc("#tool-card-diagnostics").click()
        self.loc("#tools-database").click()
        self.expect(self.loc("#settings-db-tab")).to_be_visible()
        self.loc("#storage-advanced summary").click()
        self.loc("#prune-missing").click()
        self.expect(self.loc("#prune-impact")).to_contain_text("2 saved review verdicts (1 with notes)")
        self.expect(self.loc("#prune-export-verdicts")).to_be_visible()
        with self.page.expect_download():
            self.loc("#prune-export-verdicts").click()
        self.expect(self.loc("#storage-notice")).to_contain_text("Nothing was removed")
        self.loc("#prune-cancel").click()
        self.loc("#settings-close").click()
        self.loc("#home-button").click()
        self.expect(self.loc("#folder-search")).to_be_focused()
        self.expect(self.loc("#tools-view")).to_be_hidden()
        self.assertFalse(any(name in ("cleanup","start","scout","open","state") for name,_ in self.base.calls))
        self.assertEqual(self.base.errors,[])

    def test_home_with_unavailable_folder_shows_empty_inventory(self):
        self.base.configured=True
        self.base.folder_status="stale"
        self.base.open_window()
        self.expect(self.loc("#remembered-status")).to_contain_text("unavailable")
        self.enter()
        self.loc("#home-button").press("Enter")
        self.expect(self.loc("#inventory-desk")).to_be_visible()
        self.expect(self.loc("#inventory-home-empty")).to_be_visible()
        self.expect(self.loc("#folder-inventory")).to_be_hidden()
        self.expect(self.loc("#remembered-pick")).to_be_focused()
        self.base.folder_status="ready"
        self.loc("#remembered-refresh").click()
        self.expect(self.loc("#folder-inventory")).to_be_visible()
        self.expect(self.loc("#inventory-home-empty")).to_be_hidden()
        self.assertFalse(any(name in ("start","scout","open","state") for name,_ in self.base.calls))

    def test_narrow_layout(self):
        self.page.set_viewport_size({"width":320,"height":620})
        self.enter()
        self.expect(self.loc("#review-list .review-row")).to_have_count(2)
        icon=self.loc("#tools-open svg")
        self.expect(icon).to_have_attribute("aria-hidden","true")
        self.expect(icon).to_have_attribute("stroke","currentColor")
        self.expect(icon.locator("use")).to_have_attribute("href","#bobby-icon-nav-tools")
        self.expect(self.loc("#bobby-icon-nav-tools > circle")).to_have_count(1)
        self.page.wait_for_function("""()=> {
            const box = document.querySelector("#tools-open svg use")?.getBBox();
            return Boolean(box && box.width>0 && box.height>0);
        }""")
        self.expect(icon).to_have_css("pointer-events","none")
        self.assertTrue(self.loc("#tools-view").evaluate("el=>el.scrollWidth <= el.clientWidth"))
        self.assertTrue(self.loc("#library-nav").evaluate("el=>el.scrollWidth <= el.clientWidth"))
