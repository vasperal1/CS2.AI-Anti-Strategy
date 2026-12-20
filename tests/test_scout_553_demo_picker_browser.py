"""Readable local demo options preserve literal file tooltips and full local identities."""
import os
import unittest

import test_scout_52_tools_ui as tools
import test_scout_studio_browser as studio


@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"),"set BOBBY_TEST_CHROMIUM")
class Scout553DemoPickerBrowserTests(unittest.TestCase):
    def test_studio_formats_two_or_one_teams_and_older_or_missing_metadata(self):
        base=studio.TacticalStudioBrowserTests()
        self.addCleanup(base.doCleanups)
        base.setUp()
        base.additional_demos=[
            {"demo_hash":"a"*64,"map_name":"de_mirage","filename":"1-679d4d8a-4cf9-4962-9280-17ca2d68a0ce-1-1.dem",
             "coverage_key":"regulation","mode":"regulation","team_names":["Sample Squad","Sample Rivals"]},
            {"demo_hash":"b"*64,"map_name":"de_ancient","filename":"Atrial-Final-Camera.dem.zst",
             "coverage_key":"pistols","mode":"pistols","team_names":["Solo Squad"]},
            {"demo_hash":"d"*64,"map_name":"de_dust2","filename":r"C:\private\do-not-display.dem",
             "coverage_key":None,"mode":None,"team_names":[]},
        ]
        base.loc("#tools-open").click()
        base.loc("#tool-card-studio").click()
        picker=base.loc("#studio-demo")
        options=picker.locator("option")
        base.expect(options).to_have_text([
            "Choose a saved demo…",
            "Dust II · real-mat",
            "Sample Squad vs Sample Rivals · Mirage · 1-679d4d",
            "Solo Squad · Ancient · Atrial-F",
            "Dust II · Saved recording · cache missing",
        ])
        for index,item in enumerate(base.additional_demos[:2],2):
            base.expect(options.nth(index)).to_have_attribute("title",item["filename"])
        picker.select_option(base.demo_hash)
        base.expect(base.loc("#studio-viewer [data-bobby-tick]")).to_have_text(f"Tick {base.t}")
        base.expect(picker).to_have_attribute("title","real-match.dem")
        self.assertFalse(any(name in ("start","scout","open") for name,_ in base.base.calls))
        self.assertFalse(base.base.errors)

    def test_inspector_picker_uses_same_full_name_title_and_keeps_export_workflow(self):
        base=tools.ToolsBrowserTests()
        self.addCleanup(base.doCleanups)
        base.setUp()
        base.demo["team_names"]=["<West>","North & Main"]
        base.demo["filename"]="1-abcdef0-1234-4321.dem"
        base.enter("inspector")
        picker=base.loc("#audit-demo")
        option=picker.locator("option[value='1']")
        base.expect(option).to_have_text("<West> vs North & Main · Dust II · 1-abcdef")
        base.expect(option).to_have_attribute("title",base.demo["filename"])
        self.assertEqual(option.evaluate("element=>element.children.length"),0)
        picker.select_option("1")
        base.expect(picker).to_have_attribute("title",base.demo["filename"])
        base.expect(base.loc("#audit-versions")).to_contain_text("P1")
        self.assertFalse(base.base.errors)
