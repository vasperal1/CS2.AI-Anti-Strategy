"""Exact-time, fictional recorded replay packets. No real players or external resources."""
import os
from pathlib import Path
import unittest


WEB = Path(__file__).resolve().parents[1] / "web"
CHROMIUM = os.environ.get("BOBBY_TEST_CHROMIUM")
HASH = "a"*64


def pin(pid, side, x, y):
    return {"id":pid,"label":"Long overlapping player "+pid,"side":side,"x":x,"y":y,"isAlive":True}


def effect(kind, ordinal, tick, x, y, expires=None):
    native = kind + ("grenade_detonate" if kind=="smoke" else "bang_detonate")
    return {"id":f"{native}:{ordinal}","source":native,"kind":kind,"sourceOrdinal":ordinal,
            "tick":tick,"side":"T","throwerId":"9","entityId":ordinal+17,"expirySourceOrdinal":4 if expires else None,"coordinateSource":"native_effect_xyz","x":x,"y":y,
            "world":{"x":-3230+x*51.2,"y":1713-y*51.2,"z":-99},
            "expireTick":expires,"expirySource":"smokegrenade_expired" if expires else None}


def packet():
    moments=[]
    for tick in (1064,1096,1128,1192):
        players=[pin(str(i+1),"CT" if i<5 else "T",50+(i%3)*.25,50+(i%3)*.25) for i in range(10)]
        smoke=effect("smoke",1,1064,30,30,1128); flash=effect("flash",2,1064,80,80)
        other=effect("smoke",3,1064,70,70)
        secs=2-(tick-1064)/64
        flashes=[{"playerId":str(p),"effectId":flash["id"],"source":"player_blind","sourceOrdinal":p,
                  "durationSeconds":2,"startTick":1064,"remainingSeconds":secs} for p in (2,7,8)]
        moments.append({"tick":tick,"id":f"tick-{tick}","time":"exact fixture","label":"Observed sample","players":players,
                        "replayOverlay":{"ruleset":"bobby-replay-overlay-v1","tick":tick,"roundNumber":2,
                          "demoSha256":HASH,"effects":[smoke,flash,other],"flashes":flashes}})
    return {"evidenceKind":"recorded","mapKey":"de_mirage","side":"CT","round":2,"source":{"mapName":"de_mirage",
            "projection":"mirage-world-northup-v1","projectionConfig":{"originX":-3230,"originY":1713,"scale":5,"referencePixels":1024},
            "parser":"demoparser2","patchVersion":"14166","projectionAlignment":"unverified","tickRate":64,"tickClock":"demo",
            "roundNumber":2,"freezeEndTick":1000,"roundEndTick":1200,"demoSha256":HASH},"roster":[{"id":p["id"],"side":p["side"]} for p in moments[0]["players"]],"moments":moments}


@unittest.skipUnless(CHROMIUM, "set BOBBY_TEST_CHROMIUM for replay overlay tests")
class Batch5Viewer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        p=sync_playwright().start()
        cls.addClassCleanup(p.stop)
        cls.browser=p.chromium.launch(headless=True,executable_path=CHROMIUM)
        cls.addClassCleanup(cls.browser.close)

    def setup_view(self,width=320):
        page=self.browser.new_page(viewport={"width":width,"height":780})
        self.addCleanup(page.close)
        page.set_content('<meta charset="utf-8"><div id="viewer"></div>')
        for name in ("library","viewer","radar-diagnostics"):
            page.add_script_tag(path=str(WEB/(name+".js")))
        page.evaluate("""() => {window.render=(round,side,id)=>BobbyViewer.render(document.querySelector('#viewer'),
          round,id,()=>{},{focusSide:side});}""")
        return page

    def test_both_teams_timers_expiry_and_honest_missing_enemy(self):
        p=self.setup_view()
        r=packet()
        p.evaluate("r=>render(r,'CT','tick-1064')",r)
        self.assertEqual(p.locator("[data-bobby-player-id]").count(),10)
        self.assertEqual(p.locator("[data-bobby-focus=opponent][data-bobby-side=T]").count(),5)
        self.assertEqual(p.locator("[data-bobby-effect=smoke]").count(),2)
        self.assertEqual(p.locator("[data-bobby-effect=flash]").count(),1)
        self.assertEqual(sorted(p.locator("[data-bobby-flash-timer]").evaluate_all(
            "els=>els.map(e=>e.getAttribute('data-bobby-flash-timer'))")),["2","7","8"])
        for width in (320,1000,320):
            p.set_viewport_size({"width":width,"height":780})
            p.evaluate("()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))")
            # The exact dots may coincide; callout boxes and flash badges may not cover
            # one another or anyone's pin. Badge rects have fully opaque fills.
            audit=p.evaluate("""()=>{const list=s=>Array.from(document.querySelectorAll(s));
               const b=e=>e.getBoundingClientRect(),hit=(u,v)=>u.left<v.right-.5 && v.left<u.right-.5 &&
                u.top<v.bottom-.5 && v.top<u.bottom-.5;
               const labels=list('[data-bobby-player-label] rect'), timers=list('[data-bobby-flash-timer] rect'),
                 pins=list('[data-bobby-player-id] > :last-child'), boxes=labels.concat(timers).map(b);
               return [labels.length,timers.length,
                 boxes.some((a,i)=>boxes.slice(i+1).some(o=>hit(a,o))||pins.some(pin=>hit(a,b(pin)))),
                 timers.every(e=>getComputedStyle(e).fillOpacity==='1' && getComputedStyle(e.parentElement).opacity==='1')];
            }""")
            self.assertEqual(audit,[10,3,False,True],(width,audit))
        for idx,smokes,timers,time in ((1,1,3,"1.5s"),(2,0,3,"1.0s"),(3,0,0,None)):
            p.locator("[data-bobby-scrub]").evaluate("(e,v)=>{e.value=v;e.dispatchEvent(new Event('input'));}",str(idx))
            self.assertEqual(p.locator("[data-bobby-effect=smoke]").count(),smokes)
            self.assertEqual(p.locator("[data-bobby-effect=flash]").count(),0)
            self.assertEqual(p.locator("[data-bobby-flash-timer]").count(),timers)
            if time:self.assertEqual(p.locator("[data-bobby-flash-timer='7'] text").text_content(),time)
        r['moments'][0]['players']=r['moments'][0]['players'][:5]
        p.evaluate("r=>render(r,'T','tick-1064')",r)
        self.assertEqual(p.locator("[data-bobby-side=T]").count(),0)
        self.assertEqual(p.locator("[data-bobby-side=CT]").count(),5)
        self.assertEqual(p.locator("[data-bobby-flash-timer]").count(),1)
        self.assertEqual(p.locator("[data-bobby-flash-timer='2']").count(),1)

    def test_wrong_provenance_no_guessed_marks_or_flash_badges(self):
        p=self.setup_view(800)
        r=packet()
        for key,value in (("demoSha256","b"*64),("roundNumber",3),("tick",999),("ruleset","other")):
            rec=packet();rec['moments'][0]['replayOverlay'][key]=value
            p.evaluate("r=>render(r,'T','tick-1064')",rec)
            self.assertEqual(p.locator("[data-bobby-effect],[data-bobby-flash-timer]").count(),0,key)
        m=r['moments'][0];o=m['replayOverlay']
        o['effects'][0]['coordinateSource']="thrower_xyz"
        o['effects'][1]['world']['x']=35000
        o['effects'][2]['x']=101
        o['flashes'][0]['remainingSeconds']=5
        o['flashes'][1]['playerId']='missing'
        o['flashes'][2]['source']="flashbang_detonate"
        p.evaluate("r=>render(r,'T','tick-1064')",r)
        self.assertEqual(p.locator("[data-bobby-effect],[data-bobby-flash-timer]").count(),0)
        r=packet();r['moments'][0]['players']=[]
        p.evaluate("r=>render(r,'CT','tick-1064')",r)
        self.assertEqual(p.locator("[data-bobby-player-id],[data-bobby-flash-timer]").count(),0)
        self.assertEqual(p.locator("[data-bobby-space=markers][data-bobby-surface=grid]").count(),1)
        r['source']['projection']='unknown'
        p.evaluate("r=>render(r,'T','tick-1064')",r)
        self.assertEqual(p.locator("[data-bobby-effect],[data-bobby-flash-timer]").count(),0)
        self.assertEqual(p.locator("[data-bobby-surface=none]").count(),1)


if __name__=="__main__":
    unittest.main()
