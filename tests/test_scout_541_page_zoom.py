"""Browser-side page-zoom protection without interrupting ordinary inputs."""
import os
import unittest

import test_scout_51_library_ui as support


@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"), "set BOBBY_TEST_CHROMIUM for UI tests")
class PageZoomTests(unittest.TestCase):
    def setUp(self):
        self.base=support.LocalDemoLibraryUI()
        self.addCleanup(self.base.doCleanups)
        self.base.setUp()

    def test_modified_scroll_and_shortcuts_do_not_reach_map_or_inputs(self):
        page=self.base.page
        result=page.evaluate("""() => {
          const target=document.createElement("input");
          document.body.append(target);
          let seen=0;
          for (const name of ["wheel","keydown"]) target.addEventListener(name,()=>++seen);
          const test=(kind,options)=>{
            const Ctor=kind==="wheel"?WheelEvent:KeyboardEvent;
            const event=new Ctor(kind,{...options,bubbles:true,cancelable:true});
            const prior=seen;
            target.dispatchEvent(event);
            return [event.defaultPrevented,seen!==prior];
          };
          const cases=[
            ["wheel",{deltaY:120,ctrlKey:true}],
            ["wheel",{deltaY:-20,metaKey:true}],
            ["wheel",{deltaY:120}],
            ["wheel",{deltaY:120,shiftKey:true}],
            ...["+", "-", "=", "0"].flatMap(key=>[
              ["keydown",{key,ctrlKey:true}],["keydown",{key,metaKey:true}]]),
            ["keydown",{code:"NumpadAdd",key:"Unidentified",ctrlKey:true}],
            ["keydown",{code:"NumpadSubtract",key:"Unidentified",metaKey:true}],
            ["keydown",{code:"NumpadEqual",key:"=",ctrlKey:true}],
            ["keydown",{code:"Numpad0",key:"Unidentified",ctrlKey:true}],
            ["keydown",{code:"Numpad0",key:"Insert",ctrlKey:true}],
            ["keydown",{key:"c",ctrlKey:true}],
            ["keydown",{key:"=",shiftKey:true}],
            ["keydown",{key:" "}],
          ];
          try {return cases.map(([kind,options])=>test(kind,options));}
          finally {target.remove();}
        }""")
        blocked,kept=[True,False],[False,True]
        self.assertEqual(result,[blocked,blocked,kept,kept]+[blocked]*12+[kept]*4)
        self.assertEqual(self.base.errors,[])

    def test_unmodified_wheel_still_scrolls_normally_outside_map(self):
        page=self.base.page
        page.evaluate("""() => {
          const pane=document.createElement("div");
          pane.id="zoom-scroll-fixture";
          pane.style.cssText="position:fixed;top:83px;left:110px;width:180px;height:132px;overflow:auto;z-index:9999";
          const filler=document.createElement("div");filler.style.height="550px";
          pane.append(filler);document.body.append(pane);
        }""")
        page.mouse.move(160,120)
        page.mouse.wheel(0,180)
        page.wait_for_function('document.querySelector("#zoom-scroll-fixture").scrollTop > 100')
        self.assertEqual(self.base.errors,[])

    def test_replay_note_copy_shortcuts_still_work(self):
        page=self.base.page
        page.context.grant_permissions(["clipboard-read","clipboard-write"])
        page.evaluate("""() => {
          const input=document.createElement("input");
          input.id="zoom-note-fixture";
          input.style.cssText="position:fixed;top:83px;left:110px;width:180px;z-index:9999";
          document.body.append(input);
        }""")
        field=page.locator("#zoom-note-fixture")
        for number,shortcut in enumerate(("Control+c","Control+Insert")):
            with self.subTest(shortcut=shortcut):
                expected=f"annotation copy {number}"
                field.fill(expected)
                field.select_text()
                page.keyboard.press(shortcut)
                page.wait_for_function("value=>navigator.clipboard.readText().then(text=>text===value)",arg=expected)
        self.assertEqual(self.base.errors,[])
