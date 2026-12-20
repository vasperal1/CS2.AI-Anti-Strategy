"""Studio drawing tools through the real player and saved-annotation flow."""
import os
import unittest

import test_scout_studio_browser as support


@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"), "set BOBBY_TEST_CHROMIUM")
class StudioShapesBrowserTests(unittest.TestCase):
    def setUp(self):
        self.b=support.TacticalStudioBrowserTests()
        self.addCleanup(self.b.doCleanups)
        self.b.setUp()
        self.page,self.expect,self.loc=self.b.page,self.b.expect,self.b.loc
        self.page.set_viewport_size({"width":1536,"height":990})
        self.canvas=self.loc("#studio-canvas")
        self.map=self.loc("#studio-viewer .bobby-viewer__map")

    def drag(self,start,end):
        self.canvas.scroll_into_view_if_needed()
        rect=self.canvas.bounding_box()
        def pixel(p):return (rect["x"]+rect["width"]*p[0],rect["y"]+rect["height"]*p[1])
        self.page.mouse.move(*pixel(start));self.page.mouse.down()
        self.page.mouse.move(*pixel(end),steps=8);self.page.mouse.up()

    def pixels(self,places):
        return self.canvas.evaluate("""(c,points)=>points.map(([fx,fy])=>{
          const data=c.getContext('2d').getImageData(Math.round(fx*c.width)-3,Math.round(fy*c.height)-3,7,7).data;
          const colors=[];
          for(let i=0;i<data.length;i+=4)if(data[i+3]>170)colors.push(Array.from(data.slice(i,i+3)).join(','));
          return [...new Set(colors)];
        })""",places)

    def test_transformed_arrow_and_circle_save_and_undo_with_two_endpoints(self):
        self.b.enter()
        self.loc("#studio-viewer [data-bobby-zoom-in]").click()
        self.map.scroll_into_view_if_needed()
        box=self.map.bounding_box()
        x,y=box["x"]+box["width"]/2,box["y"]+box["height"]/2
        self.page.mouse.move(x,y);self.page.mouse.down(button="middle")
        self.page.mouse.move(x+34,y+23,steps=6);self.page.mouse.up(button="middle")
        self.assertNotEqual(self.map.get_attribute("data-bobby-pan-x"),"0")
        self.loc('[data-studio-marker="blue"]').click()
        self.map.focus();self.page.keyboard.press("3")
        self.drag((.32,.28),(.67,.28))
        # A blue arrow has a shaft and distinct diagonal head, not a freehand path.
        near_head=self.canvas.evaluate("c=>[.67-10/c.width,.28+6/c.height]")
        shaft,head=self.pixels([[.5,.28],near_head]);blue="59,130,246"
        self.assertIn(blue,shaft);self.assertIn(blue,head)
        self.loc('[data-studio-marker="gold"]').click()
        self.map.focus();self.page.keyboard.press("4")
        self.drag((.38,.47),(.62,.68))
        edge,center=self.pixels([[.38,.575],[.5,.575]])
        self.assertIn("234,179,8",edge);self.assertEqual(center,[])
        self.map.focus();self.page.keyboard.press("Control+z")
        edge,shaft=self.pixels([[.38,.575],[.5,.28]])
        self.assertEqual(edge,[]);self.assertIn(blue,shaft)
        self.drag((.38,.47),(.62,.68))
        self.loc("#studio-window").fill("2")
        self.map.focus();self.page.keyboard.press("Control+Enter")
        self.expect(self.loc("#studio-status")).to_have_text("Annotation saved.")
        row,=self.b.rows
        self.assertEqual(row["tick"],self.b.t)
        arrow,circle=row["strokes"]
        for actual,key,color,ends in [(arrow,"arrow","blue",[(.32,.28),(.67,.28)]),
                                      (circle,"circle","gold",[(.38,.47),(.62,.68)])]:
            self.assertEqual((actual["tool"],actual["color"],len(actual["points"])),(key,color,2))
            for p,(x,y) in zip(actual["points"],ends):
                self.assertAlmostEqual(p["x"],x,delta=.013);self.assertAlmostEqual(p["y"],y,delta=.013)
        self.loc("#studio-viewer [data-bobby-zoom-reset]").click()
        edge,shaft=self.pixels([[.38,.575],[.5,.28]])
        self.assertIn("234,179,8",edge);self.assertIn(blue,shaft)
        self.b.seek(2,self.b.t+384)
        self.assertFalse(self.b.alpha())
        self.loc("#studio-timeline").get_by_role("button",name="Edit").click()
        self.loc("#studio-clear").click()
        self.assertFalse(self.b.alpha())
        self.assertEqual(self.b.base.errors,[])

    def test_saved_legacy_freehand_without_tool_still_renders(self):
        self.b.rows=[{"demo_hash":self.b.demo_hash,"round_number":1,"tick":self.b.t,"id":42,"round_time_sec":5,
                     "side":"T","labels":["lurk"],"note":"reread","strokes":[{"color":"gold","points":[
                        {"x":.3,"y":.32},{"x":.5,"y":.32},{"x":.5,"y":.52}]}],"visibility_radius_sec":5}]
        self.b.enter()
        self.expect(self.loc("#studio-timeline [data-studio-annotation='42']")).to_be_visible()
        horizontal,vertical,blank=self.pixels([[.4,.32],[.5,.43],[.4,.42]])
        self.assertIn("234,179,8",horizontal);self.assertIn("234,179,8",vertical)
        self.assertEqual(blank,[])
        self.assertEqual(self.b.base.errors,[])
