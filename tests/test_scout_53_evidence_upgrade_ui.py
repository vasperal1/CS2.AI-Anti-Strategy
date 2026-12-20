"""5.3 native Home must not open old evidence or silently reparse it."""
import os
import unittest
import test_scout_51_library_ui as support


@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"), "set BOBBY_TEST_CHROMIUM for local UI tests")
class EvidenceUpgradeUI(unittest.TestCase):
    def setUp(self):
        self.base=support.LocalDemoLibraryUI()
        self.addCleanup(self.base.doCleanups)
        self.base.setUp()
        self.page,self.expect=self.base.page,self.base.expect
        self.base.entries[0].update(status="needs_rescout",error="Updated evidence format required",
                                    mapName="de_dust2",canIdentifyTeams=True)
        self.base.configured=True

    def loc(self, selector):
        return self.page.locator(selector)

    def open_window(self):
        self.base.open_window()
        self.row=self.loc('.local-row[data-analysis-status="needs_rescout"]').first
        self.expect(self.row).to_be_visible()
        self.expect(self.row.locator(".evidence-update-warning")).to_have_text("Updated evidence format required")

    def test_stale_rows_only_start_from_explicit_rescout(self):
        self.open_window()
        self.expect(self.loc("#edition-chip")).to_have_text("5.5.8 Desktop Preview")
        self.expect(self.row.locator("input[type=checkbox]")).to_be_disabled()
        self.expect(self.row.locator(".identify-teams")).to_be_hidden()
        self.assertFalse(any(n in ("start","open","scout") for n,_ in self.base.calls))
        self.loc("#folder-analysis-filter").select_option("needs_rescout")
        self.expect(self.loc(".local-row")).to_have_count(1)
        self.row.get_by_role("button",name="Re-scout game-1.dem",exact=True).press("Enter")
        self.expect(self.loc("#source-pill")).to_have_text("Real demo")
        self.assertEqual([data for name,data in self.base.calls if name=="start"],
                         [{"id":self.base.entries[0]["id"],"mode":"pistols"}])
        self.assertEqual([name for name,_ in self.base.calls].count("open"),1)
        self.loc("#home-button").press("Enter")
        self.loc("#folder-analysis-filter").select_option("all")
        self.expect(self.loc(".local-row").first).to_have_attribute("data-analysis-status","analyzed")
        self.expect(self.loc(".evidence-update-warning")).to_have_count(0)
        self.assertEqual(self.base.errors,[])

    def test_compatible_alternate_open_does_not_clear_selected_mode_upgrade(self):
        self.base.entries[0].update(availableModes=["regulation"],lastViewedMode="regulation")
        requests=[]
        expected_id=self.base.entries[0]["id"]
        self.page.unroute("**/api/**")
        def api(route):
            path=route.request.url.rsplit("/",1)[-1]
            if path=="open" and route.request.post_data_json.get("mode")=="regulation":
                self.assertEqual(route.request.post_data_json["id"],expected_id)
                requests.append(("open",route.request.post_data_json))
                route.fulfill(json={**self.base.payload,"mode":"regulation","replayState":None})
                return
            self.base.api(route)
        self.page.route("**/api/**",api)
        self.open_window()
        self.row.get_by_role("button",name="Open Regulation game-1.dem",exact=True).click()
        self.expect(self.loc("#scout-heading")).to_have_text("Regulation round browser")
        self.assertEqual(requests,[("open",{"id":expected_id,"mode":"regulation"})])
        self.assertFalse(any(n=="start" for n,_ in self.base.calls))
        self.loc("#home-button").click()
        self.expect(self.row).to_be_visible()
        self.expect(self.row.locator(".evidence-update-warning")).to_have_text("Updated evidence format required")
        self.row.get_by_role("button",name="Re-scout game-1.dem",exact=True).click()
        self.expect(self.loc("#source-pill")).to_have_text("Real demo")
        self.assertEqual([data for name,data in self.base.calls if name=="start"],[{"id":expected_id,"mode":"pistols"}])
        self.assertEqual(self.base.errors,[])
