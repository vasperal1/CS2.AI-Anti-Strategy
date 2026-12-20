"""Local schema-v2 migration, audit and review retention tests."""
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
import zlib

from bobby.scout_storage import LibraryError, SCHEMA_VERSION, ScoutStorage, _APPLICATION_ID, _SCHEMA


class ReviewStorage(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "local" / "library.sqlite3"
        self.recording = self.root / "fixture.dem"
        self.raw = b"fixture bytes only"
        self.recording.write_bytes(self.raw)
        self.sha = hashlib.sha256(self.raw).hexdigest()
        self.evidence = {"rounds":[{"roundNumber":13,"tick":189,
                                    "players":[{"name":"Vesper","x":1,"y":-3,"z":99}]}]}
        self.findings = {"rounds":[{"roundNumber":13,"label":"5 up mid","anchor":189}]}
        self.selection = {"roundNumber":13,"replayTick":189,"side":"T","team":"home"}
        self.versions = {"parser_version":"p1","evidence_version":1,"rules_version":"r1","coverage_key":"all"}

    def legacy_v1(self):
        """Create the exact schema-1 table set and write legacy rows without using v2 methods."""
        self.path.parent.mkdir()
        self.sql("CREATE TABLE bootstrap(temp)")
        self.sql("DROP TABLE bootstrap")
        c = sqlite3.connect(self.path)
        try:
            c.execute("PRAGMA foreign_keys=ON")
            with c:
                for query in _SCHEMA:
                    c.execute(query)
                c.execute(f"PRAGMA application_id={_APPLICATION_ID}")
                c.execute("PRAGMA user_version=1")
                c.execute("UPDATE library_settings SET active_folder=? WHERE id=1",(str(self.root),))
                c.execute("INSERT INTO demos VALUES(?,?,?)",(self.sha,"de_mirage",100))
                c.execute("INSERT INTO demo_files VALUES(?,?,?,?,?,?,?,?,?,?)",
                          (str(self.recording),str(self.recording),self.recording.name,len(self.raw),
                           self.recording.stat().st_mtime_ns,"inode",self.sha,self.sha,101,"present"))
                for value, table, prefix in ((self.evidence,"parsed_evidence",(1,self.sha,"p1",1,"all")),
                                              (self.findings,"rule_findings",(1,"r1"))):
                    row = (*prefix,"zlib-json-v1",zlib.compress(json.dumps(value).encode()),102)
                    c.execute("INSERT INTO "+table+" VALUES("+",".join("?"*len(row))+")",row)
                c.execute("INSERT INTO replay_state VALUES(?,?,?,?,?)",
                          (self.sha,13,189,json.dumps(self.selection),103))
        finally:
            c.close()

    def sql(self, query, *args):
        c = sqlite3.connect(self.path)
        try:
            with c:
                return c.execute(query,args).fetchall()
        finally:
            c.close()

    def prepare(self):
        s = ScoutStorage(self.path)
        st = self.recording.stat()
        s.record_file(self.recording,st.st_size,st.st_mtime_ns,self.sha)
        s.save_analysis(self.sha,**self.versions,evidence=self.evidence,findings=self.findings,
                        map_name="de_mirage",path=self.recording)
        return s

    def verdict(self,s, **options):
        row = {"round_number":13,"rule_key":"t:lurk","target_tick":189,
               "bobby_label":"Lurk candidate: Vesper","verdict":"false_positive","note":"T pivoted 🧭"}
        return s.save_review_label(self.sha,**{**row,**options})

    def test_migrate_existing_5_1_through_current_schema_preserves_blobs_folder_replay_and_indexes(self):
        self.legacy_v1()
        before = [self.sql("SELECT * FROM "+table) for table in (
            "library_settings","demos","demo_files","parsed_evidence","rule_findings","replay_state")]
        s = ScoutStorage(self.path)
        self.assertEqual(self.sql("PRAGMA user_version"),[(SCHEMA_VERSION,)])
        self.assertEqual(self.sql("PRAGMA application_id"),[(_APPLICATION_ID,)])
        self.assertEqual(self.sql("PRAGMA foreign_key_check"),[])
        index = self.sql("PRAGMA index_info(review_labels_by_verdict)")
        self.assertEqual([i[2] for i in index],["verdict","updated_at"])
        self.assertEqual(before,[self.sql("SELECT * FROM "+table) for table in (
            "library_settings","demos","demo_files","parsed_evidence","rule_findings","replay_state")])
        self.assertEqual(s.load_analysis(self.sha,**self.versions)["replay_state"],self.selection)
        migrated = self.path.read_bytes()
        coverage, = s.list_saved_coverages()
        self.assertEqual((coverage["demo_sha256"],coverage["filename"],coverage["map_name"]),
                         (self.sha,self.recording.name,"de_mirage"))
        self.assertEqual(s.get_audit_payload(self.sha,"all"),
                         {**coverage,"evidence":self.evidence,"findings":self.findings})
        self.assertNotIn("display_path",coverage)
        self.assertEqual(self.path.read_bytes(),migrated)
        self.assertEqual(s.get_setting("active_folder"),str(self.root))
        self.assertEqual(ScoutStorage(self.path).list_review_labels(),[])

    def test_interrupted_migration_rolls_back_table_and_version(self):
        self.legacy_v1()
        self.sql("CREATE INDEX review_labels_by_verdict ON demos(map_name)")
        with self.assertRaises(sqlite3.OperationalError):
            ScoutStorage(self.path)
        self.assertEqual(self.sql("PRAGMA user_version"),[(1,)])
        self.assertEqual(self.sql("SELECT name FROM sqlite_master WHERE name='review_labels'"),[])
        self.assertEqual(self.sql("SELECT count(*) FROM parsed_evidence"),[(1,)])
        self.sql("DROP INDEX review_labels_by_verdict")
        self.assertEqual(ScoutStorage(self.path).list_review_labels(),[])

    def test_payload_metadata_agrees_with_exact_decompressed_join(self):
        s = self.prepare()
        base = s.list_saved_coverages()[0]
        s.save_findings(base["evidence_id"],"r2",{"exact":"next rules"})
        s.save_analysis(self.sha,**{**self.versions,"coverage_key":"pistols"},
                        evidence={"phase":"pistol"},findings={"rules":"pistol"})
        metas = {d["coverage_key"]:d for d in s.list_saved_coverages()}
        self.assertEqual(set(metas),{"all","pistols"})
        self.assertNotIn("evidence",metas["all"])
        self.assertNotIn("findings",metas["all"])
        self.assertEqual(metas["all"]["filename"],self.recording.name)
        body = s.get_audit_payload(self.sha,"all")
        self.assertEqual(body,{**metas["all"],"evidence":self.evidence,"findings":{"exact":"next rules"}})
        self.assertEqual(body["rules_version"],"r2")
        self.assertEqual(s.get_review_source(self.sha,"pistols")["evidence"],{"phase":"pistol"})
        self.assertIsNone(s.get_audit_payload(self.sha,"missing"))
        self.assertEqual(s.storage_sizes()["total_bytes"],
                         s.storage_sizes()["db_bytes"]+s.storage_sizes()["wal_bytes"])

    def test_saved_filename_lookup_keeps_current_then_availability_recency_and_path_order(self):
        s = self.prepare()
        other = "b"*64
        self.sql("INSERT INTO demos VALUES(?,?,?)",other,"de_dust2",100)
        self.sql("DELETE FROM demo_files")
        for leaf,current,historical,stamp,availability in (
            ("current-missing.dem",self.sha,None,100,"missing"),
            ("current-offline.dem",self.sha,None,50,"unavailable"),
            ("recent-history.dem",other,self.sha,300,"present"),
            ("z-history.dem",other,self.sha,200,"present"),
            ("a-history.dem",None,self.sha,200,"present"),
            ("offline-history.dem",None,self.sha,400,"unavailable"),
            ("unrelated.dem",other,None,500,"present"),
        ):
            path = str(self.root / "private-folder" / leaf)
            self.sql("INSERT INTO demo_files VALUES(?,?,?,?,?,?,?,?,?,?)",
                     path,path,leaf,0,0,None,current,historical,stamp,availability)

        def assert_filename(expected):
            snap = self.path.read_bytes()
            coverage, = s.list_saved_coverages()
            audit = s.get_audit_payload(self.sha,"all")
            self.assertEqual((coverage["filename"],audit["filename"]),(expected,expected))
            for result in (coverage,audit):
                self.assertNotIn("display_path",result)
                self.assertNotIn("path_key",result)
                self.assertEqual(result["map_name"],"de_mirage")
            self.assertEqual(self.path.read_bytes(),snap)

        assert_filename("current-offline.dem")
        self.sql("DELETE FROM demo_files WHERE filename=?","current-offline.dem")
        assert_filename("current-missing.dem")
        self.sql("DELETE FROM demo_files WHERE current_sha256=?",self.sha)
        assert_filename("recent-history.dem")
        self.sql("DELETE FROM demo_files WHERE filename=?","recent-history.dem")
        assert_filename("a-history.dem")
        self.sql("DELETE FROM demo_files WHERE last_analyzed_sha256=?",self.sha)
        assert_filename(None)

    def test_prefer_current_evidence_even_if_the_clock_moves_back(self):
        s=self.prepare()
        eid=s.save_analysis(self.sha,**{**self.versions,"evidence_version":2},
                            evidence={"version":2},findings={"version":2})
        self.sql("UPDATE parsed_evidence SET analyzed_at=1 WHERE evidence_id=?",eid)
        self.assertTrue(s.has_older_evidence(self.sha,evidence_version=2,coverage_key="all"))
        self.assertFalse(s.has_older_evidence(self.sha,evidence_version=2,coverage_key="pistols"))
        self.assertEqual(s.get_audit_payload(self.sha,"all")["evidence"],{"version":2})
        self.assertEqual(s.list_saved_coverages()[0]["evidence_version"],2)

    def test_verdict_upsert_uses_side_rule_round_tick_and_unicode(self):
        s = self.prepare()
        first = self.verdict(s)
        self.verdict(s,rule_key="ct:lurk",verdict="missed_call")
        self.verdict(s,target_tick=190,verdict="ignore",note="")
        self.verdict(s,round_number=14,verdict="ignore",note="")
        updated = self.verdict(s,verdict="correct",note="Changed after POV check 🎯")
        saved = ScoutStorage(self.path).list_review_labels(self.sha)
        self.assertEqual(len(saved),4)
        self.assertIn(updated,saved)
        self.assertNotIn(first,saved)
        self.assertEqual(len(s.list_review_labels(limit=2)),2)
        for bad in ({"round_number":True},{"target_tick":-1},{"verdict":[]},{"note":"z"*501},
                    {"rule_key":"contains a space"},{"note":"\0"},{"evidence_id":9999}):
            with self.subTest(bad=bad), self.assertRaises(LibraryError):
                self.verdict(s,**bad)

    def test_review_survives_optimize_age_manual_and_reset(self):
        s = self.prepare()
        before = self.verdict(s)
        before_bytes = self.recording.read_bytes()
        self.sql("UPDATE parsed_evidence SET analyzed_at=1")
        self.assertEqual(s.prune_older_than(30),1)
        self.assertEqual(s.list_saved_coverages(),[])
        self.assertEqual(s.list_review_labels(),[before])
        self.assertEqual(s.orphan_cleanup_preview()["count"],0)
        self.prepare()
        self.assertEqual(s.delete_analysis(self.sha),1)
        self.assertEqual(s.list_review_labels(),[before])
        self.prepare()
        self.assertEqual(s.reset_analyses(s.reset_snapshot()),1)
        optimized=s.optimize()
        self.assertGreater(optimized["after_bytes"],0)
        self.assertEqual(ScoutStorage(self.path).list_review_labels(),[before])
        self.assertEqual(self.recording.read_bytes(),before_bytes)

    def test_true_orphan_warnings_are_exact_even_after_reset(self):
        s = self.prepare()
        self.verdict(s)
        self.verdict(s,target_tick=190,note=" ")
        s.reset_analyses(s.reset_snapshot())
        self.recording.unlink()
        s.mark_availability(self.recording,"missing")
        preview = s.orphan_cleanup_preview()
        self.assertEqual((preview["hashes"],preview["count"],preview["verdict_count"],preview["note_count"]),
                         ((self.sha,),1,2,1))
        with self.assertRaisesRegex(LibraryError,"preview"):
            s.prune_missing(preview["hashes"])
        self.assertEqual(s.prune_missing_with_review_impact(preview["hashes"],preview["review_snapshot"]),
                         {"count":1,"verdict_count":2,"note_count":1})
        self.assertEqual(s.list_review_labels(),[])
        self.assertEqual(self.sql("PRAGMA foreign_key_check"),[])

    def test_orphan_preview_must_refresh_after_verdict_edit_and_recheck_path(self):
        s = self.prepare()
        self.verdict(s)
        self.recording.unlink()
        s.mark_availability(self.recording,"missing")
        preview = s.orphan_cleanup_preview()
        self.verdict(s,note="Edited after preview")
        with self.assertRaisesRegex(LibraryError,"Preview orphan cleanup again"):
            s.prune_missing_with_review_impact(preview["hashes"],preview["review_snapshot"])
        self.assertEqual(len(s.list_review_labels()),1)
        preview = s.orphan_cleanup_preview()
        self.recording.write_bytes(self.raw)
        self.assertEqual(s.prune_missing_with_review_impact(preview["hashes"],preview["review_snapshot"]),
                         {"count":0,"verdict_count":0,"note_count":0})
        self.assertEqual(len(s.list_review_labels()),1)
        self.assertEqual(self.recording.read_bytes(),self.raw)


if __name__ == "__main__":
    unittest.main()
