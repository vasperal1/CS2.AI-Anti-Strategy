"""The 5.4.0 Tools landing page and its dedicated same-document subpages."""
import os
import unittest
import test_scout_52_tools_ui as support


@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"), "set BOBBY_TEST_CHROMIUM for local UI tests")
class ToolsHubBrowserTests(unittest.TestCase):
    def setUp(self):
        self.base=support.ToolsBrowserTests()
        self.addCleanup(self.base.doCleanups)
        self.base.setUp()
        self.page,self.expect,self.loc=self.base.page,self.base.expect,self.base.loc

    def visible_page(self,tool,title):
        self.expect(self.loc("[data-tools-page]:visible")).to_have_count(1)
        self.expect(self.loc(f'[data-tools-page="{tool}"]')).to_be_visible()
        self.expect(self.loc("#workbench-crumb")).to_have_text(title)
        if tool=="hub":
            self.expect(self.loc("#tools-crumb")).to_be_hidden()
        else:
            self.expect(self.loc("#tools-crumb")).to_be_visible()
        self.expect(self.loc("#workspace-crumb-home")).to_be_visible()

    def stub_studio_lifecycle(self):
        # Exercise routing/lifecycle independently of Studio's native replay
        # fixture, which is covered by the separate Studio browser test.
        self.page.evaluate("""() => {
          const values={mounts:0,active:0,inactive:0};
          window.__hubStudio = values;
          window.BobbyStudio={attach(root,{request}) {
            if(root.id!=="tactical-studio"||typeof request!=="function")throw new Error("Missing Studio boundary");
            values.mounts++;
            const title=document.createElement("h2");
            title.tabIndex=-1;title.textContent="Tactical Studio";
            root.replaceChildren(title);
            return {activate(){values.active++;},deactivate(){values.inactive++;}};
          }};
        }""")

    def test_cards_open_each_dedicated_page_and_history_restores_breadcrumbs(self):
        self.stub_studio_lifecycle()
        self.base.enter("hub")
        self.visible_page("hub","Tools")
        self.expect(self.loc("#tools-hub [data-open-tool]")).to_have_count(4)
        self.assertEqual(self.base.calls,[])
        for tool,title in (("review","Review Queue"),("studio","Tactical Studio"),
                           ("inspector","Evidence & Findings Inspector"),("diagnostics","Session Diagnostics")):
            with self.subTest(tool=tool):
                self.loc("#tool-card-"+tool).click()
                self.visible_page(tool,title)
                self.loc("#workbench-back").click()
                self.visible_page("hub","Tools")
                self.loc("#workbench-forward").click()
                self.visible_page(tool,title)
                self.loc("#tools-crumb").click()
                self.visible_page("hub","Tools")
        self.assertEqual(self.page.evaluate("window.__hubStudio"),{"mounts":1,"active":2,"inactive":2})
        self.loc("#workspace-crumb-home").click()
        self.expect(self.loc("#tools-view")).to_be_hidden()
        self.expect(self.loc("#inventory-desk")).to_be_visible()
        self.assertFalse(any(name in ("start","job","open","scout","state") for name,_ in self.base.base.calls))
        self.assertEqual(self.base.base.errors,[])

    def test_dedicated_tools_history_preserves_review_and_inspector_states(self):
        self.base.enter()
        self.visible_page("review","Review Queue")
        self.loc('[data-review-filter="lurk"]').click()
        self.loc("#review-map").select_option("de_dust2")
        self.loc(".review-note-toggle").click()
        self.loc(".review-note-input").fill("draft preserved across Tools pages")
        self.loc("#tools-crumb").click()
        self.loc("#tool-card-inspector").click()
        self.loc("#audit-demo").select_option("1")
        self.expect(self.loc("#audit-versions")).to_contain_text("P1")
        self.loc("#workbench-back").click()
        self.visible_page("hub","Tools")
        self.loc("#workbench-back").click()
        self.visible_page("review","Review Queue")
        self.expect(self.loc("#review-map")).to_have_value("de_dust2")
        self.expect(self.loc('[data-review-filter="lurk"]')).to_have_attribute("aria-pressed","true")
        self.expect(self.loc(".review-note-input")).to_have_value("draft preserved across Tools pages")
        self.loc("#workbench-forward").click()
        self.visible_page("hub","Tools")
        self.loc("#workbench-forward").click()
        self.visible_page("inspector","Evidence & Findings Inspector")
        self.expect(self.loc("#audit-demo")).to_have_value("1")
        self.expect(self.loc("#audit-versions")).to_contain_text("P1")
        self.assertIsNone(self.base.saved)
        self.assertEqual(self.base.base.errors,[])

    def test_narrow_hub_has_visible_usable_breadcrumbs(self):
        self.page.set_viewport_size({"width":320,"height":620})
        self.base.enter("hub")
        self.visible_page("hub","Tools")
        self.loc("#tool-card-review").click()
        self.visible_page("review","Review Queue")
        self.loc("#tools-crumb").click()
        self.visible_page("hub","Tools")
        self.assertTrue(self.loc("#tools-hub").evaluate("el=>el.scrollWidth<=el.clientWidth"))
