"""Batch 5.1 schema, atomicity, evidence versions, identity and maintenance tests."""
import base64
import hashlib
import json
import random
import sqlite3
import tempfile
import unittest
import zlib
from pathlib import Path

from bobby.scout_storage import LibraryError, SCHEMA_VERSION, ScoutStorage


class LocalLibrary(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / "BobbyScout" / "library.sqlite3"
        self.s = ScoutStorage(self.db)
        self.a = self.root/"one.dem"
        self.b = self.root/"two.dem"
        self.a.write_bytes(b"recording one")
        self.b.write_bytes(b"recording two")
        self.h = self.register(self.a)
        self.h2 = self.register(self.b)
        self.versions = dict(parser_version="p1", evidence_version=1, rules_version="r1")
        self.evidence = {"rounds":[{"number":1,"ticks":[1457,1466],"name":"Míράge"}]*300}
        self.findings = {"rule":"5 up mid","evidenceTick":1457,"notes":["one"]*700}
        self.state = {"roundNumber":1,"replayTick":1466,"team":"home","side":"T","view":"regulation"}

    def register(self,p):
        data = p.read_bytes()
        h = hashlib.sha256(data).hexdigest()
        st = p.stat()
        self.s.record_file(p,st.st_size,st.st_mtime_ns,h,str(st.st_ino))
        return h

    def saved(self,h=None,p=None,**extra):
        options = dict(evidence=self.evidence,findings=self.findings,map_name="de_mirage",
                       path=p or self.a,**self.versions)
        options.update(extra)
        return self.s.save_analysis(h or self.h,**options)

    def sql(self,sql,*params):
        c=sqlite3.connect(self.db)
        try:
            with c:
                return c.execute(sql,params).fetchall()
        finally:
            c.close()

    def test_initialization_is_reentrant_and_versioned(self):
        self.assertEqual(self.sql("PRAGMA user_version")[0][0],SCHEMA_VERSION)
        self.assertFalse(self.s.has_analysis(self.h))
        self.s.set_setting("active_folder",self.root)
        self.assertEqual(ScoutStorage(self.db).get_setting("active_folder"),str(self.root))
        self.assertEqual(self.sql("SELECT COUNT(*) FROM library_settings"),[(1,)])
        with self.assertRaises(LibraryError):
            self.s.set_setting("anything_else","bad")

    def test_refuses_an_unrelated_or_newer_database(self):
        unrelated=self.root/"unrelated.db"
        c=sqlite3.connect(unrelated)
        c.execute("CREATE TABLE inventory(x)")
        c.close()
        with self.assertRaises(LibraryError):
            ScoutStorage(unrelated)
        self.sql("PRAGMA user_version=999")
        with self.assertRaises(LibraryError):
            ScoutStorage(self.db)

    def test_roundtrip_compression_and_map_metadata(self):
        self.assertEqual(self.sql("SELECT map_name FROM demos WHERE demo_sha256=?",self.h),[(None,)])
        self.saved()
        for table,expected in (("parsed_evidence",self.evidence),("rule_findings",self.findings)):
            codec,blob=self.sql("SELECT codec,payload FROM "+table)[0]
            self.assertEqual(codec,"zlib-json-v1")
            self.assertEqual(json.loads(zlib.decompress(blob)),expected)
            self.assertLess(len(blob),len(json.dumps(expected))//2)
        self.assertEqual(self.sql("SELECT map_name FROM demos WHERE demo_sha256=?",self.h),[("de_mirage",)])
        out=ScoutStorage(self.db).load_analysis(self.h,**self.versions)
        self.assertEqual((out["evidence"],out["findings"],out["map_name"]),
                         (self.evidence,self.findings,"de_mirage"))
        self.assertEqual(self.s.summary()["analyzed_count"],1)
        self.assertEqual(self.s.list_analyses()[0]["demo_sha256"],self.h)

    def test_rules_and_coverage_version_separate_from_parse(self):
        eid=self.saved(coverage_key="pistol")
        self.assertIsNone(self.s.load_analysis(self.h,**self.versions))
        self.assertFalse(self.s.has_analysis(self.h,evidence_version=2,coverage_key="pistol"))
        new={**self.versions,"coverage_key":"pistol","rules_version":"r2"}
        out=self.s.load_analysis(self.h,**new)
        self.assertEqual(out["evidence"],self.evidence)
        self.assertIsNone(out["findings"])
        self.s.save_findings(eid,"r2",["new"])
        self.assertEqual(self.s.load_analysis(self.h,**new)["findings"],["new"])
        self.assertEqual(self.sql("SELECT count(*) FROM parsed_evidence"),[(1,)])
        self.assertEqual(self.sql("SELECT count(*) FROM rule_findings"),[(2,)])

    def test_recomputed_evidence_never_reuses_id_for_stale_rule_write(self):
        old=self.saved()
        new=self.saved(evidence={"new":"evidence"})
        self.assertNotEqual(old,new)
        with self.assertRaises(sqlite3.IntegrityError):
            self.s.save_findings(old,"r2",["stale"])
        self.assertEqual(self.s.load_analysis(self.h,**self.versions)["evidence"],{"new":"evidence"})

    def test_failed_write_is_atomic_and_keeps_working_previous_save(self):
        self.saved()
        self.sql("""CREATE TRIGGER reject_new_findings BEFORE INSERT ON rule_findings
                   BEGIN SELECT RAISE(ABORT,'simulated failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.saved(evidence={"not":"previous"},map_name="bad")
        out=self.s.load_analysis(self.h,**self.versions)
        self.assertEqual(out["map_name"],"de_mirage")
        self.assertEqual(out["evidence"],self.evidence)
        with self.assertRaises(sqlite3.IntegrityError):
            self.saved(self.h2,self.b)
        self.assertFalse(self.s.has_analysis(self.h2))
        self.assertTrue(self.s.lookup_file(self.b)["last_analyzed_sha256"] is None)

    def test_reopen_restores_exact_state_not_shared_across_recordings(self):
        self.saved()
        self.s.save_replay_state(self.h,self.state)
        reopened=ScoutStorage(self.db)
        self.assertEqual(reopened.load_analysis(self.h,**self.versions)["replay_state"],self.state)
        self.assertIsNone(reopened.get_replay_state(self.h2))
        with self.assertRaises(LibraryError):
            self.s.save_replay_state(self.h2,self.state)
        with self.assertRaises(LibraryError):
            self.s.save_replay_state(self.h,{**self.state,"replayTick":-1})

    def test_cached_rename_or_copy_is_reusable_and_previous_paths_do_not_destroy_it(self):
        self.saved()
        renamed = self.root/"elsewhere"/"renamed.dem"
        renamed.parent.mkdir()
        self.a.rename(renamed)
        self.s.mark_availability(self.a,"missing")
        self.assertTrue(self.s.known_size(renamed.stat().st_size))
        self.assertEqual(self.register(renamed),self.h)
        self.assertEqual(self.s.lookup_file(renamed)["status"],"analyzed")
        self.s.mark_open(renamed,self.h)
        self.assertEqual(self.s.prune_missing(),0)
        self.assertEqual([r["display_path"] for r in self.s.list_files(renamed.parent)],[str(renamed)])
        self.assertEqual(self.s.lookup_file(renamed)["last_analyzed_sha256"],self.h)

    def test_same_filename_replacement_preserves_old_identity_until_successful_parse(self):
        self.saved()
        old_time=self.a.stat().st_mtime_ns
        self.a.write_bytes(self.b.read_bytes())
        # Even identical size & restored mtime cannot override a verified different fingerprint.
        row=self.s.record_file(self.a,self.a.stat().st_size,old_time,self.h2)
        self.assertEqual((row["status"],row["last_analyzed_sha256"]),("changed",self.h))
        self.assertIsNone(self.s.load_analysis(self.h2,**self.versions))
        with self.assertRaises(LibraryError):
            self.saved(self.h,self.a)
        self.saved(self.h2,self.a)
        self.assertEqual(self.s.lookup_file(self.a)["status"],"analyzed")

    def test_transaction_guard_protects_both_reference_columns_and_unavailable_volume(self):
        self.saved()
        self.s.save_replay_state(self.h,self.state)
        alias = self.root/"not-mounted"/"copy.dem"
        self.s.record_file(alias,12,0,self.h)
        self.s.mark_open(alias,self.h)
        self.s.record_file(alias,14,1,self.h2)
        self.a.unlink()
        self.s.mark_availability(self.a,"missing")
        # alias now has OLD SHA as last_analyzed only; both present and unavailable block cleanup.
        self.assertEqual(self.s.prune_missing(),0)
        self.s.mark_availability(alias,"unavailable")
        self.assertEqual(self.s.prune_missing(),0)
        self.s.mark_availability(alias,"missing")
        self.assertEqual(self.s.prune_missing(),0)  # missing parent => unavailable, never orphan
        alias.parent.mkdir()
        self.assertEqual(self.s.cleanup_candidates(),[self.h])
        self.assertEqual(self.s.prune_missing(allowed_hashes=[]),0)
        self.assertEqual(self.s.prune_missing(allowed_hashes=[self.h]),1)
        for table in ("parsed_evidence","rule_findings","replay_state"):
            self.assertEqual(self.sql("SELECT COUNT(*) FROM "+table),[(0,)])
        self.assertEqual(self.sql("PRAGMA foreign_key_check"),[])
        self.assertEqual(self.s.lookup_file(alias)["current_sha256"],self.h2)

    def test_returning_file_revalidated_immediately_before_prune(self):
        self.saved()
        raw=self.a.read_bytes()
        self.a.unlink()
        self.s.mark_availability(self.a,"missing")
        candidates=self.s.cleanup_candidates()
        self.assertEqual(candidates,[self.h])
        self.a.write_bytes(raw)
        self.assertEqual(self.s.prune_missing(allowed_hashes=candidates),0)
        self.assertEqual(self.a.read_bytes(),raw)

    def test_age_prune_and_manual_delete_only_remove_saved_analysis(self):
        self.saved()
        self.saved(self.h2,self.b)
        self.s.save_replay_state(self.h,self.state)
        self.sql("UPDATE parsed_evidence SET analyzed_at=1 WHERE demo_sha256=?",self.h)
        self.assertEqual(self.s.cleanup_candidates("old",30),[self.h])
        self.assertEqual(self.s.prune_older_than(30,allowed_hashes=[]),0)
        self.assertEqual(self.s.prune_older_than(30,allowed_hashes=[self.h]),1)
        self.assertEqual(self.s.summary()["analyzed_count"],1)
        self.assertEqual(self.s.lookup_file(self.a)["status"],"not_analyzed")
        self.assertIsNone(self.s.get_replay_state(self.h))
        self.assertTrue(self.a.is_file())
        self.assertEqual(self.s.delete_analysis(self.h2),1)
        self.assertEqual(self.s.delete_analysis(self.h2),0)
        self.assertEqual(self.b.read_bytes(),b"recording two")

    def test_reset_snapshot_detects_new_evidence_and_reset_preserves_index(self):
        self.s.set_setting("active_folder",self.root)
        self.saved()
        self.s.save_replay_state(self.h,self.state)
        old=self.s.reset_snapshot()
        self.saved(coverage_key="pistols")
        self.saved(self.h2,self.b)
        with self.assertRaisesRegex(LibraryError,"Preview"):
            self.s.reset_analyses(old)
        self.assertEqual(self.s.summary()["analyzed_count"],2)
        self.assertEqual(self.s.reset_analyses(self.s.reset_snapshot()),2)
        self.assertEqual(self.s.get_setting("active_folder"),str(self.root))
        self.assertEqual(self.sql("SELECT count(*) FROM demos"),[(2,)])
        self.assertEqual(self.sql("SELECT map_name FROM demos"),[(None,),(None,)])
        for table in ("parsed_evidence","rule_findings","replay_state"):
            self.assertEqual(self.sql("SELECT count(*) FROM "+table),[(0,)])
        self.assertEqual(self.sql("PRAGMA foreign_key_check"),[])
        for path,h,data in ((self.a,self.h,b"recording one"),(self.b,self.h2,b"recording two")):
            entry=self.s.lookup_file(path)
            self.assertEqual(entry["current_sha256"],h)
            self.assertIsNone(entry["last_analyzed_sha256"])
            self.assertEqual(entry["status"],"not_analyzed")
            self.assertEqual(path.read_bytes(),data)
        self.assertEqual(self.s.reset_analyses(self.s.reset_snapshot()),0)

    def test_optimize_reclaims_discarded_pages_and_preserves_other_analyses(self):
        payload=base64.b64encode(random.Random(572).randbytes(512*1024)).decode("ascii")
        self.saved(evidence={"test":payload})
        self.saved(self.h2,self.b)
        self.s.delete_analysis(self.h)
        before=self.s.summary()["total_bytes"]
        result=self.s.optimize()
        self.assertGreater(result["reclaimed_bytes"],0)
        self.assertLess(result["after_bytes"],before)
        self.assertEqual(self.s.load_analysis(self.h2,**self.versions)["evidence"],self.evidence)
        self.assertEqual(self.a.read_bytes(),b"recording one")
        self.assertEqual(self.b.read_bytes(),b"recording two")

    def test_corrupt_compressed_cache_requires_rescout(self):
        self.saved()
        self.sql("UPDATE rule_findings SET payload=?",b"broken")
        with self.assertRaisesRegex(LibraryError,"Re-scout"):
            self.s.load_analysis(self.h,**self.versions)


if __name__ == "__main__":
    unittest.main()
