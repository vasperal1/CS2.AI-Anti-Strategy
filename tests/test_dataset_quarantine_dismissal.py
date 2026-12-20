"""Clear Quarantine dismisses markers and never clears training labels."""
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from bobby.dataset_store import DatasetStore
from test_dataset_store import SHA, OTHER, fixture


class QuarantineDismissal(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.path=self.root/"datasets.sqlite3"
        self.library=self.root/"library.sqlite3"
        with sqlite3.connect(self.library) as c: c.execute("CREATE TABLE unaffected(x)")
        self.before=self.library.read_bytes()
        self.store=DatasetStore(self.path,library_path=self.library)

    def test_reimport_after_dismiss_preserves_exact_set_ids(self):
        packs=[]
        for n in (1,13,2,3,4,5):
            item=fixture(n=n)
            del item["demo_sha256"]
            packs.append(item)
        imported=self.store.import_json(packs,"human","human")
        self.assertEqual((imported["rounds_imported"],imported["rounds_quarantined"],
                          imported["identity_quarantined_rounds"]),(6,0,6))
        self.assertEqual(len(imported["validation_warnings"]),6)
        self.assertIn("demo_sha256",imported["validation_warnings"][0]["scope_note"])
        self.assertIn("filename_prefix",imported["validation_warnings"][0]["scope_note"])
        before=self.store.inspect_set("human")
        self.assertEqual(before["counts"],dict(demos=6,rounds=6,round_verdicts=6,annotations=6,dataset_splits=6))
        self.assertEqual(before["quarantine"]["active"],6)
        self.assertEqual(self.store.clear_quarantine()["markers_cleared"],0)
        self.assertEqual(self.store.clear_quarantine()["markers_cleared"],0)
        summary=self.store.import_json(packs,"human","human")
        self.assertEqual(summary["rounds_repeated"],6)
        self.store.import_json(packs,"human_5.5.5","human")
        after=self.store.inspect_set("human")
        self.assertEqual(after["counts"],before["counts"])
        self.assertEqual(after["quarantine"]["active"],6)
        self.assertEqual(after["quarantine"]["dismissed"],0)
        self.assertEqual(after["quarantine"]["unresolved_identity_count"],6)
        self.assertEqual(after["quarantine"]["duplicate_quarantine_count"],0)
        self.assertEqual(after["quarantine"]["alias_conflicts"],0)
        self.assertEqual(after["usable_rounds"],0)
        self.assertEqual(self.store.inspect_set("human_5.5.5")["counts"],before["counts"])
        self.assertEqual(self.store.export_pack(None,"human")["rounds"],[])
        archive=self.store.export_pack(None,"human","quarantine","archive")["rounds"]
        self.assertEqual(len(archive),6)
        self.assertFalse(any(row["quarantine_dismissed"] for row in archive))
        self.assertEqual(self.store.clear_quarantine("human",conflict_reason="unresolved_identity")["markers_cleared"],6)
        self.assertEqual(self.store.inspect_set("human")["counts"],before["counts"])
        self.assertEqual(self.store.inspect_set("human")["quarantine"]["unresolved_identity_count"],6)
        # An empty test set can be deleted without deleting the sibling import.
        self.store.import_json(fixture(OTHER),"empty-test","human")
        self.store.delete_demo(OTHER)
        self.assertEqual(self.store.inspect_set("empty-test")["counts"]["rounds"],0)
        self.assertTrue(self.store.delete_set("empty-test"))
        self.assertEqual(self.store.inspect_set("human_5.5.5")["counts"],before["counts"])
        self.assertEqual(self.library.read_bytes(),self.before)

    def test_exact_filter_and_counts_for_usable_and_conflicted(self):
        rows=[{**fixture(n=1),"source_origin":" Agent_GPT "},
              {**fixture(n=13),"source_origin":"reviewer"}]
        rows[0]["annotations"][0]["player_states"]={"strokes":[{"secret":True}],"status":"partial"}
        self.store.import_json(rows,"agent","agent")
        self.store.import_json({**fixture(n=1),"source_origin":"new-gpt","run_id":"changed"},"agent","agent")
        self.store.set_split(SHA,1,"golden_eval")
        self.store.set_split(SHA,13,"golden_eval")
        self.store.import_json({**fixture(OTHER,n=1),"source_origin":"Agent_GPT"},"human","human")
        lists={row["set_id"]:row for row in self.store.list_sets()}
        self.assertEqual((lists["agent"]["usable_rounds"],lists["agent"]["duplicate_quarantine_count"],
                          lists["agent"]["unresolved_identity_count"]),(2,1,0))
        got=self.store.export_pack(None,"agent","golden_eval",source_origin="aGent_gpt")["rounds"]
        self.assertEqual([r["round_number"] for r in got],[1])
        self.assertNotIn('"strokes"',json.dumps(got))
        self.assertEqual(self.store.export_pack(None,"agent","train_fewshot",source_origin="agent_gpt")["rounds"],[])
        self.assertEqual(len(self.store.export_pack(None,"human",source_origin="agent_gpt")["rounds"]),1)
        self.assertEqual(self.store.clear_quarantine("agent")["markers_cleared"],1)
        after=self.store.inspect_set("agent")
        self.assertEqual(after["quarantine"]["reasons"],{"duplicate_set_round":1})
        self.assertEqual(after["quarantine"]["dismissed"],1)
        self.assertEqual(after["quarantine"]["duplicate_quarantine_count"],0)
        self.assertEqual(after["quarantine"]["dismissed_duplicate_quarantine_count"],1)
        self.assertEqual(after["counts"]["round_verdicts"],3)
        self.assertEqual(self.library.read_bytes(),self.before)
