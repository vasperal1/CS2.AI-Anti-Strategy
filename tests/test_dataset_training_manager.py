"""Training Data Manager via authenticated loopback HTTP and Chromium."""
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest
import test_dataset_api_ui as support
from test_dataset_dupes_http_ui import pack


class TrainingManagerTests(unittest.TestCase):
    def setUp(self):
        self.base=support.DatasetHttpTests()
        self.addCleanup(self.base.doCleanups)
        self.base.setUp()
        self.root=self.base.root

    def route(self,method,path,data=None,*,authorized=True):
        return self.base.call(method,"/api/datasets/"+path,data,origin=self.base.origin,token=support.TOKEN if authorized else None)

    def seed(self):
        args=dict(payload=support.ROUND,set_id="demo_agent",origin="agent",dry_run=False)
        self.assertEqual(self.route("POST","import",args)[0],200)
        other=deepcopy(args)
        other["payload"]["annotations"][0]["note"]="conflicting input"
        self.assertEqual(self.route("POST","import",other)[1]["rounds_quarantined"],1)

    def test_confirmations_clean_export_quarantine_and_backup(self):
        self.seed()
        status,result=self.route("GET","sets")
        self.assertEqual(status,200,result)
        self.assertEqual(result["sets"][0]["quarantine_count"],1)
        self.assertEqual(self.route("GET","export",authorized=False)[0],403)
        self.assertEqual(self.route("GET","export?split=quarantine")[0],400)
        clean=self.route("GET","export?set_id=demo_agent")[1]
        self.assertEqual(len(clean["rounds"]),1)
        self.assertEqual(clean["rounds"][0]["annotations"][0]["note"],"test")
        status, archived=self.route("GET","export?set_id=demo_agent&split=quarantine&profile=archive")
        self.assertEqual(status,200,archived)
        self.assertEqual(len(archived["rounds"]),1)
        self.assertEqual(archived["rounds"][0]["annotations"][0]["note"],"conflicting input")
        self.assertEqual(self.route("GET","export?profile=invalid")[0],400)
        self.assertEqual(self.route("GET","export?set_id=&split=&profile=prompt")[0],200)
        self.assertEqual(self.route("POST","clear-quarantine",{})[0],400)
        self.assertEqual(self.route("POST","reset",{"confirm":"RESET_TRAINING_DATA","backup":False})[0],400)
        status,data=self.route("POST","clear-quarantine",{"confirm":"CLEAR_QUARANTINE"})
        self.assertEqual((status,data.get("markers_cleared"),data.get("rounds_cleared")),(200,1,0),data)
        self.assertEqual(self.route("GET","sets")[1]["sets"][0]["usable_rounds"],1)
        status,data=self.route("POST","reset",{"confirm":"RESET_TRAINING_DATA","backup":True})
        self.assertEqual((status,data.get("reset")),(200,True),data)
        backup=Path(data["backup_path"])
        self.assertTrue(backup.is_file())
        self.assertEqual(backup.parent,self.root)
        self.assertEqual(self.route("GET","sets"),(200,{"sets":[]}))
        self.assertEqual(self.base.library_snapshot(),self.base.before)

    @unittest.skipUnless(os.getenv("BOBBY_TEST_CHROMIUM"),"Set BOBBY_TEST_CHROMIUM for Chromium checks.")
    def test_settings_import_zip_export_and_confirm_reset(self):
        from playwright.sync_api import sync_playwright, expect
        with sync_playwright() as driver:
            browser=driver.chromium.launch(executable_path=os.environ["BOBBY_TEST_CHROMIUM"],headless=True)
            page=browser.new_page(accept_downloads=True)
            page.goto(self.base.origin+"/#bobby_token="+support.TOKEN)
            page.locator("#settings-open").click()
            expect(page.locator("#db-reset")).to_be_visible()
            page.locator("#db-training").click()
            page.locator("#settings-training-import").click()
            page.locator("#studio-import-set").fill("agent_zip")
            page.locator("#studio-import-file").set_input_files({"name":"rounds.zip","mimeType":"application/zip","buffer":pack()})
            page.locator("#studio-import-preview").click()
            expect(page.locator("#studio-import-counts")).to_contain_text("Rounds to import: 2")
            page.locator("#studio-import-commit").click()
            expect(page.locator("#studio-import-status")).to_contain_text("Import saved")
            page.locator("#studio-import-close").click()
            row=page.locator("#settings-training-sets tr").filter(has_text="agent_zip")
            expect(row).to_be_visible()
            with page.expect_download() as dl:
                row.get_by_role("button",name="Export JSON for agent_zip").click()
            self.assertEqual(dl.value.suggested_filename,"CS2AI-agent_zip.json")
            downloaded=json.loads(Path(dl.value.path()).read_text(encoding="utf-8"))
            self.assertEqual(downloaded["privacy"]["profile"],"archive")
            page.once("dialog",lambda d:d.dismiss())
            page.locator("#settings-training-reset").click()
            expect(row).to_be_visible()
            page.once("dialog",lambda d:d.accept())
            page.locator("#settings-training-reset").click()
            expect(page.locator("#settings-training-status")).to_contain_text("Backup saved to:")
            expect(page.locator("#settings-training-sets")).to_contain_text("No imported training sets.")
            page.locator("#settings-db-tab").click()
            expect(page.locator("#db-reset")).to_be_visible()
            browser.close()
        self.assertEqual(self.base.library_snapshot(),self.base.before)
