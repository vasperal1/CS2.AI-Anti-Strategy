"""Focused replay HUD/layer behavior from the actual Studio user entry."""
import os
import re
import unittest

import test_scout_studio_browser as support


@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"), "set BOBBY_TEST_CHROMIUM")
class ScoutPlayerHudBrowserTests(unittest.TestCase):
    def setUp(self):
        self.base=support.TacticalStudioBrowserTests()
        self.addCleanup(self.base.doCleanups)
        self.base.setUp()
        self.page,self.expect=self.base.page,self.base.expect
        self.round=self.base.payload["rounds"][0]
        self.ct,self.t=self.base.player,self.base.actor
        self.loc=self.base.loc
        self.hud=self.loc("#studio-viewer [data-bobby-hud]")

    def test_old_cache_has_historical_roster_no_health_guesses_and_hud_toggle(self):
        # Omission in a later live-only snapshot does not prove a death.
        later=self.round["moments"][1]
        later["players"]=[p for p in later["players"] if p["id"]!=self.ct]
        self.base.enter()
        self.expect(self.hud.locator("[data-bobby-hud-player]")).to_have_count(10)
        self.expect(self.hud.locator("[data-bobby-hud-team=CT] [data-bobby-hud-player]")).to_have_count(5)
        self.expect(self.hud.locator("[data-bobby-hud-team=T] [data-bobby-hud-player]")).to_have_count(5)
        self.expect(self.hud.locator("[data-bobby-hud-legacy]")).to_have_text("Re-scout for HP/loadout")
        ct=self.hud.locator(f'[data-bobby-hud-player="{self.ct}"]')
        self.expect(ct.locator("[data-bobby-hud-hp]")).to_have_text("—")
        self.expect(ct).to_have_attribute("data-bobby-hud-alive","true")
        self.base.seek(1,later["tick"])
        self.expect(ct).to_have_attribute("data-bobby-hud-alive","unknown")
        self.expect(ct.locator("[data-bobby-hud-hp]")).to_have_text("—")
        self.expect(self.loc('[data-bobby-layer="vision"]')).to_have_count(0)
        toggle=self.loc("#studio-viewer [data-bobby-hud-toggle]")
        toggle.click();self.expect(self.hud).to_be_hidden()
        toggle.click();self.expect(self.hud).to_be_visible()
        self.assertFalse(any(name in ("scout","start") for name,_ in self.base.base.calls))
        self.assertEqual(self.base.base.errors,[])

    def test_exact_state_layers_deduplicated_flash_and_hud_pins(self):
        tick=self.base.t
        self.round["player_states"]={
            "samples":{str(tick):{
                self.ct:{"health":73,"balance":3625,"armor_value":87,"has_helmet":True,"has_defuser":True,
                         "active_weapon_name":"weapon_ak47","primary":"ak47","secondary":"usp_silencer",
                         "utility":{"flashbang":2,"smoke":1},"is_alive":True,"last_place_name":"LongA",
                         "yaw":90,"is_scoped":True,"is_walking":True,"is_ducking":True,"is_defusing":True,
                         "flash_duration":4.5,"flash_remaining_seconds":3.6,"spotted":True},
                self.t:{"health":100,"balance":100,"has_c4":True,"flash_duration":1.1,"is_alive":True},
            }},
            "team_economy":{"CT":{"team_equip_value":24150,"buy_type":"full"},"T":{"team_equip_value":6100,"buy_type":"force"}}
        }
        moment=self.round["moments"][0]
        moment["replayOverlay"]={"ruleset":"bobby-replay-overlay-v1","tick":tick,"roundNumber":1,
            "demoSha256":self.base.demo_hash,"effects":[],"flashes":[{"playerId":self.ct,"source":"player_blind",
              "sourceOrdinal":2,"startTick":tick-64,"durationSeconds":3.1,"remainingSeconds":2.1,
              "effectId":"flashbang_detonate:8"}]}
        self.base.enter()
        get=lambda kind: self.loc(f'#studio-viewer [data-bobby-layer="{kind}"][data-bobby-actor="{self.ct}"]')
        ct=self.hud.locator(f'[data-bobby-hud-player="{self.ct}"]')
        ts=self.hud.locator(f'[data-bobby-hud-player="{self.t}"]')
        self.expect(ct.locator("[data-bobby-hud-hp]")).to_have_text("73")
        self.expect(ct).to_contain_text("$3,625")
        self.expect(ct.locator(".bobby-hud__name")).to_have_attribute("title",re.compile(r" · LongA$"))
        self.expect(ct.locator("[data-bobby-hud-active=true]")).to_have_attribute("data-bobby-hud-icon","ak47")
        self.expect(ct.locator("[data-bobby-hud-status=DEFUSE]")).to_have_count(1)
        self.expect(ts.locator("[data-bobby-hud-ring-badge=c4]")).to_have_count(1)
        self.expect(ts.locator("[data-bobby-hud-status=BLIND]")).to_have_count(1)
        self.expect(self.hud.locator("[data-bobby-hud-economy=CT]")).to_have_text("$24,150 · Full")
        self.expect(get("vision")).to_have_count(1)
        self.expect(get("scope")).to_have_count(1)
        self.assertAlmostEqual(float(get("scope").get_attribute("x2")),float(get("scope").get_attribute("x1")),7)
        self.assertLess(float(get("scope").get_attribute("y2")),float(get("scope").get_attribute("y1")))
        self.expect(get("walk")).to_have_count(0)
        self.expect(get("crouch")).to_have_count(0)
        self.expect(get("spotted")).to_have_count(0)
        self.expect(get("defuse")).to_have_count(1)
        self.expect(get("defuse-badge")).to_have_count(1)
        self.expect(get("flash")).to_have_count(1)
        timer=self.loc("#studio-viewer [data-bobby-flash-timer]")
        self.expect(timer).to_have_count(1)
        self.expect(timer).to_have_attribute("data-bobby-flash-timer",self.ct)
        self.expect(timer).to_contain_text("2.1s") # The verified event wins over a second timer field.
        self.loc("#studio-viewer [data-bobby-layers] summary").click()
        def layer(name):return self.loc(f'#studio-viewer [data-bobby-layer-toggle="{name}"]')
        layer("movement").check();layer("spotted").check();layer("flash").uncheck()
        self.expect(get("walk")).to_have_count(1)
        self.expect(get("crouch")).to_have_count(1)
        self.expect(get("spotted")).to_have_count(1)
        self.expect(timer).to_have_count(0)
        self.expect(get("flash")).to_have_count(0)
        layer("vision").uncheck();layer("scope").uncheck()
        self.expect(get("vision")).to_have_count(0)
        self.expect(get("scope")).to_have_count(0)
        # The HUD, existing chips, and illustrated dots share one selection.
        self.loc("#studio-viewer [data-bobby-layers] summary").click()
        self.loc("#studio-side").select_option("BOTH")
        ct.click();ts.click()
        self.expect(ct).to_have_attribute("aria-pressed","true")
        self.expect(ts).to_have_attribute("aria-pressed","true")
        self.expect(self.loc(f'[data-studio-player="{self.ct}"]')).to_have_attribute("aria-pressed","true")
        self.expect(self.loc("#studio-viewer [data-studio-selected=true]")).to_have_count(2)
        ct.click()
        self.expect(ct).to_have_attribute("aria-pressed","false")
        self.expect(self.loc("#studio-player-count")).to_have_text("1 selected")
        self.expect(self.loc("#studio-save")).to_be_disabled() # Pins alone don't submit or save.
        self.base.seek(1,self.round["moments"][1]["tick"])
        self.expect(ct.locator("[data-bobby-hud-hp]")).to_have_text("—")
        self.expect(ct).not_to_contain_text("3,625")
        self.expect(get("defuse")).to_have_count(0)
        self.assertEqual(self.base.base.errors,[])

    def test_inline_icon_counts_normalization_and_known_knife_fallback(self):
        known={"smoke":0,"flashbang":0,"hegrenade":0,"molotov":0,"incendiary":0,"decoy":0}
        self.round["player_states"]={"samples":{str(self.base.t):{
            self.ct:{"health":86,"armor_value":75,"has_helmet":True,"has_defuser":True,"has_c4":True,
                     "primary":"weapon_m4a1_silencer","secondary":"Desert Eagle",
                     "active_weapon_name":"weapon_flashbang","utility":{**known,"flashbang":2}},
            self.t:{"health":100,"armor_value":0,"has_helmet":False,"has_defuser":True,"has_c4":False,
                    "primary":None,"secondary":None,"active_weapon_name":"Bayonet","utility":known},
        }}}
        self.base.enter()
        ct=self.hud.locator(f'[data-bobby-hud-player="{self.ct}"]')
        ts=self.hud.locator(f'[data-bobby-hud-player="{self.t}"]')
        self.expect(ct.locator('[data-bobby-hud-icon="armor-helmet"] svg')).to_have_count(1)
        self.expect(ct.locator('[data-bobby-hud-icon="armor"]')).to_have_count(0)
        self.expect(ct.locator('[data-bobby-hud-icon=c4]')).to_have_count(0)
        self.expect(ct.locator('[data-bobby-hud-icon="defuse-kit"] svg use')).to_have_count(1)
        self.expect(ts.locator('[data-bobby-hud-icon="defuse-kit"]')).to_have_count(0)
        self.expect(ct.locator('[data-bobby-hud-held] [data-bobby-hud-icon=flashbang][data-bobby-hud-active=true] svg use')).to_have_count(1)
        self.expect(ct.locator('[data-bobby-hud-holstered] [data-bobby-hud-icon=flashbang]')).to_have_count(0)
        rifle=ct.locator('[data-bobby-hud-icon=m4a1s] svg')
        self.expect(rifle).to_have_attribute("viewBox","0 0 36 16")
        self.expect(ct.locator('[data-bobby-hud-icon=deagle] svg use')).to_have_count(1)
        self.expect(ts.locator('[data-bobby-hud-icon=knife][data-bobby-hud-active=true] svg use')).to_have_count(1)
        self.expect(self.hud.locator("img")).to_have_count(0)
        self.expect(self.locator_for_controls("hud")).to_have_count(1)
        self.expect(self.locator_for_controls("layers")).to_have_count(1)
        self.base.seek(1,self.round["moments"][1]["tick"])
        self.expect(ts.locator('[data-bobby-hud-icon=knife]')).to_have_count(0)

    def locator_for_controls(self, control):
        return self.loc("#studio-viewer "+("[data-bobby-hud-toggle] svg use" if control=="hud"
                                          else "[data-bobby-layers] summary svg use"))

    def test_roomier_hud_keeps_square_centered_and_full_loadout_visible(self):
        self.page.set_viewport_size({"width":1920,"height":1032})
        self.round["player_states"]={"samples":{str(self.base.t):{
            p["id"]:{"health":93,"balance":3200,"armor_value":100,"has_helmet":True,
                     "has_defuser":p["side"]=="CT","has_c4":p["side"]=="T","primary":"ak47",
                     "secondary":"deagle","is_alive":True,"is_scoped":True,
                     "is_defusing":p["id"]==self.ct,"flash_duration":1.2 if p["id"]==self.ct else 0,
                     "utility":{"smoke":1,"flashbang":2,"hegrenade":1,"molotov":1,"decoy":1}}
            for p in self.round["roster"]}}}
        self.base.enter()
        metrics=lambda: self.hud.evaluate("""el=>{
          const box=node=>node.getBoundingClientRect(), stage=el.parentElement;
          const map=stage.querySelector('.bobby-viewer__map'), radar=map.querySelector('[data-bobby-local-radar]');
          const row=el.querySelector('[data-bobby-hud-status=DEFUSE]').closest('[data-bobby-hud-player]');
          const loadout=row.querySelector('[data-bobby-hud-holstered]');
          const gear=row.querySelector('[data-bobby-hud-icon=armor-helmet] svg');
          const gun=row.querySelector('[data-bobby-hud-weapon] svg');
          const boxes=[...el.querySelectorAll('[data-bobby-hud-holstered] .bobby-hud__icon,[data-bobby-hud-held] .bobby-hud__icon')];
          const rows=[...el.querySelectorAll('[data-bobby-hud-player]')];
          return {hud:box(el).toJSON(),stage:box(stage).toJSON(),map:box(map).toJSON(),radar:box(radar).toJSON(),
                  gear:box(gear).toJSON(),gun:box(gun).toJSON(),margin:parseFloat(getComputedStyle(stage).columnGap),
                  gap:parseFloat(getComputedStyle(loadout).columnGap),rowHeight:box(row).height,
                  labels:el.querySelectorAll('.bobby-hud__header').length,rows:rows.length,
                  grid:rows.every(r=>r.children.length===4&&getComputedStyle(r).gridTemplateColumns.split(' ').length===4),
                  fits:el.scrollHeight<=el.clientHeight+1 && getComputedStyle(el).overflowY==='visible',
                  pageWidth:document.documentElement.scrollWidth,
                  outside:boxes.filter(b=>box(b).height<=0 || box(b).left<box(b.closest('[data-bobby-hud-player]')).left-1
                    || box(b).right>box(b.closest('[data-bobby-hud-player]')).right+1
                    || box(b).top<box(b.closest('[data-bobby-hud-player]')).top-1
                    || box(b).bottom>box(b.closest('[data-bobby-hud-player]')).bottom+1).map(b=>{
                      const item=box(b),row=box(b.closest('[data-bobby-hud-player]'));
                      return [b.dataset.bobbyHudIcon,item.y-row.y,item.height,item.right-row.right,row.height];
                    })};
        }""")
        wide=metrics()
        self.assertEqual((wide["hud"]["width"],wide["gear"]["height"],wide["gap"]),(296,11,3),wide)
        self.assertEqual((wide["rows"],wide["labels"]),(10,2))
        self.assertTrue(44<=wide["rowHeight"]<=48,wide)
        self.assertAlmostEqual(wide["gun"]["width"]/wide["gun"]["height"],36/16,delta=.01)
        self.assertTrue(wide["fits"] and not wide["outside"] and wide["grid"],wide)
        self.assertLessEqual(wide["hud"]["bottom"],wide["map"]["bottom"],wide)
        stage,radar=wide["stage"],wide["radar"]
        old_left=stage["x"]+208+wide["margin"]
        self.assertAlmostEqual(radar["x"]+radar["width"]/2,(old_left+stage["right"])/2,delta=.5)
        self.assertAlmostEqual(radar["width"],radar["height"],delta=.5)
        self.assertAlmostEqual(radar["height"],wide["map"]["height"]*596/640,delta=.5)
        for width,height in ((1280,720),(795,720),(320,720)):
            self.page.set_viewport_size({"width":width,"height":height})
            m=metrics()
            self.assertAlmostEqual(m["gun"]["width"]/m["gun"]["height"],36/16,delta=.01)
            self.assertTrue(m["fits"] and not m["outside"] and m["grid"],m)
            self.assertLessEqual(m["pageWidth"],width,m)
            if width==1280:
                self.assertEqual((m["hud"]["width"],m["gap"]),(232,2),m)
                self.assertAlmostEqual(m["radar"]["height"],540*596/640,delta=.5)
        self.assertEqual(self.base.base.errors,[])

    def test_hud_uses_letterbox_without_moving_or_resizing_map(self):
        self.page.set_viewport_size({"width":1920,"height":1032})
        self.base.enter()
        scope=self.loc("#studio-viewer")
        self.expect(scope.locator("[data-bobby-local-radar]")).to_have_count(1)
        self.expect(self.hud).to_have_attribute("data-bobby-hud-borrowed","56")
        sizes=self.hud.evaluate("""hud=>{
          const root=hud.parentElement, map=root.querySelector(".bobby-viewer__map");
          const svg=map.querySelector(".bobby-viewer__schematic");
          const radar=svg.querySelector("[data-bobby-local-radar]");
          const marker=svg.querySelector("[data-bobby-player-id]");
          const box=node=>node?Array.from(["x","y","width","height"],key=>node.getBoundingClientRect()[key]):null;
          const read=()=>({hud:box(hud), map:box(map), radar:box(radar), dot:box(marker),
            matrix:Array.from(["a","b","c","d","e","f"],key=>svg.getScreenCTM()[key])});
          const expanded=read(), width=hud.style.getPropertyValue("--bobby-hud-borrowed");
          hud.style.setProperty("--bobby-hud-borrowed","0px");
          const original=read();
          hud.style.setProperty("--bobby-hud-borrowed",width);
          return {expanded,original};
        }""")
        self.assertEqual(sizes["expanded"]["hud"][2]-sizes["original"]["hud"][2],56)
        for part in ("map","radar","dot","matrix"):
            self.assertIsNotNone(sizes["original"][part],part)
            self.assertEqual(sizes["expanded"][part],sizes["original"][part],(part,sizes))
        self.assertLess(sizes["expanded"]["hud"][0]+sizes["expanded"]["hud"][2],sizes["expanded"]["radar"][0])
        scope.locator("[data-bobby-zoom-in]").click()
        self.expect(self.hud).not_to_have_attribute("data-bobby-hud-borrowed","56")
        first=self.hud.bounding_box()
        self.assertEqual(first["width"],240)
        scope.locator("[data-bobby-zoom-in]").click()
        self.assertEqual(self.hud.bounding_box()["width"],first["width"])
        scope.locator("[data-bobby-zoom-reset]").click()
        self.expect(self.hud).to_have_attribute("data-bobby-hud-borrowed","56")
        for width,height in ((1280,720),(795,720),(320,720)):
            self.page.set_viewport_size({"width":width,"height":height})
            self.expect(self.hud).not_to_have_attribute("data-bobby-hud-borrowed","56")
            self.assertIsNone(self.hud.get_attribute("data-bobby-hud-borrowed"))
            self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"),width)
        self.assertEqual(self.base.base.errors,[])

    def test_compact_toolbar_hud_and_keyboard_replay_info(self):
        # Load a busy recorded-state fixture; all ten roster rows, weapons,
        # grenade icons, status pills and both headers still fit on desktop.
        self.page.set_viewport_size({"width":1280,"height":720})
        self.round["player_states"]={"samples":{str(self.base.t):{
            person["id"]:{"health":100,"balance":16000,"armor_value":100,"has_helmet":True,
                          "has_defuser":person["side"]=="CT","has_c4":person["side"]=="T",
                          "primary":"ak47","secondary":"usp","is_alive":True,"is_scoped":True,
                          "last_place_name":"TerroristSpawn","utility":{"smoke":1,"flashbang":2,
                             "hegrenade":1,"molotov":1,"incendiary":0,"decoy":1}}
            for person in self.round["roster"]}},
            "team_economy":{"CT":{"team_equip_value":25600,"buy_type":"full"},"T":{"team_equip_value":25100,"buy_type":"full"}}}
        self.base.enter()
        top=self.loc("#tactical-studio .studio-toolbar")
        demo=self.loc("#studio-demo").bounding_box()
        picked=self.loc("#studio-round").bounding_box()
        self.assertAlmostEqual(demo["y"],picked["y"],delta=1)
        self.assertLessEqual(top.bounding_box()["height"],46)
        header=self.loc("#studio-viewer [data-bobby-header]")
        self.expect(header).to_have_text(f"Round 1 · +5 s · Tick {self.base.t}")
        self.expect(self.hud.locator("[data-bobby-hud-player]")).to_have_count(10)
        hud=self.hud.evaluate("""el=>({overflow:getComputedStyle(el).overflowY,
             height:el.clientHeight,scroll:el.scrollHeight,bottom:el.getBoundingClientRect().bottom,
             headers:[...el.querySelectorAll('.bobby-hud__header')].every(p=>p.offsetHeight>0)})""")
        self.assertEqual(hud["overflow"],"visible")
        self.assertLessEqual(hud["scroll"],hud["height"]+1)
        self.assertTrue(hud["headers"])
        self.assertLessEqual(hud["bottom"],720,hud)
        disclosure=self.loc("#studio-viewer [data-bobby-replay-info]")
        details=disclosure.locator("[data-bobby-replay-diagnostic]")
        self.expect(details).to_be_hidden()
        summary=disclosure.locator("summary")
        summary.focus()
        self.page.keyboard.press("Enter")
        self.expect(details).to_be_visible()
        self.expect(details).to_contain_text("Recording build 14199")
        self.page.keyboard.press("Escape")
        self.expect(details).to_be_hidden()
        self.expect(summary).to_be_focused()
        self.base.seek(1,self.base.t+128)
        self.expect(header).to_have_text(f"Round 1 · +7 s · Tick {self.base.t+128}")
