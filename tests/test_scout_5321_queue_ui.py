"""Browser proof for compact queue cards, exact flag identity and history snapshots."""
import os
import unittest
import test_scout_52_tools_ui as baseline


@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"), "set BOBBY_TEST_CHROMIUM for local UI tests")
class CompactQueueBrowserTests(unittest.TestCase):
    def setUp(self):
        self.base=baseline.ToolsBrowserTests()
        self.addCleanup(self.base.doCleanups)
        self.base.setUp()
        self.page,self.expect,self.loc=self.base.page,self.base.expect,self.base.loc
        self.item=self.base.item
        self.saved={}
        self.calls=[]
        self.data=[
            self.item,
            {**self.item,"rule_key":"primary_tactic:CT","coverage_key":"regulation",
             "side":"CT","bobby_label":"Second flag"},
            {**self.item,"rule_key":"round_coverage:recording","target_tick":None,
             "moment_id":None,"can_jump":False,"reviewable":False,"bobby_label":"First gap"},
            {**self.item,"rule_key":"primary_tactic:T","target_tick":None,
             "moment_id":None,"can_jump":False,"reviewable":False,"bobby_label":"Second gap"},
            {**self.item,"demo_sha256":"e"*64,"map_name":"de_cache","filename":"other.dem","can_jump":False,
             "reviewable":False,"bobby_label":"Unaudited example","existing_verdict":"ignore","note":"Prior verdict"},
        ]
        self.page.unroute("**/api/**")
        self.page.route("**/api/**",self.api)

    def api(self,route):
        name=route.request.url.rsplit("/",1)[-1]
        args=route.request.post_data_json if route.request.post_data else {}
        if (name not in ("review-queue","review-save") or args.get("action")=="open"):
            return self.base.from_api(route)
        self.assertEqual(route.request.headers.get("x-bobby-library-token"),"c"*64)
        self.calls.append((name,args))
        identity=lambda r:tuple(r[k] for k in ("demo_sha256","coverage_key","round_number","rule_key","target_tick"))
        if name=="review-save":
            match=next(r for r in self.data if identity(r)==identity(args))
            self.assertNotIn("bobby_label",args)
            verdict={**args,"bobby_label":match["bobby_label"]}
            match.update(existing_verdict=args["verdict"],note=args["note"])
            self.saved[identity(args)]=verdict
            route.fulfill(json={"label":verdict})
            return
        rows=list(self.data)
        if args["filter"]=="reviewed":
            rows=[r for r in rows if r.get("existing_verdict")]
        if args["filter"]=="lurk":
            rows=[r for r in rows if r["rule_key"]=="lurk:T"]
        if args.get("hide_unaudited"):
            rows=[r for r in rows if r["map_name"] in ("de_dust2","de_mirage","de_ancient")]
        if args.get("map_name"):
            rows=[r for r in rows if r["map_name"]==args["map_name"]]
        low=args["offset"];high=low+args["limit"]
        route.fulfill(json={"items":rows[low:high],"total_count":len(rows),"next_offset":high if high<len(rows) else None,
                           "demos":[self.base.demo]})

    def test_exact_groups_keep_independent_verdicts_notes_and_unanchored_rows(self):
        self.base.enter()
        groups=self.loc(".review-group")
        self.expect(groups).to_have_count(3)
        flags=groups.first.locator(".review-row")
        self.expect(flags).to_have_count(2)
        for i in range(2):
            self.expect(flags.nth(i).locator("textarea")).to_be_hidden()
            self.expect(flags.nth(i).get_by_role("button",name="Add note")).to_have_attribute("aria-expanded","false")
        self.expect(groups.nth(1)).to_contain_text("First gap")
        self.expect(groups.nth(2)).to_contain_text("Second gap")
        self.expect(groups.nth(2).get_by_role("button",name="Add note")).to_have_count(0)
        ct=flags.nth(1);t=flags.nth(0)
        self.expect(ct).to_contain_text("Primary tactic · CT")
        ct.get_by_role("button",name="Add note").click()
        ct.locator("textarea").fill("CT positioning")
        t.get_by_role("button",name="False Positive").click()
        self.expect(t.locator("textarea")).to_be_visible()
        self.expect(t.get_by_role("button",name="False Positive")).to_have_attribute("aria-pressed","true")
        self.assertEqual(len(self.saved),1)
        self.assertEqual(next(iter(self.saved.values()))["note"],"")
        ct.get_by_role("button",name="Correct").click()
        self.expect(ct.get_by_role("button",name="Correct")).to_have_attribute("aria-pressed","true")
        self.assertEqual({(r["rule_key"],r["coverage_key"],r["note"]) for r in self.saved.values()},
                         {("lurk:T","pistols",""),("primary_tactic:CT","regulation","CT positioning")})
        self.loc('[data-review-filter="reviewed"]').click()
        self.expect(self.loc(".review-row")).to_have_count(3)
        self.expect(self.loc(".review-row").nth(1).locator("textarea")).to_have_value("CT positioning")
        self.expect(self.loc(".review-row").last).to_contain_text("Prior verdict")

    def test_filters_independent_of_inspector_and_applied_before_paging(self):
        self.data.extend({**self.item,"target_tick":self.base.tick+i,"map_name":"de_dust2"} for i in range(1,43))
        self.base.enter()
        self.expect(self.loc("#review-list .review-row")).to_have_count(30)
        self.expect(self.loc("#review-hide-unaudited")).to_be_checked()
        self.expect(self.loc("#review-next")).to_be_visible()
        self.loc("#review-next").click()
        self.expect(self.loc("#review-list .review-row")).to_have_count(16)
        self.assertEqual(self.calls[-1][1]["offset"],30)
        self.loc("#review-map").select_option("de_cache")
        self.expect(self.loc("#review-list .review-row")).to_have_count(0)
        self.assertEqual(self.calls[-1][1]["offset"],0)
        self.assertEqual(self.calls[-1][1]["map_name"],"de_cache")
        self.loc("#tools-crumb").click()
        self.loc("#tool-card-inspector").click()
        self.expect(self.loc("#audit-demo option")).to_have_count(2)
        self.assertNotIn("map_name",self.calls[-1][1])
        self.loc("#workbench-back").click()
        self.expect(self.loc("#tools-hub")).to_be_visible()
        self.loc("#workbench-back").click()
        self.expect(self.loc("#review-map")).to_have_value("de_cache")
        self.loc('[data-review-filter="lurk"]').click()
        self.expect(self.loc("#review-hide-unaudited")).to_be_checked()
        self.loc('[data-review-filter="reviewed"]').click()
        self.expect(self.loc("#review-hide-unaudited")).not_to_be_checked()
        self.expect(self.loc("#review-list .review-row")).to_have_count(1)
        self.loc("#review-hide-unaudited").check()
        self.expect(self.loc("#review-list .review-row")).to_have_count(0)
        self.loc('[data-review-filter="unsure"]').click()
        self.loc("#review-hide-unaudited").uncheck()
        self.expect(self.loc("#review-list .review-row")).to_have_count(1)
        self.loc('[data-review-filter="reviewed"]').click()
        self.expect(self.loc("#review-hide-unaudited")).to_be_checked()
        self.expect(self.loc("#review-list .review-row")).to_have_count(0)

    def test_return_to_tools_keeps_original_flag_and_unsaved_draft(self):
        self.data=[{**self.item,"target_tick":self.base.tick+x,"can_jump":False,"reviewable":False}
                   for x in range(1,44)]+[self.item]
        self.base.enter()
        self.loc("#review-map").select_option("de_dust2")
        self.expect(self.loc("#review-next")).to_be_visible()
        self.loc("#review-next").click()
        self.expect(self.loc("#review-list .review-row")).to_have_count(14)
        target=self.loc("#review-list .review-row").last
        target.get_by_role("button",name="Add note").click()
        target.locator("textarea").fill("Unsaved draft")
        jump=target.get_by_role("button",name="Jump to Replay")
        jump.scroll_into_view_if_needed()
        y=self.loc("#workbench-canvas").evaluate("node=>node.scrollTop")
        self.assertGreater(y,0)
        jump.click()
        self.expect(self.loc("#viewer [data-bobby-tick]")).to_have_text("Tick "+str(self.base.tick))
        self.loc("#replay-back-tools").click()
        self.expect(self.loc("#review-map")).to_have_value("de_dust2")
        self.expect(self.loc("#review-hide-unaudited")).to_be_checked()
        self.expect(self.loc("#review-prev")).to_be_visible()
        self.expect(jump).to_be_focused()
        self.expect(target.locator("textarea")).to_have_value("Unsaved draft")
        self.assertAlmostEqual(self.loc("#workbench-canvas").evaluate("node=>node.scrollTop"),y,delta=2)
        self.assertEqual(self.saved,{})
        self.assertEqual(self.base.base.errors,[])
