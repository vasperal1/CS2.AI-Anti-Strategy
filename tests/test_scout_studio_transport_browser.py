"""Exact Studio playback controls through the real Tools entry point."""
import os
import unittest

import test_scout_studio_browser as support


@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"), "set BOBBY_TEST_CHROMIUM")
class StudioTransportBrowserTests(unittest.TestCase):
    def setUp(self):
        self.b=support.TacticalStudioBrowserTests()
        self.addCleanup(self.b.doCleanups)
        self.b.setUp()
        self.page,self.expect=self.b.page,self.b.expect
        self.round=self.b.payload["rounds"][0]
        self.tick=self.b.t
        self.viewer=self.b.loc("#studio-viewer")
        self.status=self.viewer.locator("[data-bobby-tick]")

    def fixture_events(self, keep_plant):
        t=self.tick
        def report(kind, tick, ordinal):
            source="player_hurt" if kind=="damage" else "player_death"
            return {"tick":tick,"moment":f"tick-{tick}","kind":kind,"source":source,
                    "tickClock":"demo","sourceOrdinal":ordinal,"id":f"{source}:{ordinal}",
                    "attackerId":self.b.actor,"attackerSide":"T","victimId":self.b.player,"victimSide":"CT"}
        self.round["contacts"]={"coverage":{"damage":"observed","kill":"observed"},
            "firstDamage":[report("damage",t+128,1)],"firstKill":[report("kill",t+384,2)]}
        pt=t if keep_plant else t+28
        self.round["plant"]={"tick":pt,"moment":f"tick-{pt}","site":"B",
                            "evidence":{"source":"bomb_planted","anchorCoverage":"exact_tick_retained"}}
        self.round["plantEvidenceCoverage"]={"source":"bomb_planted","status":"observed"}
        self.b.rows=[{"id":i,"demo_hash":self.b.demo_hash,"round_number":1,"tick":tick,"side":"T",
                     "labels":["b_rush"],"strokes":[],"visibility_radius_sec":5,"players":[]}
                    for i,tick in enumerate([t,t,t+127],1)]

    def test_exact_scrubber_pips_group_known_annotations_and_seek(self):
        self.fixture_events(keep_plant=True)
        self.b.enter()
        pips=self.viewer.locator("[data-bobby-pip]")
        self.expect(pips).to_have_count(4)
        annot=pips.and_(self.viewer.locator("[data-bobby-pip=annotation]"))
        self.expect(annot).to_have_attribute("title","Saved annotation · +5 s (2 saved)")
        for kind,tick,color in [
            ("kill",self.tick+384,"rgb(248, 113, 113)"),("damage",self.tick+128,"rgb(251, 146, 60)"),
            ("plant",self.tick,"rgb(250, 204, 21)"),("annotation",self.tick,"rgb(74, 222, 128)")
        ]:
            pip=self.viewer.locator(f"[data-bobby-pip={kind}]")
            self.expect(pip).to_have_attribute("data-bobby-pip-tick",str(tick))
            self.assertEqual(pip.evaluate("p=>getComputedStyle(p,'::before').backgroundColor"),color)
            pip.click()
            self.expect(self.status).to_have_text(f"Tick {tick}")
        self.assertEqual(self.b.base.errors,[])

    def test_missing_and_unproven_pips_never_pick_a_nearby_sample(self):
        self.fixture_events(keep_plant=False)
        self.round["contacts"]["firstKill"][0]["moment"]=f"tick-{self.tick+128}"
        self.b.enter()
        self.expect(self.viewer.locator("[data-bobby-pip]")).to_have_count(2)
        self.expect(self.viewer.locator("[data-bobby-pip=kill],[data-bobby-pip=plant]")).to_have_count(0)

    def test_transport_uses_demo_clock_and_pauses_on_steps_or_seek(self):
        self.b.enter()
        play=self.viewer.locator("[data-bobby-play]")
        replay=self.viewer.locator(".bobby-viewer")
        self.expect(self.viewer.locator('[data-bobby-speed="1"]')).to_have_attribute("aria-pressed","true")
        self.expect(self.viewer.locator('[data-bobby-step="-1"]')).to_be_disabled()
        self.page.clock.install()
        # Pause time around browser actions; the replay still runs its real RAF callback.
        start=self.page.evaluate("Date.now()")
        from datetime import datetime, timezone
        self.page.clock.pause_at(datetime.fromtimestamp((start+200)/1000,tz=timezone.utc))
        click=lambda s:self.viewer.locator(s).evaluate("b=>b.click()")
        click('[data-bobby-speed="0.5"]');click('[data-bobby-play]')
        self.page.clock.run_for(2200)
        self.assertEqual(self.status.text_content(),f"Tick {self.tick}")
        self.page.clock.run_for(1900)
        self.assertEqual(self.status.text_content(),f"Tick {self.tick+128}")
        click('[data-bobby-speed="2"]')
        self.page.clock.run_for(1000)
        self.assertEqual(self.status.text_content(),f"Tick {self.tick+128}")
        self.page.clock.run_for(1100)
        self.assertEqual(self.status.text_content(),f"Tick {self.tick+384}")
        self.assertEqual(play.text_content(),"Play")
        click('[data-bobby-play]') # restart from exact first sample
        self.assertEqual(self.status.text_content(),f"Tick {self.tick}")
        click('[data-bobby-step="1"]')
        self.assertEqual(replay.get_attribute("data-bobby-playing"),"false")
        self.assertEqual(self.status.text_content(),f"Tick {self.tick+128}")
        click('[data-bobby-play]')
        self.b.seek(0,self.tick)
        self.page.clock.run_for(5000)
        self.assertEqual(self.status.text_content(),f"Tick {self.tick}")

    def test_space_tap_and_pan_are_separate_and_inputs_keep_keys(self):
        self.b.enter()
        map_view=self.viewer.locator(".bobby-viewer__map")
        map_view.focus()
        self.page.keyboard.press("ArrowRight")
        self.expect(self.status).to_have_text(f"Tick {self.tick+128}")
        self.page.keyboard.press("ArrowLeft")
        self.expect(self.status).to_have_text(f"Tick {self.tick}")
        self.page.keyboard.press("Space")
        self.expect(self.viewer.locator("[data-bobby-play]")).to_have_text("Pause")
        self.page.keyboard.press("Space")
        self.expect(self.viewer.locator("[data-bobby-play]")).to_have_text("Play")
        self.b.loc("#studio-note").focus()
        self.page.keyboard.type("first contact")
        self.page.keyboard.press("ArrowLeft")
        self.expect(self.b.loc("#studio-note")).to_have_value("first contact")
        self.expect(self.status).to_have_text(f"Tick {self.tick}")
        self.viewer.locator("[data-bobby-zoom-in]").click()
        map_view.focus()
        box=map_view.bounding_box()
        x,y=box["x"]+box["width"]/2,box["y"]+box["height"]/2
        pan_before=map_view.get_attribute("data-bobby-pan-x")
        self.page.mouse.move(x,y)
        self.page.keyboard.down("Space")
        self.page.mouse.down();self.page.mouse.move(x+27,y+13,steps=4);self.page.mouse.up()
        self.page.keyboard.up("Space")
        self.assertNotEqual(map_view.get_attribute("data-bobby-pan-x"),pan_before)
        self.expect(self.viewer.locator("[data-bobby-play]")).to_have_text("Play")
        self.expect(self.status).to_have_text(f"Tick {self.tick}")
        self.assertEqual(self.b.base.errors,[])
