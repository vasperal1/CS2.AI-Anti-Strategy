"""Quarantine dismissal, set diagnostics, and clean filtered export."""
from copy import deepcopy
import os
import sqlite3
import unittest

import test_dataset_api_ui as support


class DatasetRepairRoutes(unittest.TestCase):
    def setUp(self):
        self.base=support.DatasetHttpTests()
        self.addCleanup(self.base.doCleanups)
        self.base.setUp()

    def request(self,method,route,body=None,*,authorized=True):
        return self.base.call(method,"/api/datasets/"+route,body,origin=self.base.origin,
                              token=support.TOKEN if authorized else None)

    def seed(self):
        rounds=[]
        for number in range(1,7):
            r=deepcopy(support.ROUND)
            r["round_number"]=number
            r["source_origin"]="human_verified" if number<6 else "human_review"
            template=r["annotations"][0]
            r["annotations"]=[{**template,"tick":640+i,"note":f"Note {number}.{i}",
                               "strokes":[{"points":[[.25,.35],[.5,.6]]}]} for i in range(4 if number==6 else 3)]
            rounds.append(r)
        args=dict(set_id="human_5.5.5",origin="human",dry_run=False)
        code,result=self.request("POST","import",{**args,"payload":rounds})
        self.assertEqual(code,200,result)
        agent=deepcopy(support.ROUND)
        agent["source_origin"]="codex_agent"
        self.assertEqual(self.request("POST","import",dict(set_id="agent",origin="agent",dry_run=False,payload=agent))[0],200)
        agent["annotations"][0]["note"]="conflicts with agent"
        self.assertEqual(self.request("POST","import",dict(set_id="agent",origin="agent",dry_run=False,payload=agent))[0],200)

    def test_filtered_clean_export_and_non_destructive_markers(self):
        self.seed()
        self.assertEqual(self.request("GET","inspect-set?set_id=human_5.5.5",authorized=False)[0],403)
        self.assertEqual(self.request("GET","inspect-set?set_id=human_5.5.5&set_id=agent")[0],400)
        status,result=self.request("GET","inspect-set?set_id=human_5.5.5")
        self.assertEqual(status,200,result)
        self.assertEqual(result["counts"],{"demos":1,"rounds":6,"round_verdicts":6,"annotations":19,"dataset_splits":6})
        self.assertEqual(result["usable_rounds"],6)
        stat,agent_before=self.request("GET","inspect-set?set_id=agent")
        self.assertEqual(stat,200,agent_before)
        cleared=self.request("POST","clear-quarantine",{"confirm":"CLEAR_QUARANTINE","set_id":"agent"})
        self.assertEqual(cleared[0],200,cleared)
        self.assertEqual([cleared[1][f"{name}_cleared"] for name in ("markers","rounds","annotations","verdicts")],[1,0,0,0])
        stat,agent_after=self.request("GET","inspect-set?set_id=agent")
        self.assertEqual(stat,200,agent_after)
        self.assertEqual(agent_after["counts"],agent_before["counts"])
        self.assertEqual(agent_after["usable_rounds"],agent_before["usable_rounds"])
        self.assertEqual(agent_after["quarantine"]["total"],agent_before["quarantine"]["total"])
        self.assertEqual(agent_after["quarantine"]["active"],0)
        status,export=self.request("GET","export?set_id=human_5.5.5&split=unassigned&source_origin=HUMAN_VERIFIED")
        self.assertEqual(status,200,export)
        self.assertEqual([r["round_number"] for r in export["rounds"]],[1,2,3,4,5])
        self.assertTrue(all("strokes" not in row for r in export["rounds"] for row in r["annotations"]))
        self.assertEqual(self.base.library_snapshot(),self.base.before)

    def test_alias_only_human_pack_kept_and_empty_set_deleted_separately(self):
        rounds=[]
        for number in range(1,7):
            row=deepcopy(support.ROUND)
            row.pop("demo_sha256")
            row["round_number"]=number
            template=row["annotations"][0]
            row["annotations"]=[{**template,"tick":template["tick"]+i,"note":f"Note {number}.{i}"}
                                  for i in range(4 if number==6 else 3)]
            rounds.append(row)
        args=dict(set_id="human_5.5.5",origin="human",dry_run=True,payload=rounds)
        status,preview=self.request("POST","import",args)
        self.assertEqual(status,200,preview)
        self.assertEqual(preview["identity_quarantined_rounds"],6)
        self.assertTrue(any(w.get("code")=="anonymized_demo_unlinked" for w in preview["validation_warnings"]))
        self.assertEqual(self.request("POST","import",{**args,"dry_run":False})[0],200)
        with sqlite3.connect(self.base.datasets) as conn:
            conn.execute("INSERT INTO annotation_sets (set_id,name,origin,created_at) VALUES ('human','human','human','2026-12-20')")
        self.assertEqual(self.request("DELETE","sets/human")[0],200)
        status,before=self.request("GET","inspect-set?set_id=human_5.5.5")
        self.assertEqual(status,200,before)
        self.assertEqual([before["counts"][k] for k in ("rounds","annotations","round_verdicts")],[6,19,6])
        status,summary=self.request("GET","sets")
        self.assertEqual(status,200,summary)
        row,=summary["sets"]
        self.assertEqual((row["set_id"],row["duplicate_quarantine_count"],row["unresolved_identity_count"]),("human_5.5.5",0,6))
        status,cleared=self.request("POST","clear-quarantine",{"confirm":"CLEAR_QUARANTINE"})
        self.assertEqual((status,cleared.get("markers_cleared")),(200,0),cleared)
        self.assertEqual(self.request("GET","inspect-set?set_id=human_5.5.5"),(200,before))
        self.assertEqual(self.base.library_snapshot(),self.base.before)

    @unittest.skipUnless(os.getenv("BOBBY_TEST_CHROMIUM"),"Set BOBBY_TEST_CHROMIUM for Chromium checks.")
    def test_training_settings_inspect_and_clear_without_deleting(self):
        from playwright.sync_api import sync_playwright, expect
        self.seed()
        alias=deepcopy(support.ROUND)
        alias.pop("demo_sha256")
        self.assertEqual(self.request("POST","import",dict(set_id="human_alias",origin="human",dry_run=False,payload=alias))[0],200)
        with sync_playwright() as driver:
            browser=driver.chromium.launch(executable_path=os.environ["BOBBY_TEST_CHROMIUM"],headless=True)
            page=browser.new_page()
            page.goto(self.base.origin+"/#bobby_token="+support.TOKEN)
            page.locator("#settings-open").click()
            page.locator("#settings-training-tab").click()
            human=page.locator("#settings-training-sets tr").filter(has_text="human_5.5.5")
            expect(human.locator("td").nth(1)).to_have_text("6 total · 6 linked")
            expect(human.locator("td").nth(3)).to_have_text("0")
            unlinked=page.locator("#settings-training-sets tr").filter(has_text="human_alias")
            expect(unlinked.locator("td").nth(1)).to_have_text("1 total · 0 linked")
            expect(unlinked.locator("td").nth(3)).to_have_text("0")
            expect(unlinked.locator("td").nth(4)).to_have_text("1")
            human.get_by_role("button",name="Inspect set human_5.5.5").click()
            expect(page.locator("#settings-training-inspect-data")).to_contain_text('"annotations": 19')
            page.once("dialog",lambda d:d.accept())
            page.locator("#settings-training-clear").click()
            expect(page.locator("#settings-training-status")).to_contain_text("Unlinked rounds were not changed")
            expect(human.locator("td").nth(1)).to_have_text("6 total · 6 linked")
            expect(unlinked.locator("td").nth(4)).to_have_text("1")
            browser.close()
