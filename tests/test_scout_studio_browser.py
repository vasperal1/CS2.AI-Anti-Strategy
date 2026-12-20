"""Tactical Studio through the launcher-authorized Tools user entry."""
import json
import os
import unittest
import test_scout_51_library_ui as support
from bobby.scout_studio_codebook import new_codebook


@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"), "set BOBBY_TEST_CHROMIUM")
class TacticalStudioBrowserTests(unittest.TestCase):
    def setUp(self):
        self.base=support.LocalDemoLibraryUI()
        self.addCleanup(self.base.doCleanups)
        self.base.setUp()
        self.page,self.expect=self.base.page,self.base.expect
        self.payload=self.base.payload
        self.demo_hash=self.payload["demoSha256"]
        self.calls=[]
        self.rows=[]
        self.verdicts=[]
        self.additional_demos=[]
        self.additional_reports={}
        self.sprint_data={"progress":{"labeled":0,"total":0},"next":None,"complete":False}
        self.orphan=False
        self.native=False
        self.decisions=[]
        self.page.on("dialog",lambda d: self.answer(d))
        rd=self.payload["rounds"][0]
        t=rd["moments"][0]["tick"]
        rd["source"].update(roundNumber=1,tickRate=64,parser="demoparser2",
                            demoSha256=self.demo_hash,mapName="de_dust2",patchVersion="14199",
                            projection="dust2-world-northup-v1",projectionAlignment="reviewed",
                            projectionConfig={"originX":-2476,"originY":3239,"scale":4.4,"referencePixels":1024})
        rd["moments"]=[{**rd["moments"][0],"id":f"tick-{t}"}]
        self.t=t
        for p in rd["moments"][0]["players"]:p["isAlive"]=True
        for offset in (128,384):
            rd["moments"].append({**rd["moments"][0],"tick":t+offset,"id":f"tick-{t+offset}"})
        self.player=next(row["id"] for row in rd["roster"] if row["side"]=="CT")
        self.actor=next(row["id"] for row in rd["roster"] if row["side"]=="T")
        self.actor_two=next(row["id"] for row in rd["roster"] if row["side"]=="T" and row["id"]!=self.actor)
        self.player_names={p["id"]:p["label"] for p in rd["roster"]}
        self.page.unroute("**/api/**")
        self.page.route("**/api/**",self.api)

    def answer(self,dialog):
        self.assertTrue(self.decisions,dialog.message)
        accepted=self.decisions.pop(0)
        (dialog.accept if accepted else dialog.dismiss)()

    def loc(self,s):
        return self.page.locator(s)

    def api(self,route):
        name=route.request.url.rsplit("/",1)[-1]
        if name=="health" and self.native:
            response=route.fetch().json()
            return route.fulfill(json={**response,"rememberedLibraryAvailable":True,
                                      "localDemoLibraryAvailable":True,"studioNativeSaveAvailable":True})
        if not name.startswith("studio-"):return self.base.api(route)
        self.assertEqual(route.request.headers.get("x-bobby-library-token"),"c"*64)
        args=route.request.post_data_json if route.request.post_data else {}
        self.calls.append((name,args))
        if name=="studio-catalog":
            answer={"demos":[{"demo_hash":self.demo_hash,"map_name":"de_dust2","filename":"real-match.dem",
                             "coverage_key":None if self.orphan else "regulation","mode":"regulation"},*self.additional_demos]}
        elif name=="studio-codebook":
            answer={"codebook":new_codebook()}
        elif name=="studio-sprint":
            answer=self.sprint_data(args) if callable(self.sprint_data) else self.sprint_data
        elif name=="studio-open":
            self.assertFalse(self.orphan)
            answer={"report":self.additional_reports.get((args["demo_hash"],args["coverage_key"]),self.payload)}
        elif name=="studio-list":
            answer={key:[r for r in rows if not args.get("round_number") or r["round_number"]==args["round_number"]]
                    for key,rows in (("annotations",self.rows),("verdicts",self.verdicts))}
            from collections import Counter
            answer["annotation_counts"]=dict(Counter(r["round_number"] for r in self.rows))
        elif name=="studio-verdict-save":
            row={**args,"map_name":"de_dust2","updated_at":"2026-12-18T00:02Z"}
            self.verdicts=[r for r in self.verdicts if (r["round_number"],r["side"])!=(row["round_number"],row["side"])]+[row]
            answer={"verdict":row}
        elif name=="studio-save":
            pins=[{**p,"player_name":self.player_names[p["player_id"]]} for p in args.get("players",[])]
            row={**args,"id":args.get("id",11),"map_name":"de_dust2","round_time_sec":(args["tick"]-self.t+320)/64,
                 "players":pins,**(pins[0] if pins else {"player_id":None,"player_name":None}),"created_at":"2026-12-18T00:01Z"}
            self.rows=[r for r in self.rows if r["id"]!=row["id"]]+[row]
            answer={"annotation":row}
        elif name=="studio-delete":
            self.rows=[r for r in self.rows if r["id"]!=args["id"]]
            answer={"deleted":True}
        elif name=="studio-export":
            if args.get("save_to_folder"):
                answer={"status":"saved","filename":"CS2.AI Training Pack.json","bytes":88}
            else:
                verdict_keys=["primary_tactic"] if args.get("omit_notes") else ["primary_tactic","summary_note"]
                annotation_keys=["tick","labels","beat","exclusions","custom_tags","strokes"]
                if not args.get("omit_notes"):annotation_keys.append("note")
                answer={"format":"cs2ai-studio-training-v2","evidence_version":2,
                        "rounds":[{"round_number":1,"evidence":{"first_contact":None},
                                   "round_verdict":{r["side"]:{key:r[key] for key in verdict_keys} for r in self.verdicts},
                                   "annotations":[{key:r.get(key) for key in annotation_keys} for r in self.rows]}]}
        else:raise AssertionError("unexpected studio route "+name)
        route.fulfill(json=answer)

    def enter(self):
        self.loc("#tools-open").click()
        self.loc("#tool-card-studio").click()
        self.expect(self.loc("#tactical-studio")).to_be_visible()
        if not self.orphan:
            self.expect(self.loc("#studio-viewer [data-bobby-tick]")).to_have_text(f"Tick {self.t}")
            self.expect(self.loc("#studio-canvas")).to_be_visible()

    def seek(self,index,tick):
        self.loc("#studio-viewer [data-bobby-scrub]").evaluate("(e,i)=>{e.value=i;e.dispatchEvent(new Event('input',{bubbles:true}));}",index)
        self.expect(self.loc("#studio-viewer [data-bobby-tick]")).to_have_text(f"Tick {tick}")

    def stroke(self,color):
        self.loc('[data-studio-marker="'+color+'"]').click()
        board=self.loc("#studio-canvas")
        board.scroll_into_view_if_needed()
        box=board.bounding_box()
        self.assertGreater(box["width"],100)
        x,y=box["x"],box["y"]
        start=(x+box["width"]*0.24, y+box["height"]*0.26)
        stop=(x+box["width"]*0.61, y+box["height"]*0.64)
        self.page.mouse.move(*start);self.page.mouse.down();self.page.mouse.move(*stop,steps=6);self.page.mouse.up()

    def alpha(self):
        return self.loc("#studio-canvas").evaluate("e=>e.getContext('2d').getImageData(0,0,e.width,e.height).data.some((v,i)=>i%4===3 && v>0)")

    def test_draw_tag_save_jump_edit_delete_and_training_pack(self):
        self.enter()
        self.assertEqual(self.loc("#studio-canvas").evaluate("e=>getComputedStyle(e).pointerEvents"),"none")
        self.stroke("gold");self.stroke("blue")
        self.loc("#studio-undo").click()
        self.assertTrue(self.alpha())
        self.loc("#studio-clear").click()
        self.assertFalse(self.alpha())
        self.stroke("gold")
        self.loc("#studio-side").select_option("BOTH")
        self.loc('[data-studio-tag="a_rush"]').click()
        self.loc('[data-studio-tag="retake"]').click()
        self.loc(f'[data-studio-player="{self.player}"]').click()
        self.loc(f'[data-studio-player="{self.actor}"]').click()
        self.loc("#studio-note").fill("Hold until the entry.")
        self.loc("#studio-window").fill("2")
        self.loc("#studio-save").click()
        self.expect(self.loc("#studio-status")).to_have_text("Annotation saved.")
        saved,=self.rows
        self.assertEqual((saved["tick"],saved["side"],saved["labels"],[p["player_id"] for p in saved["players"]],saved["visibility_radius_sec"]),
                         (self.t,"BOTH",["a_rush","retake"],[self.player,self.actor],2))
        line,=saved["strokes"]
        self.assertEqual(line["color"],"gold")
        for p in line["points"]:self.assertTrue(0<=p["x"]<=1 and 0<=p["y"]<=1)
        self.assertAlmostEqual(line["points"][0]["x"],.24,delta=.02)
        self.seek(1,self.t+128);self.assertTrue(self.alpha())  # inclusive edge
        self.seek(2,self.t+384);self.assertFalse(self.alpha()) # not held to a later tick
        row=self.loc("#studio-timeline [data-studio-annotation='11']")
        self.expect(row).to_contain_text(", ".join(self.player_names[p] for p in (self.player,self.actor)))
        row.get_by_role("button",name="Jump").click()
        self.expect(self.loc("#studio-viewer [data-bobby-tick]")).to_have_text(f"Tick {self.t}")
        row.get_by_role("button",name="Edit").click()
        self.loc("#studio-note").fill("Added a note.")
        self.loc("#studio-save").click()
        self.expect(row).to_contain_text("Added a note.")
        with self.page.expect_download() as info:
            self.loc("#studio-export").click()
        data=json.loads(info.value.path().read_text())
        self.assertEqual(data,json.loads(self.loc("#studio-json").input_value()))
        self.loc("#studio-export-scope").select_option("all")
        self.loc("#studio-export-omit-notes").check()
        with self.page.expect_download():self.loc("#studio-export").click()
        self.assertEqual(self.calls[-1],("studio-export",{"scope":"all","omit_notes":True}))
        self.decisions.extend([False,True])
        row.get_by_role("button",name="Delete").click()
        self.expect(row).to_be_visible()
        row.get_by_role("button",name="Delete").click()
        self.expect(row).to_have_count(0)
        self.assertEqual(self.rows,[])
        self.assertEqual(self.base.errors,[])
        self.assertFalse(any(name in ("start","scout","open","state") for name,_ in self.base.calls))

    def test_orphan_has_disabled_jump_and_edit_and_readable_annotation(self):
        self.orphan=True
        self.rows=[{"demo_hash":self.demo_hash,"round_number":1,"tick":self.t,"id":99,"round_time_sec":5,
                    "side":"T","labels":["lurk"],"player_name":None,"note":"Retained note.","strokes":[],
                    "visibility_radius_sec":5}]
        self.enter()
        row=self.loc("#studio-timeline [data-studio-annotation='99']")
        self.expect(row).to_contain_text("Retained note.")
        self.expect(row.get_by_role("button",name="Jump")).to_be_disabled()
        self.expect(row.get_by_role("button",name="Edit")).to_be_disabled()
        self.expect(row.get_by_role("button",name="Delete")).to_be_enabled()
        self.expect(self.loc("#studio-save")).to_be_disabled()
        self.assertFalse(any(name=="studio-open" for name,_ in self.calls))
        self.assertEqual(self.base.errors,[])

    def test_history_retains_unsaved_draft_and_native_export_uses_explicit_chooser(self):
        self.native=True
        self.enter()
        self.loc("#studio-note").fill("Draft only.")
        self.loc("#workbench-back").click()
        self.expect(self.loc("#tactical-studio")).to_be_hidden()
        self.loc("#workbench-forward").click()
        self.expect(self.loc("#studio-note")).to_have_value("Draft only.")
        self.expect(self.loc("#studio-viewer [data-bobby-tick]")).to_have_text(f"Tick {self.t}")
        self.assertFalse(any(name=="studio-save" for name,_ in self.calls))
        self.expect(self.loc("#studio-save-folder")).to_be_visible()
        self.loc("#studio-save-folder").click()
        self.expect(self.loc("#studio-status")).to_have_text("Saved CS2.AI Training Pack.json in your selected folder.")
        self.assertEqual(self.calls[-1],("studio-export",{"scope":"demo","demo_hash":self.demo_hash,
                                                       "omit_notes":False,"save_to_folder":True}))
        self.assertEqual(self.base.errors,[])

    def test_same_map_coordinates_after_zoom_pan_and_reset(self):
        self.enter()
        root=self.loc("#studio-viewer")
        view=root.locator(".bobby-viewer__map")
        self.expect(root.locator(".bobby-viewer")).to_have_attribute("data-bobby-surface","art")
        self.loc('[data-studio-marker="gold"]').click()
        canvas=root.locator("#studio-canvas")
        canvas.scroll_into_view_if_needed()
        self.assertTrue(canvas.evaluate("el=>el.parentElement.querySelector('svg')!==null"))
        def scene_point(x,y):
            box=canvas.bounding_box()
            return box["x"]+box["width"]*x,box["y"]+box["height"]*y
        def draw():
            self.page.mouse.move(*scene_point(.44,.46));self.page.mouse.down()
            self.page.mouse.move(*scene_point(.55,.50),steps=6);self.page.mouse.up()
        def camera_attribute(name):
            return float(view.get_attribute("data-bobby-"+name))
        def pan(button, dx,dy):
            p=scene_point(.5,.5);self.page.mouse.move(*p)
            if button=="left":self.page.keyboard.down("Space")
            self.page.mouse.down(button=button)
            self.page.mouse.move(p[0]+dx,p[1]+dy,steps=4);self.page.mouse.up(button=button)
            if button=="left":self.page.keyboard.up("Space")

        draw()
        # Chromium dispatches wheel coordinates in integer CSS pixels.
        # Compare the same map point actually under that cursor, rather
        # than the nearby fractional request amplified by the zoom factor.
        initial_box=canvas.bounding_box()
        anchor=tuple(round(pixel) for pixel in scene_point(.47,.46))
        u=(anchor[0]-initial_box["x"])/initial_box["width"]
        v=(anchor[1]-initial_box["y"])/initial_box["height"]
        self.page.mouse.move(*anchor)
        self.page.mouse.wheel(0,-500)
        self.expect(view).not_to_have_attribute("data-bobby-zoom","1")
        self.assertGreater(camera_attribute("zoom"),2)
        zoomed=scene_point(u,v)
        self.assertLess(abs(zoomed[0]-anchor[0]),1.1)
        self.assertLess(abs(zoomed[1]-anchor[1]),1.1)
        before=camera_attribute("pan-x")
        pan("middle",23,-19)
        self.assertGreater(camera_attribute("pan-x"),before)
        before=camera_attribute("pan-x")
        pan("left",-17,11)
        self.assertLess(camera_attribute("pan-x"),before)
        draw()
        self.loc("#studio-save").click()
        self.expect(self.loc("#studio-status")).to_have_text("Annotation saved.")
        s,t=self.rows[0]["strokes"]
        self.assertEqual((s["color"],t["color"]),("gold","gold"))
        for a,b,target in ((s["points"][0],t["points"][0],(.44,.46)),
                           (s["points"][-1],t["points"][-1],(.55,.50))):
            for coord,wanted in zip(("x","y"),target,strict=True):
                self.assertAlmostEqual(a[coord],b[coord],delta=.008)
                self.assertAlmostEqual(b[coord],wanted,delta=.008)
        self.assertTrue(self.alpha())
        self.loc("#studio-aim").click()
        root.locator(f'[data-bobby-player-id="{self.actor}"] > path').click()
        root.locator(f'[data-bobby-player-id="{self.actor_two}"] > path').click()
        self.expect(self.loc("#studio-player-count")).to_have_text("2 selected")
        self.expect(root.locator("[data-studio-selected=true]")).to_have_count(2)
        root.locator(f'[data-bobby-player-id="{self.actor}"] > path').click()
        self.expect(self.loc(f'[data-studio-player="{self.actor}"]')).to_have_attribute("aria-pressed","false")
        self.expect(root.locator("[data-studio-selected=true]")).to_have_count(1)
        root.locator("[data-bobby-zoom-in]").click()
        self.assertGreater(camera_attribute("zoom"),2)
        root.locator("[data-bobby-zoom-out]").click()
        self.page.mouse.move(*scene_point(.5,.5));self.page.mouse.wheel(0,-3000)
        self.expect(view).to_have_attribute("data-bobby-zoom","4")
        root.locator("[data-bobby-zoom-reset]").click()
        self.expect(view).to_have_attribute("data-bobby-zoom","1")
        self.expect(view).to_have_attribute("data-bobby-pan-x","0")
        self.expect(view).to_have_attribute("data-bobby-pan-y","0")
        self.assertTrue(self.alpha())
        self.assertEqual(self.base.errors,[])

    def test_legacy_pin_can_add_clear_and_save_zero_players(self):
        self.rows=[{"demo_hash":self.demo_hash,"round_number":1,"tick":self.t,"id":9,
                    "round_time_sec":5,"side":"T","labels":["lurk"],"player_id":self.actor,
                    "player_name":self.player_names[self.actor],"note":"Legacy note","strokes":[],
                    "visibility_radius_sec":5}]
        self.enter()
        self.expect(self.loc("#studio-player")).to_have_count(0)
        row=self.loc("#studio-timeline [data-studio-annotation='9']")
        self.expect(row).to_contain_text(self.player_names[self.actor])
        row.get_by_role("button",name="Edit").click()
        chips={p:self.loc(f'[data-studio-player="{p}"]') for p in (self.actor,self.actor_two,self.player)}
        dot=self.loc(f'[data-bobby-player-id="{self.actor}"]')
        self.expect(chips[self.actor]).to_have_attribute("aria-pressed","true")
        self.expect(dot).to_have_attribute("data-studio-selected","true")
        self.expect(chips[self.player]).to_be_disabled()
        chips[self.actor_two].click()
        self.expect(self.loc("#studio-player-count")).to_have_text("2 selected")
        self.expect(self.loc("#studio-save")).to_be_enabled()
        self.assertFalse(any(name=="studio-save" for name,_ in self.calls))
        self.loc("#studio-save").click()
        self.expect(self.loc("#studio-status")).to_have_text("Annotation saved.")
        self.assertEqual([p["player_id"] for p in self.rows[0]["players"]],[self.actor,self.actor_two])
        row.get_by_role("button",name="Edit").click()
        self.loc("#studio-side").select_option("CT")
        self.expect(chips[self.actor]).to_be_enabled()  # An ineligible old pin can be removed.
        self.expect(self.loc("#studio-save")).to_be_disabled()  # The T-side tag remains incompatible.
        self.loc("#studio-side").select_option("T")
        self.loc("#studio-clear-players").click()
        self.expect(self.loc("#studio-player-count")).to_have_text("0 selected")
        self.expect(self.loc("#studio-viewer [data-studio-selected=true]")).to_have_count(0)
        self.loc("#studio-save").click()
        self.expect(self.loc("#studio-status")).to_have_text("Annotation saved.")
        self.assertEqual(self.rows[0]["players"],[])
        self.expect(row).not_to_contain_text(self.player_names[self.actor])
        self.expect(row).to_contain_text("Legacy note")
        self.assertEqual(self.base.errors,[])
