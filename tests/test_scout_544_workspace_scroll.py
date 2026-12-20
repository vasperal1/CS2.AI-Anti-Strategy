"""Verify the native desktop layout has one continuous, reachable workspace."""
import os
import unittest
import test_scout_52_tools_ui as tools_browser
import test_scout_51_library_ui as library_browser


@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"),"set BOBBY_TEST_CHROMIUM for local UI tests")
class ContinuousWorkspaceBrowserTests(unittest.TestCase):
    def assert_no_scrollport(self,node):
        self.assertNotIn(node.evaluate("e=>getComputedStyle(e).overflowY"),("auto","scroll","overlay"))

    def test_home_inventory_uses_workspace_scroll_and_keeps_sticky_columns(self):
        home=library_browser.LocalDemoLibraryUI()
        self.addCleanup(home.doCleanups)
        home.setUp()
        home.configured=True
        home.entries=[
            {"id":f"{i:032x}","name":f"tournament-map-{i:02}.dem","size":64,
             "lastModified":2000,"status":"analyzed","availableModes":["pistols"]}
            for i in range(1,39)
        ]
        home.open_window()
        host=home.loc("#workbench-canvas")
        table=home.loc("#folder-table-scroll")
        heading=table.locator(".inventory-columns")
        home.expect(heading).to_be_visible()
        self.assertGreater(home.loc("#folder-file-list .local-row").count(),15)
        self.assertIn(host.evaluate("e=>getComputedStyle(e).overflowY"),("auto","scroll"))
        for child in ("#inventory-desk","#folder-inventory","#folder-table-scroll"):
            self.assert_no_scrollport(home.loc(child))
        heading_offset=heading.bounding_box()["y"]-host.bounding_box()["y"]
        self.assertGreater(host.evaluate("(e,y)=>{e.scrollTop=y;return e.scrollTop;}",heading_offset+60),heading_offset)
        self.assertEqual(table.evaluate("e=>e.scrollTop"),0)
        self.assertEqual(heading.evaluate("e=>getComputedStyle(e).position"),"sticky")
        self.assertLessEqual(abs(heading.bounding_box()["y"]-host.bounding_box()["y"]),2)
        self.assertEqual(home.errors,[])

    def test_review_and_replay_share_the_outer_scrollport_not_inner_panes(self):
        tool=tools_browser.ToolsBrowserTests()
        self.addCleanup(tool.doCleanups)
        tool.setUp()
        tool.base.page.set_viewport_size({"width":1160,"height":575})
        tool.enter()
        host=tool.loc("#workbench-canvas")
        self.assertIn(host.evaluate("e=>getComputedStyle(e).overflowY"),("auto","scroll"))
        self.assert_no_scrollport(tool.loc("#tools-view"))
        tool.loc("#review-list .review-jump").first.click()
        tool.expect(tool.loc("#viewer [data-bobby-tick]")).to_have_text("Tick "+str(tool.tick))
        for selector in ("#workspace-controls","#round-list","#report-view","#replay-panel",".scout-panel"):
            with self.subTest(selector=selector):
                self.assert_no_scrollport(tool.loc(selector))
        self.assertGreater(host.evaluate("e=>{e.scrollTop=e.scrollHeight;return e.scrollTop;}"),0)
        self.assertEqual(tool.base.errors,[])
        self.assertFalse(any(action in ("start","job","scout") for action,_ in tool.base.calls))
