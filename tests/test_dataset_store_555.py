"""5.5.5 additive migration, evidence normalization and exact Studio set review."""
import copy
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from bobby.dataset_store import APP_ID,SCHEMA,DatasetError,DatasetStore
from bobby.scout_studio import _plant_alive_counts
from bobby.scout_studio_evidence import evidence_flags


SHA,OTHER = "f"*64,"e"*64


def sample_payload():
    return {
        "demo":"Demo-1","demo_sha256":SHA,"map_name":"de_mirage","round_number":1,
        "evidence":{"plant":{"status":"observed","tick":120,"alive_counts":{"CT":1,"T":4}},
                    "zone_timings":[{"side":"CT","macro_lane":"Mid"}]},
        "annotations":[{"side":"CT","tick":120,"players":["Player-1"],"custom_tags":["Anchor","Other"],
                        "player_states":{"status":"partial","players":[{"player":"Player-1","health":None}]}},
                       {"side":"T","tick":130,"beat":"post_plant","exclusions":["mop_up_no_setup"]}],
        "round_verdict":{"CT":{"primary_tactic":"standard","summary_note":"2 B, 1 Window, 2 A — preserved."}},
    }


class EvidenceFlagsTests(unittest.TestCase):
    def test_mop_up_symmetry_counts_and_unknown(self):
        def observed(ct,t):
            return evidence_flags({"plant":{"status":"observed","tick":2,"alive_counts":{"CT":ct,"T":t}}})
        for a,b in ((0,4),(1,5),(4,1),(5,0)):
            self.assertIs(observed(a,b)["is_mop_up_at_plant"],True)
        self.assertIs(observed(2,5)["is_mop_up_at_plant"],False)
        self.assertIs(observed(1,3)["is_mop_up_at_plant"],False)
        self.assertIsNone(observed(1,None)["is_mop_up_at_plant"])
        self.assertIsNone(observed(True,5)["is_mop_up_at_plant"])
        self.assertIsNone(evidence_flags({"plant":{"tick":6,"status":"unknown",
                                                   "alive_counts":{"CT":1,"T":5}}})["is_mop_up_at_plant"])
        self.assertIsNone(evidence_flags({"plant":{"tick":6,"status":"observed"}})["is_mop_up_at_plant"])
        self.assertIs(evidence_flags({"zone_timings":[{"side":"T"}]},zones_attested=False)["has_zone_timings"],False)
        self.assertEqual(evidence_flags({})["player_states_status"],"unknown")

    def test_complete_exact_roster_only(self):
        roster=[{"id":f"id{i}","side":"CT" if i<=5 else "T"} for i in range(1,11)]
        states={p["id"]:{"side":p["side"],"is_alive":idx in (1,6,7,8,9)}
                for idx,p in enumerate(roster,1)}
        raw={"player_states":{"samples":{"720":states}}}
        self.assertEqual(_plant_alive_counts(raw,{"roster":roster},720),{"CT":1,"T":4})
        self.assertIsNone(_plant_alive_counts(raw,{"roster":roster},721))
        states["id9"]["is_alive"]=None
        self.assertIsNone(_plant_alive_counts(raw,{"roster":roster},720))


class Dataset555Tests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.path=self.root/"datasets.sqlite3"
        self.library=self.root/"library.sqlite3"
        self.store=DatasetStore(self.path,library_path=self.library)
        with sqlite3.connect(self.library) as c:
            c.executescript("CREATE TABLE fixture(unchanged TEXT);INSERT INTO fixture VALUES('untouched');")

    def test_warn_on_pack_scoped_not_lurk_and_keep_exact_partial_nulls(self):
        row=sample_payload()
        row["annotations"].append({"side":"T","tick":126,"labels":["execute"],"exclusions":["not_lurk"],
                                   "players":["P6","Player-7","Player-8","Player-9"]})
        dry=self.store.import_json(row,"trial","agent",dry_run=True)
        self.assertFalse(self.path.exists())
        self.assertEqual(dry["unknown_tags"],[])
        self.assertEqual(dry["validation_warnings"][0]["code"],"not_lurk_pack_scope")
        self.store.import_json(row,"trial","agent")
        out=self.store.export_pack(None,"trial")
        self.assertNotIn("codebook",out)
        self.assertEqual(out["provenance"]["rubric"],"rubrics/training_pack_v2_codebook.json")
        self.assertIn("Other",out["custom_tag_extension"]["tags"])
        item=out["rounds"][0]
        self.assertEqual(item["annotations"][0]["labels"],["anchor"])
        self.assertEqual(item["annotations"][0]["custom_tags"],["Other"])
        self.assertEqual(item["annotations"][0]["player_states"],
                         {"status":"partial","missing_fields":["health"],"players":[{"player":"Player-1"}]})
        archival=self.store.export_pack(None,"trial",profile="archive")
        self.assertEqual(archival["rounds"][0]["annotations"][0]["player_states"],
                         row["annotations"][0]["player_states"])
        self.assertIn("isolated player",item["annotations"][1]["scope_note"])
        self.assertEqual(item["annotations"][2]["exclusions"],["mop_up_no_setup"])
        self.assertEqual(item["round_verdict"],row["round_verdict"])
        self.assertEqual(item["evidence_flags"],dict(is_mop_up_at_plant=True,has_zone_timings=True,
                                                    player_states_status="partial"))
        cache=copy.deepcopy(row)
        cache["demo_sha256"],cache["map_name"]=OTHER,"de_cache"
        self.store.import_json(cache,"cache","corrected")
        self.assertIs(self.store.round_overlay(OTHER,1,"cache")["evidence_flags"]["has_zone_timings"],False)

    def test_exact_set_selection_diffs_and_non_destructive_delete(self):
        before=self.library.read_bytes()
        human=sample_payload()
        agent=copy.deepcopy(human)
        corrected=copy.deepcopy(human)
        agent["round_verdict"]["CT"]["primary_tactic"]="stack_a"
        corrected["round_verdict"]["CT"]["primary_tactic"]="play_retake"
        self.store.import_json(human,"human","human")
        self.store.import_json(agent,"agent","agent")
        self.store.import_json(corrected,"corrected","corrected")
        self.assertFalse(self.store.round_overlay(OTHER,1,"agent")["has_round"])
        self.assertTrue(self.store.round_overlay(SHA,1,"human")["has_round"])
        self.assertEqual(self.store.round_overlay(SHA,1,"corrected")["round_verdict"]["CT"]["primary_tactic"],"play_retake")
        verdict=self.store.round_overlay(SHA,1,"agent")
        self.assertEqual(verdict["human_match_count"],1)
        self.assertEqual(verdict["verdict_diffs"],{"CT":{"human":"standard","agent":"stack_a"}})
        self.store.import_json(human,"more-human","human")
        v=self.store.round_overlay(SHA,1,"agent")
        self.assertEqual((v["human_match_count"],v["verdict_diffs"]),(2,{}))
        self.assertEqual(self.store.round_overlay(SHA,1,"agent","human")["verdict_diffs"],verdict["verdict_diffs"])
        with self.assertRaisesRegex(DatasetError,"human comparison"):
            self.store.round_overlay(SHA,1,"agent","corrected")
        self.store.delete_set("agent")
        self.assertEqual(self.store.round_overlay(SHA,1,"human")["round_verdict"],human["round_verdict"])
        self.assertEqual(self.library.read_bytes(),before)

    def test_migration_preserves_legacy_bytes_and_additive_metadata(self):
        # Same v0 tables created by 5.5.4, with no flags or scope-note columns.
        predecessor=(SCHEMA.replace(",\n    evidence_flags_json TEXT","")
                     .replace(", scope_note TEXT, replay_mode TEXT, source_origin TEXT, run_id TEXT","")
                     .replace("    source_origin TEXT, run_id TEXT, import_fingerprint TEXT, conflict_reason TEXT,\n","")
                     .replace("    quarantine_dismissed INTEGER NOT NULL DEFAULT 0 CHECK(quarantine_dismissed IN (0,1)),\n","")
                     .replace("PRIMARY KEY(set_id,demo_sha256,round_number,replay_mode),",
                              "PRIMARY KEY(set_id,demo_sha256,round_number),")
                     .replace("    replay_mode TEXT NOT NULL,\n    PRIMARY KEY(set_id,demo_sha256,round_number,side,replay_mode)",
                              "    PRIMARY KEY(set_id,demo_sha256,round_number,side)"))
        legacy_payload=sample_payload()
        with sqlite3.connect(self.path) as c:
            c.executescript(predecessor+f"\nPRAGMA application_id={APP_ID};")
            c.execute("INSERT INTO demos VALUES(?,?,?,?,?,?,?)",(SHA,"Demo-1",None,"de_mirage",None,None,"then"))
            c.execute("INSERT INTO rounds VALUES(?,?,?,?,?,?,?,?)",
                      (SHA,1,"pistols",64,100,200,json.dumps(legacy_payload["evidence"]),None))
            c.execute("INSERT INTO annotation_sets VALUES(?,?,?,?,?)",("base","base","human",None,"then"))
            c.execute("INSERT INTO annotation_set_rounds VALUES(?,?,?,?)",("base",SHA,1,"pistols"))
            c.execute("INSERT INTO dataset_splits VALUES(?,?,?,?)",(SHA,1,"golden_eval",1))
            c.execute("INSERT INTO round_verdicts VALUES(?,?,?,?,?,?)",
                      ("base",SHA,1,"CT","Anchor","2 B, 1 Window, 2 A"))
            c.execute("""INSERT INTO annotations(set_id,demo_sha256,round_number,side,tick,players_json,labels_json,
                         exclusions_json,custom_tags_json,player_states_json) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                      ("base",SHA,1,"CT",120,'["Player-1"]',"[]","[]",'["Anchor"]',
                       json.dumps(legacy_payload["annotations"][0]["player_states"])))
        old=self.path.read_bytes()
        projected=self.store.round_overlay(SHA,1,"base")
        self.assertEqual(projected["annotations"][0]["labels"],["anchor"])
        self.assertEqual(projected["round_verdict"]["CT"]["primary_tactic"],"anchor")
        self.assertEqual(self.path.read_bytes(),old)
        self.store.init_db()
        with sqlite3.connect(self.path) as c:
            self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0],4)
            self.assertEqual(c.execute("SELECT split,locked_by_human FROM dataset_splits").fetchone(),("golden_eval",1))
            self.assertEqual(c.execute("SELECT custom_tags_json FROM annotations").fetchone()[0],'["Anchor"]')
            self.assertIs(json.loads(c.execute("SELECT evidence_flags_json FROM rounds").fetchone()[0])
                          ["is_mop_up_at_plant"],True)
        self.assertEqual(self.store.round_overlay(SHA,1,"base"),projected)
