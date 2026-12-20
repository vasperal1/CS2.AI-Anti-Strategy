"""Verify shared per-round number badges on both user-accessible replay surfaces."""
import copy
import json
import os
import unittest

import test_scout_opening_coverage_browser as flow
import test_scout_studio_browser as studio
from test_scout_candidate_maps_browser import candidate_round


def recorded_numbers(row):
    # Deliberately choose reverse per-side values so a local re-numbering shortcut fails.
    per_side={side:[p["id"] for p in row["roster"] if p["side"]==side] for side in ("CT","T")}
    return {player:max_value-offset for side,max_value in (("CT",5),("T",10))
            for offset,player in enumerate(per_side[side])}


@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"),"set BOBBY_TEST_CHROMIUM")
class Scout552PlayerHudBrowserTests(unittest.TestCase):
    open_page=flow.OpeningCoverageBrowserTests.open_page
    submit=flow.OpeningCoverageBrowserTests.submit

    @staticmethod
    def read_badges(scope, selector, key):
        return scope.locator(selector).evaluate_all(
            """(rows,key)=>Object.fromEntries(rows.flatMap(row=>{
              const number=row.querySelector("[data-bobby-player-number]");
              return number?[[row.getAttribute(key),Number(number.textContent)]]:[];
            }))""",key)

    def test_normal_replay_keeps_server_numbers_and_map_coordinates(self):
        row=candidate_round(b"d","de_cache","Cache")
        # The generic synthetic map fixture uses player IDs with spaces.
        # Give the entire fixture stable IDs accepted by the live Studio API.
        encoded=json.dumps(row)
        for actor in row["roster"]:
            pid=actor["id"]
            encoded=encoded.replace(json.dumps(pid),json.dumps(pid.replace(" ","_")))
        row=json.loads(encoded)
        numbers={p["id"]:number for side,start in (("CT",1),("T",6))
                 for number,p in enumerate((p for p in row["roster"] if p["side"]==side),start)}
        row["playerNumbers"]=recorded_numbers(row)  # Fake input must not override the server's projection.
        self.assertEqual(set(numbers.values()),set(range(1,11)))
        page=self.open_page({"d":lambda mode:[row]})
        page.set_viewport_size({"width":1920,"height":1032})
        self.submit(page,"d",scope="pistols")
        viewer=page.locator("#viewer")
        badges=viewer.locator(".bobby-hud__name [data-bobby-player-number]")
        self.expect(badges).to_have_count(10)
        self.assertEqual(self.read_badges(viewer,"[data-bobby-hud-player]","data-bobby-hud-player"),numbers)
        self.expect(badges.first).to_have_attribute("title","Player-1")
        self.assertEqual(viewer.evaluate("""root=>{
          const map=root.querySelector(".bobby-viewer__map");
          const image=map.querySelector("[data-bobby-local-radar]");
          const first=map.querySelector("[data-bobby-player-id]");
          const box=e=>{const r=e.getBoundingClientRect();return [r.x,r.y,r.width,r.height];};
          return [[map,image,first].every(Boolean), Array.from(root.querySelectorAll("[data-bobby-hud-player]")).every(e=>e.children.length===4)];
        }"""), [True,True])
        geom=viewer.evaluate("""root=>{
          const map=root.querySelector(".bobby-viewer__map"),svg=map.querySelector(".bobby-viewer__schematic");
          const img=map.querySelector("[data-bobby-local-radar]"),first=map.querySelector("[data-bobby-player-id]");
          const box=e=>{const r=e.getBoundingClientRect();return [r.x,r.y,r.width,r.height];};
          const sample=()=>({map:box(map), art:box(img),dot:box(first),
            matrix:["a","b","c","d","e","f"].map(key=>svg.getScreenCTM()[key])});
          const before=sample();
          for(const badge of root.querySelectorAll("[data-bobby-player-number]"))badge.style.display="none";
          const after=sample();
          for(const badge of root.querySelectorAll("[data-bobby-player-number]"))badge.style.removeProperty("display");
          return {before,after};
        }""")
        self.assertEqual(geom["before"],geom["after"])
        page.set_viewport_size({"width":320,"height":720})
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"),320)
        self.expect(badges).to_have_count(10)
        self.assertFalse(self.errors)

    def test_studio_chips_match_hud_and_abstain_on_invalid_numbers(self):
        base=studio.TacticalStudioBrowserTests()
        self.addCleanup(base.doCleanups)
        base.setUp()
        row=base.payload["rounds"][0]
        numbers=recorded_numbers(row)
        row["playerNumbers"]=numbers
        partial=copy.deepcopy(row)
        partial["round"]=2
        partial["source"]["roundNumber"]=2
        ct=[p["id"] for p in row["roster"] if p["side"]=="CT"]
        ts=[p["id"] for p in row["roster"] if p["side"]=="T"]
        partial["playerNumbers"]={ct[0]:2,ct[1]:2,ct[2]:"3",ct[3]:9,ts[0]:6}
        base.payload["rounds"]=[row,partial]
        base.enter()
        panel=base.loc("#tactical-studio")
        hud=panel.locator(".bobby-viewer__hud")
        chips=panel.locator("#studio-players")
        read_hud=lambda: self.read_badges(hud,"[data-bobby-hud-player]","data-bobby-hud-player")
        read_chips=lambda: self.read_badges(chips,"[data-studio-player]","data-studio-player")
        base.expect(chips.locator("[data-bobby-player-number]")).to_have_count(10)
        self.assertEqual(read_hud(),numbers)
        self.assertEqual(read_chips(),numbers)
        chip=chips.locator(f'[data-studio-player="{ts[0]}"]')
        chip.click()
        base.expect(chip).to_have_attribute("aria-pressed","true")
        base.expect(hud.locator(f'[data-bobby-hud-player="{ts[0]}"]')).to_have_attribute("aria-pressed","true")
        base.loc("#studio-clear-players").click()
        base.loc("#studio-round").select_option("2")
        base.expect(chips.locator("[data-bobby-player-number]")).to_have_count(1)
        self.assertEqual(read_hud(),{ts[0]:6})
        self.assertEqual(read_chips(),{ts[0]:6})
        base.expect(chips.locator("[data-studio-player]")).to_have_count(10)
        self.assertFalse(base.base.errors)
