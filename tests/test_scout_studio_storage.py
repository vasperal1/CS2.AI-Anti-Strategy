"""Tactical Studio SQLite migration, bounded CRUD, and durable annotations."""
import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import zlib

from bobby import scout_storage as sql


class StudioStorage(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix="cs2ai-studio-")
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.path=self.root/"library.sqlite3"
        self.file=self.root/"Saved Match.dem"
        self.raw=b"native fixture only"
        self.file.write_bytes(self.raw)
        self.digest=hashlib.sha256(self.raw).hexdigest()
        self.evidence={"format":1,"evidenceVersion":2,"report":{"rounds":[]},"inputs":{"rounds":{}}}
        self.findings={"format":1,"rounds":[]}
        self.scope={"parser_version":"fixture-p","evidence_version":2,
                    "rules_version":"fixture-r","coverage_key":"pistols"}
        self.strokes=[{"color":"gold","points":[{"x":0.215,"y":0.76},{"x":1,"y":0}]},
                      {"color":"blue","points":[{"x":0,"y":0},{"x":0.77,"y":0.1}]}]

    def sql(self,query,*args):
        c=sqlite3.connect(self.path)
        try:
            with c:
                return c.execute(query,args).fetchall()
        finally:
            c.close()

    def establish_v2(self):
        """Build the old production schema and populate fixture rows without newer helpers."""
        c=sqlite3.connect(self.path)
        try:
            c.execute("PRAGMA foreign_keys=ON")
            with c:
                for statement in (*sql._SCHEMA,*sql._MIGRATION_1_TO_2):
                    c.execute(statement)
                c.execute(f"PRAGMA application_id={sql._APPLICATION_ID}")
                c.execute("PRAGMA user_version=2")
                c.execute("UPDATE library_settings SET active_folder=? WHERE id=1",(str(self.root),))
                c.execute("INSERT INTO demos VALUES (?,?,?)",(self.digest,"de_mirage",11))
                c.execute("INSERT INTO demo_files VALUES (?,?,?,?,?,?,?,?,?,?)",
                          (sql._key(self.file),str(self.file),self.file.name,len(self.raw),
                           self.file.stat().st_mtime_ns,"inode",self.digest,self.digest,12,"present"))
                c.execute("INSERT INTO parsed_evidence VALUES (?,?,?,?,?,?,?,?)",
                          (1,self.digest,self.scope["parser_version"],2,"pistols",
                           "zlib-json-v1",zlib.compress(json.dumps(self.evidence).encode()),13))
                c.execute("INSERT INTO rule_findings VALUES (?,?,?,?,?)",
                          (1,self.scope["rules_version"],"zlib-json-v1",
                           zlib.compress(json.dumps(self.findings).encode()),14))
                c.execute("INSERT INTO replay_state VALUES (?,?,?,?,?)",
                          (self.digest,13,32905,'{"roundNumber":13,"tick":32905}',15))
                c.execute("INSERT INTO review_labels VALUES (?,?,?,?,?,?,?,?)",
                          (self.digest,13,"lurk:T",32905,"Lurker","correct","Reviewed carefully",16))
        finally:
            c.close()

    def loaded(self):
        s=sql.ScoutStorage(self.path)
        meta=self.file.stat()
        s.record_file(self.file,len(self.raw),meta.st_mtime_ns,self.digest)
        eid=s.save_analysis(self.digest,**self.scope,evidence=self.evidence,findings=self.findings,
                            path=self.file,map_name="de_mirage")
        return s,eid

    def save(self,s,**overrides):
        data={"demo_hash":self.digest,"map_name":"de_mirage","round_number":13,"tick":32905,
              "round_time_sec":8.625,"side":"BOTH","labels":["a_split","info_push"],
              "player_id":"76561197960265729","player_name":"nøx 🎯","note":"crossed on contact",
              "strokes":self.strokes}
        return s.save_studio_annotation(**{**data,**overrides})

    def test_v2_to_current_is_additive_and_keeps_exact_legacy_rows(self):
        self.establish_v2()
        tables=("library_settings","demos","demo_files","parsed_evidence","rule_findings",
                "replay_state","review_labels")
        before=[self.sql("SELECT * FROM "+name) for name in tables]
        s=sql.ScoutStorage(self.path)
        self.assertEqual(self.sql("PRAGMA user_version"),[(sql.SCHEMA_VERSION,)])
        self.assertEqual(self.sql("PRAGMA application_id"),[(sql._APPLICATION_ID,)])
        self.assertEqual(before,[self.sql("SELECT * FROM "+name) for name in tables])
        self.assertEqual(s.load_analysis(self.digest,**self.scope)["replay_state"]["tick"],32905)
        self.assertEqual(s.list_review_labels()[0]["note"],"Reviewed carefully")
        self.assertEqual(s.studio_annotation_count(),0)
        self.assertEqual(self.sql("PRAGMA foreign_key_check"),[])
        self.assertEqual(self.file.read_bytes(),self.raw)
        with patch.object(sql,"SCHEMA_VERSION",2), self.assertRaisesRegex(sql.LibraryError,"unsupported database version"):
            sql.ScoutStorage(self.path)
        self.assertEqual(self.sql("PRAGMA user_version"),[(sql.SCHEMA_VERSION,)])

    def test_v3_rows_upgrade_without_rewriting_annotations_or_cached_bytes(self):
        self.establish_v2()
        conn=sqlite3.connect(self.path)
        try:
            with conn:
                for statement in sql._MIGRATION_2_TO_3:
                    conn.execute(statement)
                conn.execute("PRAGMA user_version=3")
                for n,pid,name in ((1,"p01","nøx"),(2,None,None),(3,None,"legacy display only")):
                    conn.execute("""INSERT INTO studio_annotations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                                 (n,self.digest,"de_mirage",13,32905+n,8.625,"T",'["lurker"]',
                                  pid,name,"remember the same original note",'[]',5,"2026-12-19T23:45:00.000Z"))
        finally:
            conn.close()
        old_rows=self.sql("SELECT * FROM studio_annotations ORDER BY id")
        tables=("parsed_evidence","rule_findings","review_labels","replay_state","demos","demo_files")
        preserved=[self.sql("SELECT * FROM "+table) for table in tables]
        s=sql.ScoutStorage(self.path)
        self.assertEqual(self.sql("PRAGMA user_version"),[(sql.SCHEMA_VERSION,)])
        self.assertEqual(self.sql("PRAGMA application_id"),[(sql._APPLICATION_ID,)])
        self.assertEqual([(*r,None,None,"[]","[]") for r in old_rows],
                         self.sql("SELECT * FROM studio_annotations ORDER BY id"))
        self.assertEqual(preserved,[self.sql("SELECT * FROM "+table) for table in tables])
        self.assertEqual([d["players"] for d in s.list_studio_annotations(self.digest,13)],
                         [[{"player_id":"p01","player_name":"nøx"}],[],
                          [{"player_id":None,"player_name":"legacy display only"}]])
        with patch.object(sql,"SCHEMA_VERSION",3), self.assertRaisesRegex(sql.LibraryError,"unsupported database version"):
            sql.ScoutStorage(self.path)
        self.assertEqual(self.sql("PRAGMA user_version"),[(sql.SCHEMA_VERSION,)])

    def test_pick_multiple_edit_and_explicitly_clear_through_restart(self):
        s,eid=self.loaded()
        players=[{"player_id":"101","player_name":"First 🧭"},
                 {"player_id":"102","player_name":"Second"},
                 {"player_id":"103","player_name":None}]
        saved=self.save(s,players=players,evidence_id=eid)
        self.assertEqual(saved["players"],players)
        self.assertEqual((saved["player_id"],saved["player_name"]),("101","First 🧭"))
        self.assertEqual(json.loads(self.sql("SELECT players_json FROM studio_annotations")[0][0]),players)
        reopened=sql.ScoutStorage(self.path)
        self.assertEqual(reopened.get_studio_annotation(saved["id"])["players"],players)
        # Absent collection means legacy singular; explicit [] wins even with default old fields supplied.
        self.assertEqual(self.save(reopened,evidence_id=eid)["players"],
                         [{"player_id":"76561197960265729","player_name":"nøx 🎯"}])
        edited=self.save(reopened,annotation_id=saved["id"],players=players[1:],evidence_id=eid)
        self.assertEqual(edited["players"],players[1:])
        clear=self.save(reopened,annotation_id=saved["id"],players=[],evidence_id=eid)
        self.assertEqual((clear["player_id"],clear["player_name"],clear["players"]),(None,None,[]))
        self.assertEqual(clear["created_at"],saved["created_at"])
        self.assertEqual(self.sql("SELECT player_id,player_name,players_json FROM studio_annotations WHERE id=?",saved["id"]),
                         [(None,None,"[]")])
        # Independently exercise the v4 DTO: an explicit empty array cannot resurrect a stale singular value.
        self.sql("UPDATE studio_annotations SET player_id='stale',player_name='Stale' WHERE id=?",saved["id"])
        after=sql.ScoutStorage(self.path).get_studio_annotation(saved["id"])
        self.assertEqual((after["players"],after["player_id"],after["player_name"]),([],None,None))

    def test_invalid_multiple_players_are_rejected_before_edit(self):
        s,eid=self.loaded()
        initial=self.save(s,evidence_id=eid)
        for rows in (
            "p01",
            [{"player_name":"unexpected"}],
            [{"player_id":"a","player_name":"One"},{"player_id":"a","player_name":"Duplicate"}],
            [{"player_id":"x"*129,"player_name":"Too long"}],
            [{"player_id":None,"player_name":"No ID"}],
            [{"player_id":str(i),"player_name":"Player"} for i in range(11)],
        ):
            with self.subTest(rows=rows),self.assertRaises(sql.LibraryError):
                self.save(s,annotation_id=initial["id"],players=rows,evidence_id=eid)
        self.assertEqual(s.get_studio_annotation(initial["id"]),initial)

    def establish_v4(self):
        self.establish_v2()
        conn=sqlite3.connect(self.path)
        try:
            with conn:
                for statement in (*sql._MIGRATION_2_TO_3,*sql._MIGRATION_3_TO_4):
                    conn.execute(statement)
                conn.execute("PRAGMA user_version=4")
                conn.execute("INSERT INTO studio_annotations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                             (8,self.digest,"de_mirage",13,32905,8.625,"T",'["lurker"]',"p01","legacy",
                              "old note",'[{"color":"gold","points":[{"x":0,"y":0},{"x":1,"y":1}]}]',
                              5,"2026-12-19T23:45:00.000Z",'[{"player_id":"p01","player_name":"legacy"}]'))
        finally:
            conn.close()

    def test_v5_adds_structured_fields_and_keeps_exact_v4_bytes(self):
        self.establish_v4()
        before=self.sql("SELECT * FROM studio_annotations")
        tables=("parsed_evidence","rule_findings","review_labels","replay_state","demos","demo_files")
        old=[self.sql("SELECT * FROM "+name) for name in tables]
        s=sql.ScoutStorage(self.path)
        self.assertEqual(self.sql("PRAGMA user_version"),[(5,)])
        self.assertEqual(self.sql("PRAGMA application_id"),[(sql._APPLICATION_ID,)])
        self.assertEqual(self.sql("SELECT * FROM studio_annotations"),[(*before[0],None,"[]","[]")])
        self.assertEqual([self.sql("SELECT * FROM "+name) for name in tables],old)
        legacy=s.get_studio_annotation(8)
        self.assertEqual((legacy["beat"],legacy["exclusions"],legacy["custom_tags"]),(None,[],[]))
        self.assertEqual(legacy["strokes"],
                         [{"tool":"freehand","color":"gold","points":[{"x":0,"y":0},{"x":1,"y":1}]}])
        self.assertEqual(legacy["players"],[{"player_id":"p01","player_name":"legacy"}])

    def test_v5_failure_rolls_back_all_added_columns(self):
        self.establish_v4()
        self.sql("CREATE TABLE studio_round_verdicts(existing)")
        with self.assertRaises(sqlite3.OperationalError):
            sql.ScoutStorage(self.path)
        self.assertEqual(self.sql("PRAGMA user_version"),[(4,)])
        self.assertFalse({"beat","exclusions_json","custom_tags_json"} &
                         {row[1] for row in self.sql("PRAGMA table_info(studio_annotations)")})
        self.assertEqual(self.sql("SELECT id,note FROM studio_annotations"),[(8,"old note")])

    def test_structured_annotation_and_side_specific_round_verdict_backed_by_cache(self):
        s,eid=self.loaded()
        saved=self.save(s,beat="opening",exclusions=["not_lurk","not_default"],
                        custom_tags=["Support Util","Éco Stack"],evidence_id=eid)
        self.assertEqual((saved["beat"],saved["exclusions"],saved["custom_tags"]),
                         ("opening",["not_lurk","not_default"],["Support Util","Éco Stack"]))
        cleared=self.save(s,annotation_id=saved["id"],beat=None,exclusions=[],custom_tags=[],evidence_id=eid)
        self.assertEqual((cleared["beat"],cleared["exclusions"],cleared["custom_tags"]),(None,[],[]))
        def verdict(side,tactic,**more):
            return s.save_studio_round_verdict(**{**dict(demo_hash=self.digest,map_name="de_mirage",
                round_number=13,side=side,primary_tactic=tactic,evidence_id=eid),**more})
        verdict("T","a_split",summary_note="One note")
        ct=verdict("CT","retake")
        t=verdict("T","Éco Stack",summary_note="Revised")
        db=sql.ScoutStorage(self.path)
        self.assertEqual(db.list_studio_round_verdicts(self.digest,13),[ct,t])
        self.assertEqual(db.list_studio_round_verdicts(self.digest,12),[])
        self.assertEqual(db.reset_analyses(db.reset_snapshot()),1)
        self.assertEqual(db.list_studio_round_verdicts(self.digest,13),[ct,t])
        with self.assertRaisesRegex(sql.LibraryError,"saved replay changed"):
            verdict("T","default")
        self.assertEqual(self.file.read_bytes(),self.raw)

    def test_shape_metadata_and_normalized_geometry_persist_without_schema_or_legacy_rewrite(self):
        self.establish_v4()
        s=sql.ScoutStorage(self.path)
        old_raw=self.sql("SELECT strokes_json FROM studio_annotations WHERE id=8")
        self.assertNotIn('"tool"',old_raw[0][0])
        self.assertEqual(s.get_studio_annotation(8)["strokes"][0]["tool"],"freehand")
        self.assertEqual(self.sql("SELECT strokes_json FROM studio_annotations WHERE id=8"),old_raw)
        points=[{"x":0.12,"y":0.81},{"x":0.86,"y":0.34}]
        strokes=[{"tool":"arrow","color":"gold","points":points},
                 {"tool":"circle","color":"blue","points":points},
                 {"color":"gold","points":[*points,{"x":0.34,"y":0.92}]}]
        new=self.save(s,strokes=strokes,evidence_id=1)
        expected=[*strokes[:2],{**strokes[2],"tool":"freehand"}]
        self.assertEqual(sql.ScoutStorage(self.path).get_studio_annotation(new["id"])["strokes"],expected)
        self.assertEqual(json.loads(self.sql("SELECT strokes_json FROM studio_annotations WHERE id=?",new["id"])[0][0]),
                         expected)
        for item in (
            {"tool":"oval","color":"gold","points":points},
            {"tool":"arrow","color":"gold","points":[*points,*points]},
            {"tool":"circle","color":"blue","points":points[:1]},
            {"tool":"arrow","color":"gold","points":[points[0],points[0]]},
            {"tool":"circle","color":"blue","points":[points[0],{"x":points[0]["x"],"y":0.2}]},
            {"tool":"circle","color":"blue","points":[points[0],{"x":float("inf"),"y":0.2}]},
            {"tool":"arrow","color":"gold","points":[points[0],{"x":True,"y":0.2}]},
        ):
            with self.subTest(item=item),self.assertRaises(sql.LibraryError):
                self.save(s,annotation_id=new["id"],strokes=[item],evidence_id=1)
        self.assertEqual(s.get_studio_annotation(new["id"])["strokes"],expected)
        self.assertEqual(self.sql("PRAGMA user_version"),[(5,)])

    def test_migration_failure_rolls_back_entire_v3_schema(self):
        self.establish_v2()
        self.sql("CREATE INDEX studio_annotations_by_round ON demos(map_name)")
        with self.assertRaises(sqlite3.OperationalError):
            sql.ScoutStorage(self.path)
        self.assertEqual(self.sql("PRAGMA user_version"),[(2,)])
        self.assertEqual(self.sql("SELECT name FROM sqlite_master WHERE name='studio_annotations'"),[])
        self.assertEqual(self.sql("SELECT verdict FROM review_labels"),[("correct",)])
        self.sql("DROP INDEX studio_annotations_by_round")
        self.assertEqual(sql.ScoutStorage(self.path).list_studio_annotations(),[])

    def test_crud_preserves_multiple_labels_strokes_player_and_sort_order(self):
        s,eid=self.loaded()
        first=self.save(s,evidence_id=eid)
        second=self.save(s,tick=32901,player_id=None,player_name=None,side="T",labels=["lurker"],
                         round_time_sec=8.5625,visibility_radius_sec=2,evidence_id=eid)
        third=self.save(s,round_number=1,tick=2015,note="other round",evidence_id=eid)
        self.assertEqual(first["visibility_radius_sec"],5)
        self.assertTrue(first["created_at"].endswith("Z"))
        self.assertEqual(first["labels"],["a_split","info_push"])
        self.assertEqual(first["strokes"],[{**stroke,"tool":"freehand"} for stroke in self.strokes])
        self.assertEqual(first["player_name"],"nøx 🎯")
        again=sql.ScoutStorage(self.path)
        self.assertEqual(again.list_studio_annotations(self.digest,13),[second,first])
        self.assertEqual(again.list_studio_annotations(self.digest,13,limit=1),[second])
        self.assertEqual(again.list_studio_annotation_groups(self.digest),[
            {"demo_hash":self.digest,"map_name":"de_mirage","round_number":1,"annotation_count":1},
            {"demo_hash":self.digest,"map_name":"de_mirage","round_number":13,"annotation_count":2}])
        self.assertEqual(again.studio_annotation_count(self.digest,13),2)
        self.assertEqual(again.get_studio_annotation(first["id"]),first)
        edited=self.save(again,annotation_id=first["id"],tick=32909,side="CT",labels=["info_push"],
                         player_id=None,player_name=None,note=None,strokes=[],evidence_id=eid)
        self.assertEqual(edited["id"],first["id"])
        self.assertEqual(edited["created_at"],first["created_at"])
        self.assertEqual((edited["tick"],edited["note"]),(32909,None))
        neweid=s.save_analysis(self.digest,**self.scope,evidence=self.evidence,findings=self.findings)
        self.assertNotEqual(eid,neweid)
        with self.assertRaisesRegex(sql.LibraryError,"saved replay changed"):
            self.save(again,evidence_id=eid,annotation_id=edited["id"])
        with self.assertRaisesRegex(sql.LibraryError,"no longer available"):
            self.save(again,annotation_id=edited["id"],round_number=99,evidence_id=neweid)
        self.assertFalse(again.delete_studio_annotation(9999))
        self.assertTrue(again.delete_studio_annotation(second["id"]))
        self.assertEqual(again.list_studio_annotations(self.digest),[third,edited])
        self.assertEqual(self.file.read_bytes(),self.raw)

    def test_malformed_or_unbounded_data_is_rejected_before_save(self):
        s,eid=self.loaded()
        point={"x":0.2,"y":0.3}
        for override in (
            {"side":"blue"},{"tick":True},{"tick":-1},{"round_number":0},
            {"round_time_sec":float("inf")},{"visibility_radius_sec":5.0},
            {"visibility_radius_sec":16},{"note":"x"*241},{"note":"two\nlines"},
            {"labels":["a_split","a_split"]},{"labels":["invalid/label"]},{"strokes":[{}]},
            {"strokes":[{"color":"gold","points":[point,{"x":float("nan"),"y":0.3}]}]},
            {"strokes":[{"color":"gold","points":[point,{"x":1.2,"y":0.3}]}]},
            {"strokes":[{"color":"gold","points":[point,point]}]*33},
            {"strokes":[{"color":"gold","points":[point]*1025}]},
            {"labels":[],"strokes":[],"note":None,"player_id":None,"player_name":None},
        ):
            with self.subTest(override=str(override)[:75]),self.assertRaises(sql.LibraryError):
                self.save(s,evidence_id=eid,**override)
        with self.assertRaises(sql.LibraryError):
            self.save(s,evidence_id=eid+1)
        self.assertEqual(s.list_studio_annotations(),[])

    def test_reset_age_manual_and_confirmed_orphan_cleanup_keep_studio_data(self):
        s,eid=self.loaded()
        annotation=self.save(s,evidence_id=eid)
        s.save_review_label(self.digest,round_number=13,rule_key="lurk:T",target_tick=32905,
                            bobby_label="Lurk",verdict="correct",note="checked")
        self.sql("UPDATE parsed_evidence SET analyzed_at=1")
        self.assertEqual(s.prune_older_than(30),1)
        self.assertEqual(s.get_studio_annotation(annotation["id"]),annotation)
        self.loaded()
        self.assertEqual(s.delete_analysis(self.digest),1)
        self.assertEqual(s.get_studio_annotation(annotation["id"]),annotation)
        self.loaded()
        self.assertEqual(s.reset_analyses(s.reset_snapshot()),1)
        s.optimize()
        self.assertEqual(s.get_studio_annotation(annotation["id"]),annotation)
        self.assertEqual(s.list_review_labels()[0]["note"],"checked")
        self.assertEqual(self.file.read_bytes(),self.raw)
        self.file.unlink()  # Fixture simulates a file removed outside the app.
        s.mark_availability(self.file,"missing")
        plan=s.orphan_cleanup_preview()
        result=s.prune_missing_with_review_impact(plan["hashes"],plan["review_snapshot"])
        self.assertEqual((result["count"],result["note_count"]),(1,1))
        self.assertEqual(s.list_review_labels(),[])
        self.assertEqual(s.list_studio_annotations(self.digest,13),[annotation])
        self.file.write_bytes(self.raw)
        restored,_=self.loaded()
        self.assertEqual(restored.list_studio_annotations(self.digest,13),[annotation])
        self.assertEqual(self.sql("PRAGMA foreign_key_check"),[])
