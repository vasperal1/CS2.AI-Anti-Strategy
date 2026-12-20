import copy
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

import tempfile
import unittest

from bobby.dataset_store import DatasetError, DatasetStore, FORMAT, _roster_key


SHA, OTHER = "a"*64, "b"*64


def fixture(sha=SHA, n=1):
    return {
        "demo": "Demo-1", "demo_sha256": sha, "map_name": "de_mirage", "round_number": n,
        "roster": [{"player":f"Player-{k}", "side":"CT" if k <= 5 else "T","number":k}
                   for k in range(1,11)],
        "evidence": {"tick_rate":64, "freeze_end_tick":100,"round_end_tick":500,
                     "first_contact":{"tick":120},"full_debug_example":[1,2,3]},
        "annotations": [{"tick":120,"side":"T","labels":["a_split"],"exclusions":["not_lurk"],
                         "players":["Player-6"],"strokes":[{"points":[[12,16]]}],
                         "player_states":{"players":[{"player":"Player-6","has_c4":False}]}}],
        "round_verdict":{"T":{"primary_tactic":"a_split"}},
    }


def count(store, sql):
    with sqlite3.connect(store.path) as c:
        return c.execute(sql).fetchone()[0]


class DatasetStoreTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp_path = Path(temp.name)

    def test_dry_run_validate_transaction_and_leave_library(self):
        tmp_path = self.tmp_path
        db = DatasetStore(tmp_path/"datasets.sqlite3",library_path=tmp_path/"library.sqlite3")
        with sqlite3.connect(db.library_path) as c:
            c.execute("CREATE TABLE preserve(x)"); c.execute("INSERT INTO preserve VALUES(3)")
        before = db.library_path.read_bytes()
        payload = fixture()
        payload["annotations"][0]["labels"] += ["mystery"]
        r = db.import_json(payload,"human1","human",dry_run=True)
        assert r["unknown_tags"] == ["mystery"] and r["annotations_written"] == 1
        assert not db.path.exists() and db.list_sets()==[]
        db.import_json(payload, "human1", "human")
        db.import_json(payload, "human1", "human")
        assert db.list_sets()[0]["annotation_count"] == 1 and count(db,"SELECT count(*) FROM rounds")==1
        with self.assertRaisesRegex(DatasetError,"different origin"):
            db.import_json(payload,"human1","agent")
        with self.assertRaisesRegex(DatasetError,"duplicate"):
            db.import_json([payload,payload],"invalid","agent",conflict_mode="reject")
        assert [s["set_id"] for s in db.list_sets()]==["human1"]
        assert db.library_path.read_bytes()==before
        assert count(db,"PRAGMA journal_mode")=="wal"
        with self.assertRaisesRegex(DatasetError,"either SQLite"):
            db.export_pack(db.library_path.with_name("library.sqlite3-wal"),"human1")
        with self.assertRaisesRegex(DatasetError,"separate"):
            DatasetStore(db.library_path)
        with self.assertRaisesRegex(DatasetError,"not a CS2.AI"):
            db2 = tmp_path/"unrelated.sqlite3"
            with sqlite3.connect(db2) as c:
                c.execute("CREATE TABLE foreign_schema(x)")
            DatasetStore(db2).init_db()


    def test_prefix_ambiguity_and_isolated_quarantine(self):
        tmp_path = self.tmp_path
        db = DatasetStore(tmp_path/"datasets.sqlite3",library_path=tmp_path/"library.sqlite3")
        with sqlite3.connect(db.library_path) as c:
            c.executescript("""CREATE TABLE demos(demo_sha256 TEXT,map_name TEXT);
                               CREATE TABLE demo_files(filename TEXT,current_sha256 TEXT,last_analyzed_sha256 TEXT);""")
            c.executemany("INSERT INTO demos VALUES(?,?)",[(SHA,"de_mirage"),(OTHER,"de_mirage")])
            c.execute("INSERT INTO demo_files VALUES(?,?,NULL)",("1-ABCDEF-different.dem", SHA))
        row = fixture()
        del row["demo_sha256"]
        row["filename_prefix"]="1-abcdef"
        report=db.import_json(row,"verified","human")
        assert report["quarantined_rounds"]==[]
        assert db.export_pack(None,"verified",profile="archive")["rounds"][0]["demo_sha256"]==SHA
        with sqlite3.connect(db.library_path) as c:
            c.execute("INSERT INTO demo_files VALUES(?,?,NULL)",("1-abcdef-dup.dem",OTHER))
        first=db.import_json(row,"bad1","agent")
        second=db.import_json(row,"bad2","agent")
        assert first["alias_conflicts"][0]["reason"] == "ambiguous_identity"
        assert first["quarantined_rounds"][0]["demo_sha256"] != second["quarantined_rounds"][0]["demo_sha256"]
        assert db.export_pack(None,"bad1")["rounds"]==[]
        assert len(db.export_pack(None,"bad1",split="quarantine")["rounds"])==1
        missing = {k:v for k,v in row.items() if k!="filename_prefix"}
        assert db.import_json(missing,"aliases_alone","agent")["quarantined_rounds"][0]["reason"]=="unresolved_identity"
        wrong_map = {**fixture(), "map_name":"de_ancient"}
        assert db.import_json(wrong_map,"wrong_map","agent")["alias_conflicts"][0]["reason"]=="digest_map_conflict"


    def test_fingerprint_priority_and_bad_aliases(self):
        tmp_path = self.tmp_path
        db = DatasetStore(tmp_path/"datasets.sqlite3")
        known = fixture()
        known["roster"] = [{"player_id":str(i), "side":"CT" if i<=5 else "T"} for i in range(1,11)]
        db.import_json(known,"reference","human")
        test = fixture()
        del test["demo_sha256"]
        test["roster_fingerprint"]=_roster_key(known["roster"],("player_id",))
        assert not db.import_json(test,"resolved","agent")["quarantined_rounds"]
        test["roster"][1]["player"]="Player-1"
        assert db.import_json(test,"bad_alias","agent")["alias_conflicts"][0]["reason"]=="invalid_player_aliases"
        one,two=fixture(),fixture(OTHER,13)
        assert len(db.import_json([one,two],"alias-conflict","agent")["alias_conflicts"])==2


    def test_cascade_reimport_split_protection_and_profiles(self):
        tmp_path = self.tmp_path
        db = DatasetStore(tmp_path/"datasets.sqlite3")
        one,two=fixture(),fixture(OTHER,13)
        two["demo"]="Demo-2"
        one["annotations"][0]["custom_tags"]=["Anchor","custom_read"]
        db.import_json({"format":FORMAT,"rounds":[one,two]},"human","human")
        agent = copy.deepcopy(one)
        agent["evidence"]["freeze_end_tick"]=140
        db.import_json(agent,"model","agent")
        db.set_split(SHA,1,"golden_eval",locked_by_human=True)
        db.import_json(one,"human","human")
        with self.assertRaisesRegex(DatasetError,"locked"):
            db.set_split(SHA,1,"quarantine")
        with self.assertRaisesRegex(DatasetError,"Overlapping"):
            db.export_pack(None)
        prompt = db.export_pack(tmp_path/"prompt.json","human","golden_eval")
        archive = db.export_pack(tmp_path/"archive.json","human","golden_eval",profile="archive")
        assert prompt["format"]==FORMAT and "codebook" not in prompt
        assert prompt["provenance"]["rubric"]=="rubrics/training_pack_v2_codebook.json"
        assert "custom_read" in prompt["custom_tag_extension"]["tags"]
        assert len(prompt["rounds"])==1
        p,a = prompt["rounds"][0],archive["rounds"][0]
        assert a["demo_sha256"]==SHA and "demo_sha256" not in p
        assert a["evidence"]["freeze_end_tick"] == 100
        assert "full_debug_example" not in p["evidence"] and a["evidence"]["full_debug_example"]==[1,2,3]
        assert p["annotations"][0]["stroke_count"]==1 and "strokes" not in p["annotations"][0]
        assert a["annotations"][0]["player_states"]==one["annotations"][0]["player_states"]
        assert db.delete_set("model") and [s["annotation_count"] for s in db.list_sets()]==[2]
        assert db.delete_demo(SHA) and db.list_sets()[0]["annotation_count"]==1
        assert count(db,"SELECT count(*) FROM dataset_splits")==1
        assert count(db,"SELECT count(*) FROM round_verdicts")==1
        assert count(db,"SELECT count(*) FROM rounds")==1


    def test_eval_uses_verified_identity_and_human_sides(self):
        tmp_path = self.tmp_path
        db=DatasetStore(tmp_path/"datasets.sqlite3")
        human=fixture()
        human["annotations"] += [
            {"side":"CT","players":["Player-2"],"custom_tags":["Anchor"]},
            {"side":"T","players":["Player-7"],"labels":["lurk"]},
        ]
        db.import_json(human,"human","human")
        model=fixture()
        model["annotations"] = [
            {"side":"T","players":["P6","P7","Player-11"],"labels":["lurk"]},
            {"side":"T","players":["Player-6"],"labels":["lurk"]},
        ]
        db.import_json(model,"agent","agent")
        r=db.eval_sets("human","agent")
        assert r["rounds_compared"]==1 and r["primary_tactic_accuracy"]==1
        assert r["false_lurk_count"]==1 and r["false_lurk_rate"]==0.5
        assert r["missing_anchor_count"]==1 and r["human_anchor_count"]==1
        human["annotations"]=[{"side":"CT","players":["Player-2"],"custom_tags":["Anchor"]}]
        human["round_verdict"]={}
        db.import_json(human,"ct-only","human")
        r=db.eval_sets("ct-only","agent")
        assert r["rounds_compared"]==1 and r["primary_tactic_accuracy"] is None
        assert r["false_lurk_count"]==0 and r["agent_lurk_count"]==0
        ahead=fixture()
        del ahead["demo_sha256"]
        db.import_json(ahead,"unmatched","agent")
        assert db.eval_sets("human","unmatched")["rounds_compared"]==0


    def test_cli_smoke(self):
        tmp_path = self.tmp_path
        path=tmp_path/"round.json"
        path.write_text(json.dumps(fixture()),encoding="utf-8")
        base=[sys.executable,"-m","bobby.dataset_store","--db",str(tmp_path/"data.sqlite3")]
        def run(*args):
            return json.loads(subprocess.check_output([*base,*map(str,args)],text=True))
        assert run("import",path,"--set","human","--origin","human")["rounds_processed"]==1
        assert run("import",path,"--set","agent","--origin","agent")["rounds_processed"]==1
        assert run("eval","--human","human","--agent","agent")["primary_tactic_accuracy"]==1.0
        assert run("set-split",SHA,1,"train_fewshot","--lock")["locked_by_human"] is True
        assert run("export",tmp_path/"out.json","--set","human","--profile","prompt","--split","train_fewshot")["rounds_exported"]==1
        assert run("delete-set","agent")["deleted"]
        assert [r["set_id"] for r in run("list-sets")]==["human"]
        assert run("delete-demo",SHA)["deleted"]
        assert run("list-sets")[0]["round_count"]==0

    def test_cli_rejects_duplicate_keys_before_creating_database(self):
        infile = self.tmp_path/"duplicate.json"
        infile.write_text('{"round_number":1,"round_number":13}',encoding="utf-8")
        dst = self.tmp_path/"data.sqlite3"
        p = subprocess.run([sys.executable,"-m","bobby.dataset_store","--db",str(dst),
                            "import",str(infile),"--set","invalid","--origin","agent"],
                           capture_output=True,text=True)
        assert p.returncode==2 and "duplicate keys" in p.stderr
        assert not dst.exists()
