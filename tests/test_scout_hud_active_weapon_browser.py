"""Four-column Player Status shows exact equipment without placeholders or guesses."""
import os
import unittest

import test_scout_studio_browser as support


@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"), "set BOBBY_TEST_CHROMIUM")
class ScoutActiveWeaponBrowserTests(unittest.TestCase):
    def setUp(self):
        self.base=support.TacticalStudioBrowserTests()
        self.addCleanup(self.base.doCleanups)
        self.base.setUp()
        self.expect=self.base.expect
        self.round=self.base.payload["rounds"][0]
        self.stage=self.base.loc("#studio-viewer")

    def row(self,pid):
        return self.stage.locator(f'[data-bobby-hud-player="{pid}"]')

    @staticmethod
    def state(**values):
        return {"is_alive":True,"health":100,"primary":None,"secondary":None,
                "utility":None,"has_c4":None,**values}

    def test_exact_item_switch_moves_icon_between_holstered_and_held(self):
        actor=self.base.player
        phase=self.round["moments"]
        last=phase[-1]["tick"]+64
        phase.append({**phase[-1],"tick":last,"id":f"tick-{last}"})
        self.round["player_states"]={"samples":{
            str(phase[0]["tick"]):{actor:self.state(active_weapon_name="USP-S",secondary="usp_silencer",utility={"flashbang":2})},
            str(phase[1]["tick"]):{actor:self.state(active_weapon_name="Flashbang Grenade",secondary="usp_silencer",utility={"flashbang":2,"smokegrenade":True})},
            str(phase[2]["tick"]):{actor:self.state(active_weapon_name="Bayonet",secondary="usp_silencer",utility={"flashbang":2})},
        }}
        self.base.enter()
        row=self.row(actor)
        held=row.locator("[data-bobby-hud-held]")
        holstered=row.locator("[data-bobby-hud-holstered]")
        firearm=held.locator('[data-bobby-hud-icon="usp"][data-bobby-hud-active="true"]')
        self.expect(held.locator(":scope > *")).to_have_count(1)
        self.expect(firearm).to_have_attribute("title","USP-S")
        self.expect(firearm.locator("svg use")).to_have_count(1)
        self.expect(firearm).to_have_css("color","rgb(255, 255, 255)")
        self.expect(firearm).to_have_css("outline-style","none")
        self.expect(holstered.locator('[data-bobby-hud-icon=usp]')).to_have_count(0)
        self.expect(holstered.locator('[data-bobby-hud-icon=flashbang]')).to_have_count(2)
        self.expect(row).not_to_contain_text("Active")

        self.base.seek(1,phase[1]["tick"])
        self.expect(held.locator('[data-bobby-hud-icon=flashbang][data-bobby-hud-active=true] svg use')).to_have_count(1)
        self.expect(held.locator(":scope > *")).to_have_count(1)
        self.expect(holstered.locator('[data-bobby-hud-icon=flashbang]')).to_have_count(0)
        self.expect(holstered.locator('[data-bobby-hud-icon=usp]')).to_have_count(1)
        self.expect(holstered.locator('[data-bobby-hud-icon=smoke]')).to_have_count(1)
        self.expect(holstered.locator('[data-bobby-hud-icon=usp]')).to_have_css("color","rgb(129, 137, 154)")

        self.base.seek(2,phase[2]["tick"])
        self.expect(held.locator('[data-bobby-hud-icon=knife][data-bobby-hud-active=true] svg use')).to_have_count(1)
        self.expect(holstered.locator('[data-bobby-hud-icon=flashbang]')).to_have_count(2)

        self.base.seek(3,last)
        self.expect(held).to_be_empty()
        self.expect(holstered).to_be_empty()
        self.expect(row.locator("[data-bobby-hud-hp]")).to_have_text("—")
        self.expect(row.locator("[data-bobby-hud-icon=skull]")).to_have_count(0)
        self.expect(self.stage.locator("[data-bobby-hud-legacy]")).to_have_text("No player state recorded at this tick.")
        self.assertFalse(self.base.base.errors)

    def test_held_fallback_and_death_do_not_guess_a_loadout(self):
        ct=[p["id"] for p in self.round["roster"] if p["side"]=="CT"]
        t=[p["id"] for p in self.round["roster"] if p["side"]=="T"]
        here=self.round["moments"][0]; here["players"]=[p for p in here["players"] if p["id"]!=t[2]]
        self.round["player_states"]={"samples":{str(self.base.t):{
            ct[0]:self.state(active_weapon_name="USP-S",secondary="usp_silencer"),
            ct[1]:self.state(active_weapon_name="USP-S",primary="awp"),
            ct[2]:self.state(active_weapon_name="USP-S",is_alive=True,health=0,armor_value=70,balance=200,
                             has_helmet=True,has_defuser=True,utility={"flashbang":1},is_defusing=True,has_c4=True),
            ct[3]:self.state(active_weapon_name=None,primary="ak47"),
            ct[4]:self.state(active_weapon_name="Classic Knife"),
            t[0]:self.state(active_weapon_name="c4",has_c4=True,health=72,armor_value=65,has_helmet=True),
            t[1]:self.state(active_weapon_name="unsupported fake carbine"),
            t[2]:self.state(active_weapon_name="AK-47",is_alive=None),
            t[3]:self.state(active_weapon_name="weapon_negev"),
            t[4]:self.state(active_weapon_name="weapon_ak47",primary="ak47",secondary="glock"),
        }}}
        self.base.enter()
        self.expect(self.row(ct[0]).locator('[data-bobby-hud-icon=usp]')).to_have_count(1)
        partial=self.row(ct[1])
        self.expect(partial.locator('[data-bobby-hud-held] [data-bobby-hud-icon=usp]')).to_have_count(1)
        self.expect(partial.locator('[data-bobby-hud-holstered] [data-bobby-hud-icon=awp]')).to_have_count(1)
        self.expect(partial.locator('[data-bobby-hud-holstered]')).not_to_contain_text("—")
        death=self.row(ct[2])
        self.expect(death).to_have_attribute("data-bobby-hud-alive","false")
        self.expect(death.locator('[data-bobby-hud-icon=skull] use')).to_have_attribute("href","#bobby-icon-skull")
        self.expect(death.locator('[data-bobby-hud-ring-badge],[data-bobby-hud-status]')).to_have_count(0)
        self.expect(death.locator('[data-bobby-hud-held]')).to_be_empty()
        self.expect(death.locator('[data-bobby-hud-holstered]')).to_be_empty()
        self.expect(death.locator('.bobby-hud__cash')).to_have_css("opacity","0.4")
        self.expect(self.row(ct[3]).locator('[data-bobby-hud-held]')).to_be_empty()
        self.expect(self.row(ct[4]).locator('[data-bobby-hud-held] [data-bobby-hud-icon=knife]')).to_have_count(1)
        bomb=self.row(t[0])
        self.expect(bomb.locator('[data-bobby-hud-held],[data-bobby-hud-holstered]').first).to_be_empty()
        self.expect(bomb.locator('[data-bobby-hud-ring-badge=c4]')).to_have_css("color","rgb(242, 85, 99)")
        self.expect(bomb.locator('[data-bobby-hud-ring-badge=armor]')).to_have_attribute('title','65 armor and helmet')
        self.expect(bomb.locator('[data-bobby-hud-arc=hp]')).to_have_attribute("stroke-dasharray","72 28")
        self.expect(bomb.locator('[data-bobby-hud-arc=hp]')).to_have_css("stroke","rgb(234, 179, 8)")
        self.expect(bomb.locator('[data-bobby-hud-arc=armor]')).to_have_attribute("stroke-dasharray","65 35")
        self.expect(bomb.locator('[data-bobby-hud-arc=armor]')).to_have_css("stroke","rgb(255, 255, 255)")
        self.expect(self.row(t[1]).locator('[data-bobby-hud-held]')).to_be_empty()
        self.expect(self.row(t[2]).locator('[data-bobby-hud-held]')).to_be_empty()
        textual=self.row(t[3]).locator('[data-bobby-hud-held]')
        self.expect(textual.locator('[data-bobby-hud-icon=negev] .equipment-icon-fallback')).to_have_text("NGV")
        self.expect(self.row(t[4]).locator('[data-bobby-hud-holstered] [data-bobby-hud-icon=glock]')).to_have_count(1)
        self.expect(self.row(t[4]).locator('[data-bobby-hud-holstered] [data-bobby-hud-icon=ak47]')).to_have_count(0)
        self.assertFalse(self.base.base.errors)
