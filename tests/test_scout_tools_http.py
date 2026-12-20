"""5.2 Tools HTTP contracts using an isolated 5.1-style saved payload."""
from unittest.mock import patch
import unittest

from bobby.scout_server import DEMO_MAGIC
from bobby.scout_storage import SCHEMA_VERSION
import test_scout_local_service as fixture
from test_scout_batch_http import fixture_round


class ToolsHTTP(unittest.TestCase):
    setUp=fixture.LocalHTTP.setUp
    post=fixture.LocalHTTP.post
    wait=fixture.LocalHTTP.wait

    def setup_saved(self):
        rnd=fixture_round(1)
        for point in rnd["moments"]:
            point["id"]=f"tick-{point['tick']}"
        at=rnd["moments"][0]
        rnd["openingMoment"]=at["id"]
        t_view=rnd["teamOptions"][1]
        t_view["tactics"]={"side":"T","primaryLabel":"Default unverified","confidence":"partial",
                           "anchorTick":at["tick"],"anchorMoment":at["id"],
                           "lurk":{"playerId":"synthetic-Nox","player":"Nox","tick":at["tick"],
                                   "moment":at["id"],"distanceVerified":True},"lurkCoverage":"observed"}
        def parser(path,team,mode="pistols"):
            self.calls.append(mode)
            return [rnd]
        self.server.analyzer=parser
        job=self.post("start",self.selector)[1]
        self.assertEqual(self.wait(job["jobId"])["status"],"complete")
        _,out=self.post("review-queue",{"filter":"lurk"})
        self.assertEqual(len(out["items"]),1)
        item=out["items"][0]
        self.assertIn("Nox",item["bobby_label"])
        self.assertEqual(item["target_tick"],at["tick"])
        self.assertTrue(item["can_jump"] and item["reviewable"])
        return {k:item[k] for k in ("demo_sha256","coverage_key","round_number","rule_key","target_tick")},item

    def test_tools_never_use_original_paths_and_validate_the_exact_saved_call(self):
        target,item=self.setup_saved()
        self.assertEqual(self.post("move",target)[0],404)
        for action in ("review-queue","review-save","export-audit","diagnostics"):
            self.assertEqual(self.post(action,{},token="f"*64)[0],403)
        # Simulated unplugged folder paths are not required at all by Tools.
        self.folder.rename(self.work/"Disconnected")
        self.calls.clear()
        with patch.object(self.service,"inventory",side_effect=AssertionError("audit touched native inventory")), \
             patch.object(self.service,"verified_reader",side_effect=AssertionError("audit tried a native read")):
            self.assertEqual(self.post("review-queue",{"filter":"lurk","limit":1})[1]["items"][0]["moment_id"],item["moment_id"])
            status,jump=self.post("review-queue",dict(target,action="open"))
            self.assertEqual(status,200)
            self.assertEqual(jump["target_tick"],target["target_tick"])
            self.assertEqual(jump["moment_id"],item["moment_id"])
            self.assertEqual(jump["report"]["demoSha256"],target["demo_sha256"])
            self.assertGreaterEqual(self.post("review-queue",dict(target,action="open",target_tick=target["target_tick"]+1))[0],400)
            self.assertEqual(self.post("review-save",dict(target,verdict="approved"))[0],400)
            self.assertEqual(self.post("review-save",dict(target,verdict="correct",note="x"*501))[0],400)
            self.assertEqual(self.post("review-save",dict(target,verdict="correct",bobby_label="Invented"))[0],400)
            self.assertGreaterEqual(self.post("review-save",dict(target,verdict="correct",rule_key="lurk:CT"))[0],400)
            label=self.post("review-save",dict(target,verdict="false_positive",note="Crossed after contact."))[1]["label"]
            self.assertEqual((label["bobby_label"],label["note"]),(item["bobby_label"],"Crossed after contact."))
            reviewed=self.post("review-queue",{"filter":"reviewed"})[1]["items"][0]
            self.assertEqual(reviewed["existing_verdict"],"false_positive")
            fields={k:target[k] for k in ("demo_sha256","coverage_key")}
            exported=self.post("export-audit",dict(fields,mode="demo_payload"))[1]
            originals=self.db.get_audit_payload(**{"sha":fields["demo_sha256"],"coverage_key":fields["coverage_key"]})
            self.assertEqual(exported["parsed_evidence"],originals["evidence"])
            self.assertEqual(exported["rule_findings"],originals["findings"])
            inspected=self.post("export-audit",dict(fields,mode="demo_payload",metadata_only=True))[1]
            self.assertIn("coverage_summary",inspected)
            self.assertNotIn("parsed_evidence",inspected)
            self.assertEqual(self.post("export-audit",{"mode":"verdicts"})[1]["review_labels"],[label])
            metrics=self.post("diagnostics")[1]
            self.assertEqual((metrics["parser_calls_this_session"],metrics["cache_hits_this_session"],
                              metrics["rescouts_this_session"],metrics["schema_version"]),(1,1,0,SCHEMA_VERSION))
            self.assertEqual(metrics["db_bytes"]+metrics["wal_bytes"],metrics["total_db_bytes"])
        self.assertFalse(self.calls)

    def test_compaction_reset_and_orphan_confirmation_preserve_verdict_until_consented(self):
        target,item=self.setup_saved()
        patchnote=dict(target,verdict="correct",note="Saw Nox stay off site.")
        self.assertEqual(self.post("review-save",patchnote)[0],200)
        # Settings age/Reset/Optimize cannot silently remove human data.
        self.assertEqual(self.post("optimize")[0],200)
        self.assertEqual(len(self.post("export-audit",{"mode":"verdicts"})[1]["review_labels"]),1)
        self.demo.unlink()
        self.post("inventory")
        status,preview=self.post("cleanup-preview",{"kind":"missing"})
        self.assertEqual(status,200)
        self.assertEqual((preview["count"],preview["review_labels_count"],preview["review_notes_count"]),(1,1,1))
        self.assertEqual(self.post("review-save",dict(patchnote,note="Checked again."))[0],200)
        self.assertGreaterEqual(self.post("cleanup",{"token":preview["token"]})[0],400)
        self.assertEqual(len(self.post("export-audit",{"mode":"verdicts"})[1]["review_labels"]),1)
        _,preview=self.post("cleanup-preview",{"kind":"missing"})
        self.assertEqual(self.post("cleanup",{"token":preview["token"]}),
                         (200,{"removed":1,"review_labels_count":1,"review_notes_count":1}))
        self.assertEqual(self.post("export-audit",{"mode":"verdicts"})[1]["review_labels"],[])

    def test_reset_keeps_historical_verdicts_and_rescout_counts_worker_only(self):
        target,item=self.setup_saved()
        original=self.demo.read_bytes()
        self.assertEqual(self.post("review-save",dict(target,verdict="missed_call",note="Keep this"))[0],200)
        self.demo.write_bytes(DEMO_MAGIC+b"replacement recording")
        row=self.post("inventory")[1]["entries"][0]
        self.assertEqual(row["status"],"changed")
        self.assertGreaterEqual(self.post("open",{"id":row["id"]})[0],400)
        self.assertEqual(self.post("diagnostics")[1]["parser_calls_this_session"],1)
        _,new=self.post("start",{"id":row["id"]})
        self.assertEqual(self.wait(new["jobId"])["status"],"complete")
        tally=self.post("diagnostics")[1]
        self.assertEqual((tally["parser_calls_this_session"],tally["rescouts_this_session"]),(2,1))
        _,preview=self.post("cleanup-preview",{"kind":"reset"})
        self.assertEqual(self.post("cleanup",{"token":preview["token"]})[0],200)
        rows=self.post("review-queue",{"filter":"reviewed"})[1]["items"]
        self.assertEqual((rows[0]["note"],rows[0]["can_jump"]),("Keep this",False))
        self.assertEqual(self.demo.read_bytes(),DEMO_MAGIC+b"replacement recording")
        self.assertNotEqual(self.demo.read_bytes(),original)

    def test_v1_upgrade_is_on_demand_and_keeps_audit_verdicts_and_file(self):
        from bobby.scout_local import EVIDENCE_VERSION, EVIDENCE_UPGRADE
        from bobby.scout_storage import ScoutStorage

        self.assertEqual(EVIDENCE_VERSION,2)
        with patch.multiple(self.server.local,evidence=1,rules="scout-tactics-batch5-v1"):
            target,item=self.setup_saved()
            _,verdict=self.post("review-save",dict(target,verdict="missed_call",note="Confirmed on replay."))
        original=self.demo.read_bytes()
        old_count=len(self.calls)
        record=dict(demo_sha256=target["demo_sha256"],coverage_key=target["coverage_key"],mode="demo_payload")
        _,old_audit=self.post("export-audit",record)
        self.assertEqual(old_audit["evidence_version"],1)

        # Reopening the SQLite DB and refreshing the same inventory never decode a .dem.
        self.server.local.db=ScoutStorage(self.db.path)
        with patch.object(self.server.local,"fingerprint",side_effect=AssertionError("scan hashed demo")):
            _,inventory=self.post("inventory")
            entry=inventory["entries"][0]
            self.assertEqual((entry["status"],entry["error"],entry["availableModes"]),
                             ("needs_rescout",EVIDENCE_UPGRADE,[]))
            self.assertFalse(entry.get("canIdentifyTeams",False))
            self.assertEqual(len(self.calls),old_count)
            self.assertEqual(self.server.local.inventory(mode="regulation")["entries"][0]["status"],
                             "not_analyzed")

        status,response=self.post("open",self.selector)
        self.assertGreaterEqual(status,400)
        self.assertIn(EVIDENCE_UPGRADE,response["error"])
        self.assertTrue(self.post("identify-teams",{"id":self.eid})[0]>=400)
        with patch.object(self.service,"snapshot",side_effect=AssertionError("Tools opened demo")), \
                patch.object(self.service,"verified_reader",side_effect=AssertionError("Tools read demo")):
            self.assertEqual(self.post("review-queue",dict(target,action="open"))[1]["target_tick"],
                             item["target_tick"])
            self.assertEqual(self.post("export-audit",record),(200,old_audit))
        self.assertEqual(len(self.calls),old_count)

        # Failure must leave the byte-identical, historical saved analysis and note in place.
        good=self.server.analyzer
        def fail(*args,**kwargs):
            self.calls.append("failure")
            raise ValueError("Incomplete v2 native capture")
        self.server.analyzer=fail
        _,attempt=self.post("start",self.selector)
        self.assertEqual(self.wait(attempt["jobId"])["status"],"failed")
        self.assertEqual(self.post("export-audit",record),(200,old_audit))
        self.assertEqual(self.post("export-audit",{"mode":"verdicts"})[1]["review_labels"],[verdict["label"]])
        self.assertEqual(self.demo.read_bytes(),original)
        self.assertFalse(self.db.has_analysis(target["demo_sha256"],evidence_version=2))

        self.server.analyzer=good
        _,attempt=self.post("start",self.selector)
        self.assertEqual(self.wait(attempt["jobId"])["status"],"complete")
        self.assertEqual(self.post("inventory")[1]["entries"][0]["status"],"analyzed")
        self.assertEqual(self.post("open",self.selector)[0],200)
        self.assertEqual(self.post("export-audit",record)[1]["evidence_version"],2)
        self.assertEqual(self.post("export-audit",{"mode":"verdicts"})[1]["review_labels"],[verdict["label"]])
        self.assertTrue(self.db.has_analysis(target["demo_sha256"],evidence_version=1))
        self.assertEqual(self.demo.read_bytes(),original)
        diagnostics=self.post("diagnostics")[1]
        self.assertEqual((diagnostics["parser_calls_this_session"],diagnostics["rescouts_this_session"],
                          diagnostics["schema_version"]),(old_count+2,2,SCHEMA_VERSION))

    def test_replaced_recording_is_changed_not_outdated_format(self):
        with patch.object(self.server.local,"evidence",1):
            self.setup_saved()
        self.demo.write_bytes(DEMO_MAGIC+b"changed v1 recording")
        _,inventory=self.post("inventory")
        self.assertEqual(inventory["entries"][0]["status"],"changed")
        self.assertEqual(len(self.calls),1)
