"""Real local UI with fictional test recordings. No real match data."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from bobby.scout_server import DEMO_MAGIC
from test_scout_batch_http import InjectedServer
from test_scout_first_kill_browser import data_sets
from test_scout_targeted_fixes_browser import mirrored


@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"), "set BOBBY_TEST_CHROMIUM for Batch 5 navigation")
class ReviewNavigation(unittest.TestCase):
    def setUp(self):
        from playwright.sync_api import expect, sync_playwright
        self.expected = expect
        self.parses = []
        def analyze(path, team, *, mode="pistols"):
            self.parses.append(mode)
            if mode == "regulation":
                return data_sets()["a"]
            rows = mirrored(path, team)
            rows[0]["moments"][0]["label"] = "Opening utility window ends"
            return rows[:1]
        self.server = InjectedServer(analyze)
        self.addCleanup(self.server.stop)
        p=sync_playwright().start()
        self.addCleanup(p.stop)
        browser=p.chromium.launch(executable_path=os.environ["BOBBY_TEST_CHROMIUM"],headless=True)
        self.addCleanup(browser.close)
        self.page=browser.new_page(viewport={"width":320,"height":735})
        self.errors=[]
        self.page.on("pageerror", lambda err: self.errors.append(str(err)))
        self.loc=self.page.locator
        self.page.add_init_script("window.__BOBBY_TEST_FIXTURES__ = true")
        self.page.goto(self.server.origin)
        expect(self.loc("#parser-status")).to_have_text("Local parser ready")

    def test_clear_and_restore_single_map_and_recover_pistol_side_without_reparse(self):
        e, loc = self.expected, self.loc
        loc("#demo-files").set_input_files({"name":"example.dem","mimeType":"application/octet-stream","buffer":DEMO_MAGIC+b"a"})
        loc("#scout-button").click()
        e(loc("#source-pill")).to_have_text("Real demo")
        loc("#batch-team").select_option("Sample Team")
        e(loc("#scout-heading")).to_have_text("CT PISTOL REPORT")
        e(loc("#viewer")).not_to_contain_text("Opening utility window ends")
        e(loc("#selected-round")).to_contain_text("Pistol replay sample")
        loc("#pistol-side").select_option("T")
        e(loc("#scope-heading")).to_have_text("No eligible T pistol rounds")
        e(loc("#viewer input[type=range]")).to_have_count(0)
        e(loc("#selected-round")).to_have_text("")
        loc("#scope-recovery").get_by_role("button",name="Show CT pistols").click()
        e(loc("#scout-heading")).to_have_text("CT PISTOL REPORT")
        e(loc("#replay-panel")).to_be_visible()
        loc("#batch-map").select_option("")
        e(loc("#scope-workbench")).to_have_attribute("data-step","map")
        e(loc("#replay-panel")).to_be_hidden()
        e(loc("#viewer > *")).to_have_count(0)
        e(loc("#batch-team")).to_be_disabled()
        loc("#scope-choices").get_by_role("button",name="Choose map Dust II").click()
        e(loc("#replay-panel")).to_be_visible()
        self.assertEqual(self.parses,["pistols"])
        loc("#batch-team").select_option("Sample Team")
        loc("#pistol-side").select_option("T")
        loc("#scope-recovery").get_by_role("button",name="Choose regulation rounds").click()
        e(loc("#result-panel")).to_be_hidden()
        e(loc("#scout-button")).to_be_enabled()
        e(loc("#scout-mode")).to_have_value("regulation")
        self.assertEqual(self.parses,["pistols"])
        loc("#scout-button").click()
        e(loc("#source-pill")).to_have_text("Real demo")
        loc("#batch-team").select_option("Sample Team")
        loc("#regulation-side").select_option("T")
        e(loc("#regulation-round option:checked")).to_contain_text("R13 ·")
        e(loc("#selected-round")).to_contain_text("Round 13")
        e(loc("#route-team")).to_have_value("T")
        loc("#regulation-side").select_option("CT")
        e(loc("#regulation-round option:checked")).to_contain_text("R1 ·")
        e(loc("#selected-round")).to_contain_text("Round 1 ·")
        loc("#batch-map").select_option("")
        e(loc("#scope-heading")).to_have_text("Choose a map")
        e(loc("#replay-panel")).to_be_hidden()
        e(loc("#regulation-round option")).to_have_count(0)
        e(loc("#regulation-round")).to_be_disabled()
        self.assertEqual(self.parses,["pistols","regulation"])
        self.assertEqual(self.errors,[])

    def test_inventory_oversize_warnings_and_paging_are_separate_accessible_rows(self):
        # Sparse files, listing only. Do not send large buffers to Chromium.
        e,loc=self.expected,self.loc
        with TemporaryDirectory() as d:
            folder=Path(d)
            for i in range(25): (folder/f"group-{i:02d}.dem").write_bytes(DEMO_MAGIC)
            for name,size in (("aaa-big.dem",512),("aaa-big.dem.zst",256)):
                with (folder/name).open("wb") as f: f.truncate((size<<20)+1)
            loc("#demo-folder").set_input_files(d)
            e(loc("#folder-file-list input")).to_have_count(24)
            for sz in (512,256):
                w=loc(".folder-entry-warning").filter(has_text=f"{sz} MiB")
                e(w).to_have_count(1)
                self.assertTrue(w.evaluate("e => !e.closest('label') && e.parentElement.matches('li.folder-file')"))
                cb=w.locator("..").locator("input")
                e(cb).to_be_disabled()
                self.assertIn(w.get_attribute("id"),cb.get_attribute("aria-describedby"))
            btn=loc("#folder-more")
            e(btn).to_be_visible()
            self.assertTrue(btn.evaluate("e => !e.closest('#folder-file-list') && e.getBoundingClientRect().top >= document.querySelector('#folder-file-list').getBoundingClientRect().bottom"))
            btn.click()
            e(loc("#folder-file-list input")).to_have_count(27)
            e(btn).to_be_hidden()
            self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"),320)
            self.assertEqual(self.parses,[])
