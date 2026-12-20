"""Set-specific provenance, repeat handling, ZIP bounds, and mode separation."""
import copy
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
import zipfile

from bobby.dataset_store import DatasetError, DatasetStore
from test_dataset_store import SHA, fixture


def packed(*members):
    out=io.BytesIO()
    with zipfile.ZipFile(out,"w",compression=zipfile.ZIP_DEFLATED) as bundle:
        for name,items in members:
            bundle.writestr(name,json.dumps(items))
    return out.getvalue()


class DuplicatesTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.db=DatasetStore(self.root/"datasets.sqlite3",library_path=self.root/"library.sqlite3")
        self.first={**fixture(),"source_origin":"gpt","run_id":"first"}
        self.second={**fixture(),"source_origin":"gpt","run_id":"second"}
        self.second["round_verdict"]["T"]["primary_tactic"]="a_rush"
        self.second["annotations"][0]["run_id"]="beat-override"

    def test_zip_default_quarantines_only_new_conflict_and_keeps_provenance(self):
        self.db.import_json(self.first,"human","human")
        bundle=packed(("one.json",[self.first]),("nested/two.json",{"rounds":[self.second]}))
        draft=self.db.import_json(bundle,"agent","agent",dry_run=True)
        actual=self.db.import_json(bundle,"agent","agent")
        self.assertEqual((actual["rounds_imported"],actual["rounds_quarantined"]),(1,1))
        self.assertEqual({**draft,"dry_run":False},actual)
        self.assertEqual(actual["duplicate_keys"][0]["run_id"],"second")
        quarantine=actual["quarantined_rounds"][0]["demo_sha256"]
        again=self.db.import_json(bundle,"agent","agent")
        self.assertEqual(again["quarantined_rounds"][0]["demo_sha256"],quarantine)
        self.assertEqual((again["rounds_imported"],again["rounds_repeated"]),(0,2))
        active=self.db.round_overlay(SHA,1,"agent")
        self.assertEqual(active["run_id"],"first")
        self.assertEqual(active["annotations"][0]["run_id"],"first")
        saved=self.db.export_pack(None,"agent","quarantine","archive")["rounds"]
        self.assertEqual((saved[0]["run_id"],saved[0]["annotations"][0]["run_id"]),("second","beat-override"))
        self.assertEqual(saved[0]["conflict_reason"],"duplicate_set_round")
        self.db.delete_set("agent")
        self.assertEqual(self.db.round_overlay(SHA,1,"human")["run_id"],"first")
        self.assertFalse(self.db.library_path.exists())

    def test_target_replace_last_conflict_wins_and_strict_rolls_back(self):
        self.db.import_json(self.first,"agent","agent")
        self.db.import_json(self.first,"human","human")
        for origin,target in [("human","human"),("agent","human")]:
            with self.assertRaises(DatasetError):
                self.db.import_json(self.second,target,origin,conflict_mode="replace_set_rounds")
        with self.assertRaisesRegex(DatasetError,"duplicate"):
            self.db.import_json([fixture(n=13),self.second],"agent","agent",conflict_mode="reject")
        self.assertFalse(self.db.round_overlay(SHA,13,"agent")["has_round"])
        replacement=self.db.import_json([self.first,self.second],"agent","agent",conflict_mode="replace_set_rounds")
        self.assertEqual(replacement["rounds_imported"],1)
        self.assertEqual(len(replacement["duplicate_keys"]),1)
        self.assertEqual(self.db.round_overlay(SHA,1,"agent")["run_id"],"second")
        self.assertEqual(self.db.round_overlay(SHA,1,"human")["run_id"],"first")

    def test_exact_replay_modes_never_overwrite_or_merge(self):
        regulation=copy.deepcopy(self.second)
        regulation["replay_mode"]="regulation"
        report=self.db.import_json([self.first,regulation],"agent","agent")
        self.assertEqual((report["rounds_imported"],report["rounds_quarantined"]),(2,0))
        self.assertEqual(self.db.round_overlay(SHA,1,"agent",replay_mode="pistols")["run_id"],"first")
        self.assertEqual(self.db.round_overlay(SHA,1,"agent",replay_mode="regulation")["run_id"],"second")
        saved=self.db.export_pack(None,"agent")["rounds"]
        self.assertEqual([(item["replay_mode"],item["run_id"]) for item in saved],
                         [("pistols","first"),("regulation","second")])
        self.db.import_json(regulation,"human","human")
        self.assertEqual(self.db.eval_sets("human","agent")["rounds_compared"],1)

    def test_alias_only_inputs_accepted_without_verified_merge(self):
        row=copy.deepcopy(self.first)
        del row["demo_sha256"]
        result=self.db.import_json(row,"human","human")
        self.assertEqual((result["rounds_imported"],result["rounds_quarantined"],
                          result["identity_quarantined_rounds"]),(1,0,1))
        self.assertEqual(self.db.export_pack(None,"human")["rounds"],[])
        self.assertEqual(len(self.db.export_pack(None,"human",profile="archive")["rounds"]),1)

    def test_unsafe_zip_paths_and_non_json_fail_before_creation(self):
        for name in ["../escape.json","/root.json","C:/unsafe.json","demo.txt"]:
            with self.assertRaises(DatasetError):
                self.db.import_json(packed((name,self.first)),"agent","agent")
        self.assertFalse(self.db.path.exists())
