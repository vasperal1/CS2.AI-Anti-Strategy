"""Focused 5.4.5: real user routes with a local geometry fixture, not parsing."""
import os
import unittest

import test_scout_opening_coverage_browser as flow
import test_scout_studio_browser as studio
from test_scout_candidate_maps_browser import candidate_round


def stage_info(page, root):
    return page.locator(root).evaluate("""el=>{
      const rect=node=>node.getBoundingClientRect();
      const map=el.querySelector('.bobby-viewer__map'), hud=el.querySelector('[data-bobby-hud]');
      const radar=el.querySelector('[data-bobby-local-radar]'), rail=el.querySelector('.bobby-viewer__rail');
      const ink=el.querySelector('#studio-canvas'), row=hud.querySelector('[data-bobby-hud-player]');
      return {top:rect(map).top,end:rect(map).bottom,height:rect(map).height,artWidth:rect(radar).width,
              artHeight:rect(radar).height,artX:rect(radar).left,artY:rect(radar).top,
              hudBottom:rect(hud).bottom,hudOverflow:getComputedStyle(hud).overflowY,
              hudRows:hud.querySelectorAll('[data-bobby-hud-player]').length,
              rowHeight:rect(row).height,columns:row.children.length,
              hudHeaders:hud.querySelectorAll('.bobby-hud__header').length,railTop:rect(rail).top,
              ink:ink?rect(ink).toJSON():null};
    }""")


@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"), "set BOBBY_TEST_CHROMIUM")
class RoomyReplayTests(unittest.TestCase):
    open_page = flow.OpeningCoverageBrowserTests.open_page
    submit = flow.OpeningCoverageBrowserTests.submit

    def assert_desktop(self, m):
        self.assertGreaterEqual(m["height"],778)
        self.assertGreaterEqual(m["artHeight"],725)
        self.assertAlmostEqual(m["artWidth"],m["artHeight"],delta=.5)
        self.assertAlmostEqual(m["artHeight"]/m["height"],596/640,delta=.015)
        self.assertGreaterEqual(m["railTop"],m["end"]-.5)
        self.assertLessEqual(m["hudBottom"],m["end"]+.5)
        self.assertEqual((m["hudRows"],m["hudHeaders"],m["hudOverflow"]),(10,2,"visible"))
        self.assertEqual(m["columns"],4)
        self.assertTrue(44<=m["rowHeight"]<=48,m)

    def test_normal_cache_route_below_large_map_remains_pointer_targetable(self):
        row=candidate_round(b"d","de_cache","Cache")
        page=self.open_page({"d":lambda mode:[row]})
        page.set_viewport_size({"width":1920,"height":1032})
        self.submit(page,"d",scope="pistols")
        v=page.locator("#viewer .bobby-viewer")
        self.expect(v).to_have_attribute("data-bobby-surface","art")
        before=stage_info(page,"#viewer")
        self.assert_desktop(before)
        route=page.locator("#route-details")
        summary=route.locator("summary").first
        self.expect(route).to_have_js_property("open",False)
        self.assertGreaterEqual(summary.bounding_box()["y"],v.locator(".bobby-viewer__foot").bounding_box()["y"])
        summary.scroll_into_view_if_needed()
        self.assertTrue(summary.evaluate("""e=>{
          const r=e.getBoundingClientRect();
          return e.contains(document.elementFromPoint(r.x+Math.min(10,r.width/2),r.y+r.height/2));
        }"""))
        summary.click()
        self.expect(route).to_have_js_property("open",True)
        self.expect(route.locator("#route-player")).to_be_visible()
        after=stage_info(page,"#viewer")
        self.assertAlmostEqual(after["height"],before["height"],delta=.5)
        page.set_viewport_size({"width":1280,"height":720})
        page.locator("#replay-heading").scroll_into_view_if_needed()
        short=stage_info(page,"#viewer")
        self.assertAlmostEqual(short["height"],540,delta=.5)
        self.assertLessEqual(short["railTop"]-short["end"],7)
        self.assertEqual(short["columns"],4)
        self.assertTrue(36<=short["rowHeight"]<=48,short)
        self.assertEqual(self.errors,[])

    def test_studio_ink_uses_identical_large_square_and_narrow_fallback(self):
        b=studio.TacticalStudioBrowserTests()
        self.addCleanup(b.doCleanups)
        b.setUp()
        b.page.set_viewport_size({"width":1920,"height":1032})
        b.enter()
        b.expect(b.loc("#studio-viewer .bobby-viewer")).to_have_attribute("data-bobby-surface","art")
        before=stage_info(b.page,"#studio-viewer")
        self.assert_desktop(before)
        for key,value in (("width","artWidth"),("height","artHeight"),("x","artX"),("y","artY")):
            self.assertAlmostEqual(before["ink"][key],before[value],delta=.8)
        b.loc("#studio-viewer [data-bobby-zoom-in]").click()
        after=stage_info(b.page,"#studio-viewer")
        self.assertAlmostEqual(after["ink"]["width"],after["artWidth"],delta=.8)
        self.assertAlmostEqual(after["ink"]["x"],after["artX"],delta=.8)
        b.loc("#studio-viewer [data-bobby-zoom-reset]").click()
        b.page.set_viewport_size({"width":795,"height":720})
        compact=stage_info(b.page,"#studio-viewer")
        self.assertLess(compact["height"],540)
        self.assertLessEqual(b.page.evaluate("document.documentElement.scrollWidth"),795)
        self.assertAlmostEqual(compact["artWidth"],compact["artHeight"],delta=.5)
        self.assertEqual(b.base.errors,[])
