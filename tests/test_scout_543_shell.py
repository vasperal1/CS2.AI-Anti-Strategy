"""Native icon-rail relocation and curated local icon registry."""
from contextlib import closing
from http.client import HTTPConnection
import json
import os
from pathlib import Path
from threading import Thread
import unittest
from xml.etree import ElementTree

from bobby.scout_server import create_server
import test_scout_51_library_ui as fixture


ROOT=Path(__file__).resolve().parents[1]


class IconsServing(unittest.TestCase):
    def test_icon_files_are_exact_static_routes(self):
        with create_server(web_dir=ROOT/"web") as server:
            thread=Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                for path,mime in (("/icons.js","text/javascript"),("/assets/icons/tactical.svg","image/svg+xml")):
                    with self.subTest(path=path),closing(HTTPConnection(server.authority,timeout=5)) as connection:
                        connection.request("GET",path)
                        result=connection.getresponse()
                        self.assertEqual(result.status,200)
                        self.assertEqual(result.getheader("Content-Type").split(";")[0],mime)
                        self.assertEqual(result.read(),(ROOT/"web"/path.lstrip("/")).read_bytes())
                with closing(HTTPConnection(server.authority,timeout=5)) as connection:
                    connection.request("GET","/assets/icons/not-allowlisted.svg")
                    self.assertEqual(connection.getresponse().status,404)
            finally:
                server.shutdown();thread.join(timeout=5)

    def test_pack_originals_and_validated_symbols_match(self):
        ns="{http://www.w3.org/2000/svg}"
        sprite=ElementTree.parse(ROOT/"web/assets/icons/tactical.svg").getroot()
        manifest=json.loads((ROOT/"icons-manifest.json").read_text())
        self.assertEqual(len(manifest),48)
        self.assertIn("skull",manifest)
        self.assertEqual(len(sprite),48)
        self.assertEqual({node.attrib["id"] for node in sprite},{"bobby-icon-"+name for name in manifest})
        allowed={"path":{"d"},"circle":{"cx","cy","r"},"ellipse":{"cx","cy","rx","ry"},
                 "rect":{"x","y","rx","width","height"},"polygon":{"points"},"polyline":{"points"}}
        for symbol in sprite:
            name=symbol.attrib["id"].removeprefix("bobby-icon-")
            with self.subTest(name=name):
                self.assertEqual(manifest[name],f"web/assets/icons/{name}.svg")
                fixture=ElementTree.parse(ROOT/manifest[name]).getroot()
                self.assertEqual(fixture.tag,ns+"svg")
                self.assertEqual(symbol.tag,ns+"symbol")
                self.assertEqual(symbol.attrib,{"id":"bobby-icon-"+name,**fixture.attrib})
                self.assertEqual(set(fixture.attrib),{"viewBox","fill","stroke","stroke-width","stroke-linecap","stroke-linejoin"})
                self.assertEqual(fixture.get("fill"),"none")
                self.assertEqual(fixture.get("stroke"),"currentColor")
                self.assertIn(fixture.get("viewBox"),("0 0 24 24","0 0 36 16"))
                self.assertEqual([(e.tag,e.attrib) for e in symbol],[(e.tag,e.attrib) for e in fixture])
                for shape in symbol:
                    self.assertIn(shape.tag.removeprefix(ns),allowed)
                    self.assertLessEqual(set(shape.attrib),allowed[shape.tag.removeprefix(ns)])
                    self.assertFalse(len(shape) or (shape.text or "").strip())
                    self.assertTrue(all("url" not in value.lower() for value in shape.attrib.values()))

    def test_standalone_contains_exact_curated_sprite(self):
        html=(ROOT/"CS2.AI-Preview.html").read_text()
        sprite=(ROOT/"web/assets/icons/tactical.svg").read_text().strip()
        icon_js=(ROOT/"web/icons.js").read_text().strip()
        self.assertEqual(html.count(sprite),1)
        self.assertEqual((ROOT/"web/index.html").read_text().count(sprite),1)
        self.assertEqual(html.count(icon_js),1)
        self.assertNotIn('src="icons.js"',html)
        self.assertNotIn('<!-- CS2AI_ICON_SPRITE -->',html)


@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"),"set BOBBY_TEST_CHROMIUM for local UI tests")
class NativeShellBrowser(unittest.TestCase):
    def setUp(self):
        self.base=fixture.LocalDemoLibraryUI()
        self.addCleanup(self.base.doCleanups)
        self.base.setUp()
        self.page,self.loc,self.expect=self.base.page,self.base.loc,self.base.expect

    def test_scope_actions_stay_available_after_rail_relocation(self):
        self.loc("#remembered-pick").click()
        self.expect(self.loc("#workspace-controls #remembered-refresh")).to_be_visible()
        self.page.get_by_role("button",name="Scout game-1.dem",exact=True).click()
        self.expect(self.loc("#scope-sidebar #batch-map")).to_be_visible()
        self.expect(self.loc("#scope-sidebar #batch-team")).to_be_visible()
        self.expect(self.loc("#scope-sidebar #pistol-side")).to_be_visible()
        self.expect(self.loc("#scope-sidebar #round-list button")).to_have_count(2)
        self.expect(self.loc("#viewer [data-bobby-tick]")).to_be_visible()
        self.expect(self.loc("#workspace-controls")).to_be_hidden()
        self.expect(self.loc("#library-pane :is(#batch-map,#remembered-pick)")).to_have_count(0)
        self.assertEqual(self.base.errors,[])

    def test_report_uses_one_workspace_scroll_at_desktop_and_narrow_width(self):
        self.loc("#remembered-pick").click()
        self.page.get_by_role("button",name="Scout game-1.dem",exact=True).click()
        self.expect(self.loc("#scope-sidebar #pistol-side")).to_be_visible()
        for width,height in ((1920,1032),(320,680)):
            self.page.set_viewport_size({"width":width,"height":height})
            self.loc("#workbench-canvas").evaluate("node=>node.scrollTop=0")
            first=self.loc("#round-list button").first.bounding_box()
            heading=self.loc("#replay-heading").bounding_box()
            self.assertLess(first["y"]+first["height"],heading["y"])
            self.assertLess(first["y"]+first["height"],height)
            self.expect(self.loc("#workbench-canvas")).to_have_css("overflow-y","auto")
            for selector in ["#scope-sidebar","#workspace-controls","#replay-panel",".scout-panel"]:
                self.assertEqual(self.loc(selector).evaluate("el => getComputedStyle(el).overflowY"),"visible")
            self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"),width)
        self.assertEqual(self.base.errors,[])

    def test_icon_lookup_uses_only_local_registry_and_text_fallback(self):
        state=self.page.evaluate("""() => {
          const icon=window.BobbyIcons.render("weapon_ak47",{label:"AK-47"});
          const fallback=window.BobbyIcons.render("https://not-allowed.example/a.svg",{label:"Future weapon"});
          return [icon.getAttribute("aria-label"),icon.querySelector("use")?.getAttribute("href"),
              icon.querySelector("svg")?.getAttribute("stroke"),fallback.querySelector("svg")===null,
              fallback.textContent,fallback.getAttribute("aria-label")];
        }""")
        self.assertEqual(state,["AK-47","#bobby-icon-ak47",
                                "currentColor",True,"FUT","Future weapon"])
        self.assertEqual(self.base.errors,[])

    def test_weapon_and_status_aliases_retained_and_rail_uses_local_svg(self):
        expected={
            "weapon_Glock-18":"glock","weapon_usp_silencer":"usp","Five-Seven":"fiveseven",
            "Desert Eagle":"deagle","CZ75-Auto":"cz75","Tec-9":"tec9","Dual Berettas":"dualies",
            "weapon_hkp2000":"p2000","weapon_mac-10":"mac10","UMP-45":"ump45",
            "weapon_ak47":"ak47","M4A1-S":"m4a1s","weapon_m4a1":"m4a4","Galil AR":"galil",
            "weapon_sg556":"sg553","SSG 08":"ssg08","MAG-7":"mag7","weapon_knife_karambit":"knife",
            "Smoke Grenade":"smoke","weapon_smokegrenade":"smoke","High Explosive Grenade":"hegrenade",
            "weapon_incgrenade":"incendiary","Decoy Grenade":"decoy","helmet":"armor-helmet",
            "defuser":"defuse-kit","Crouch":"crouch","Walking":"walk",
        }
        actual=self.page.evaluate("""keys=>Object.fromEntries(keys.map(name=>[
          name,window.BobbyIcons.glyph(name)?.querySelector("use").getAttribute("href").split("#bobby-icon-")[1]
        ]))""",list(expected))
        self.assertEqual(actual,expected)
        for item,text in {"weapon_mp5sd":"MP5","weapon_negev":"NGV","R8 Revolver":"R8","weapon_taser":"ZEUS"}.items():
            self.assertEqual(self.page.evaluate("item=>window.BobbyIcons.render(item).textContent",item),text)
        for button,name in (("home-button","home"),("tools-open","tools"),("settings-open","settings")):
            icon=self.loc(f"#{button} svg")
            self.expect(icon.locator("use")).to_have_attribute("href",f"#bobby-icon-nav-{name}")
            icon.evaluate("""icon => {icon.style.color='rgb(59, 130, 246)'}""")
            self.page.wait_for_function("""selector=>[...document.querySelectorAll(selector)].some(node=>{
                const box=node.getBBox();return box.width>0&&box.height>0;
            })""",arg=f"#{button} svg use")
            self.assertEqual(icon.evaluate("svg=>getComputedStyle(svg).stroke"),"rgb(59, 130, 246)")
        self.assertEqual(self.base.errors,[])

    def open_legacy_with_refresh(self, *, fail=False):
        self.base.entries[0].update(status="analyzed",availableModes=["pistols"])
        for row in self.base.payload["rounds"]:
            for moment in row["moments"]:
                moment["id"]=f'tick-{moment["tick"]}'
            row["openingMoment"]=row["moments"][0]["id"]
        self.base.saved=True
        self.base.fail_next=fail
        self.page.unroute("**/api/**")
        def route(request):
            name=request.request.url.rsplit("/",1)[-1]
            if name=="health":
                info=request.fetch().json()
                info.update(rememberedLibraryAvailable=True,localDemoLibraryAvailable=True,
                            playerTelemetryRefreshAvailable=True)
                request.fulfill(json=info)
                return
            if name=="open" and not fail and any(body.get("refreshTelemetry") is True
                                                for action,body in self.base.calls if action=="start"):
                for row in self.base.payload["rounds"]:
                    actor=row["roster"][0]
                    row["player_states"]={"samples":{
                        str(moment["tick"]):{actor["id"]:{"side":actor["side"],"health":73}}
                        for moment in row["moments"]}}
            self.base.api(request)
        self.page.route("**/api/**",route)
        self.base.open_window()
        self.loc("#remembered-pick").click()
        self.page.get_by_role("button",name="Open game-1.dem",exact=True).click()
        self.expect(self.loc("#refresh-player-stats")).to_be_visible()
        self.assertFalse(any(action=="start" for action,_ in self.base.calls))

    def test_legacy_refresh_is_explicit_single_file_and_current_scope(self):
        self.open_legacy_with_refresh()
        with self.page.expect_response(lambda r:r.url.endswith("/api/library/start") and r.status==200):
            self.loc("#refresh-player-stats").click()
        self.expect(self.loc("#viewer [data-bobby-hud-hp]").filter(has_text="73")).to_have_count(1)
        self.expect(self.loc("#scout-button")).not_to_have_attribute("aria-busy","true")
        self.expect(self.loc("#source-pill")).to_have_text("Real demo")
        self.expect(self.loc("#refresh-player-stats")).to_be_hidden()
        starts=[body for action,body in self.base.calls if action=="start"]
        self.assertEqual(starts,[{"id":self.base.entries[0]["id"],"mode":"pistols","refreshTelemetry":True}])
        self.assertEqual(self.base.errors,[])

    def test_failed_legacy_refresh_retains_cache_view(self):
        self.open_legacy_with_refresh(fail=True)
        before=self.loc("#viewer [data-bobby-tick]").text_content()
        self.loc("#refresh-player-stats").click()
        self.expect(self.loc("#status")).to_contain_text("saved replay is unchanged")
        self.expect(self.loc("#viewer [data-bobby-tick]")).to_have_text(before)
        self.assertEqual(self.base.errors,[])
