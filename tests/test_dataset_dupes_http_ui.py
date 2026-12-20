"""Import option passthrough and multi-round archive preview in the real UI."""
from copy import deepcopy
from http.client import HTTPConnection
from io import BytesIO
import json
import os
import unittest
from zipfile import ZipFile
import test_dataset_api_ui as support


def pack(note=None):
    first=deepcopy(support.ROUND)
    if note is not None:
        first["annotations"][0]["note"]=note
    second=deepcopy(first)
    second["round_number"]=13
    blob=BytesIO()
    with ZipFile(blob,"w") as archive:
        archive.writestr("opening.json",json.dumps(first))
        archive.writestr("second.json",json.dumps(second))
    return blob.getvalue()


class DatasetDuplicateHooks(unittest.TestCase):
    def setUp(self):
        self.base=support.DatasetHttpTests()
        self.addCleanup(self.base.doCleanups)
        self.base.setUp()

    def send_zip(self, payload, options, token=support.TOKEN):
        base=self.base
        conn=HTTPConnection("127.0.0.1",base.server.server_port,timeout=5)
        try:
            conn.request("POST","/api/datasets/import",payload,{"Content-Type":"application/zip",
                "Origin":base.origin,"X-Bobby-Library-Token":token,"X-Bobby-Dataset-Options":json.dumps(options)})
            response=conn.getresponse()
            return response.status,json.loads(response.read())
        finally:
            conn.close()

    def test_zip_two_rounds_and_duplicate_set_delete_isolation(self):
        raw=pack()
        options={"set_id":"agent_zip","origin":"agent","dry_run":True}
        self.assertEqual(self.send_zip(raw,options,"d"*64)[0],403)
        status,data=self.send_zip(raw,options)
        self.assertEqual((status,data.get("rounds_imported")),(200,2),data)
        self.assertFalse(self.base.datasets.exists())
        options["dry_run"]=False
        status,data=self.send_zip(raw,options)
        self.assertEqual((status,data.get("rounds_imported")),(200,2),data)
        status,data=self.send_zip(raw,{**options,"dry_run":True})
        self.assertEqual((status,data.get("rounds_repeated")),(200,2),data)
        modified=pack("changed call")
        status,data=self.send_zip(modified,{**options,"dry_run":True})
        self.assertEqual((status,data.get("rounds_quarantined")),(200,2),data)
        self.assertTrue(data["duplicate_keys"])
        self.assertEqual(self.send_zip(modified,{**options,"conflict_mode":"reject"})[0],422)
        self.assertEqual(self.send_zip(raw,{**options,"set_id":"human_zip","origin":"human"})[0],200)
        status,result=self.base.call("DELETE","/api/datasets/sets/agent_zip",origin=self.base.origin)
        self.assertEqual(status,200,result)
        sets=self.base.call("GET","/api/datasets/sets")[1]["sets"]
        self.assertEqual([row["set_id"] for row in sets],["human_zip"])
        self.assertEqual(self.base.library_snapshot(),self.base.before)

    @unittest.skipUnless(os.getenv("BOBBY_TEST_CHROMIUM"),"Set BOBBY_TEST_CHROMIUM.")
    def test_preview_zip_with_conflict_mode_and_nonblocking_name_hint(self):
        from playwright.sync_api import sync_playwright, expect
        with sync_playwright() as driver:
            browser=driver.chromium.launch(executable_path=os.environ["BOBBY_TEST_CHROMIUM"],headless=True)
            page=browser.new_page()
            page.goto(self.base.origin+"/#bobby_token="+support.TOKEN)
            page.locator("#tools-open").click()
            page.locator("#tool-card-studio").click()
            page.locator("#studio-import-open").click()
            page.locator("#studio-import-set").fill("HUMAN_Mirage")
            expect(page.locator("#studio-import-origin-hint")).to_contain_text("HUMAN")
            page.locator("#studio-import-file").set_input_files({"name":"rounds.zip","mimeType":"application/zip","buffer":pack()})
            preview=page.locator("#studio-import-preview")
            preview.click()
            expect(page.locator("#studio-import-counts")).to_contain_text("Rounds to import: 2")
            commit=page.locator("#studio-import-commit")
            expect(commit).to_be_enabled()
            mode=page.locator("#studio-import-conflict")
            mode.select_option("replace_set_rounds")
            expect(commit).to_be_disabled()
            preview.click()
            expect(commit).to_be_enabled()
            commit.click()
            expect(page.locator("#studio-import-counts")).to_contain_text("Rounds imported: 2")
            browser.close()
