"""Saved picker labels use evidence, not filenames, parser reads, or schema writes."""
from copy import deepcopy
from hashlib import sha256
from unittest.mock import patch
import unittest

from bobby.scout_saved_rules import split_report
from bobby.scout_storage import SCHEMA_VERSION
from bobby.scout_studio import label_replay_recording
from test_scout_local_service import LocalHTTP
from test_scout_matchups_http import proven_row


class SavedDemoNames553(unittest.TestCase):
    setUp=LocalHTTP.setUp
    post=LocalHTTP.post

    def seed(self,digest,filename,ct,t,*,path=None):
        report={"rounds":[proven_row(digest,ct,t)],"mode":"pistols","mapKey":"de_mirage",
                "demoSha256":digest,"sourceName":filename,
                "recording":{"sha256":digest,"mapKey":"de_mirage","sourceName":filename}}
        evidence,findings=split_report(report,{"format":1,"evidenceVersion":2,"rounds":{}})
        self.db.save_analysis(digest,**self.server.local.versions("pistols"),
                              rules_version=self.server.local.rules,evidence=evidence,
                              findings=findings,map_name="de_mirage",path=path)
        return report

    def test_saved_only_http_pickers_fallback_and_warm_metadata_memo(self):
        pair,partial,none,unsafe=(x*64 for x in ("a","b","c","d"))
        self.seed(pair,"1-679d4d-uuid.dem","Sample Squad","Sample Rivals")
        self.seed(partial,"2-79d4da-uuid.dem","CT team (name unavailable)","Sample Rivals")
        self.seed(none,"3-c3d4ef-uuid.dem","Unknown","T")
        self.seed(unsafe,"C:\\Users\\Fixture\\hidden.dem","Aurora","Unknown")
        baseline=self.db.get_audit_payload(pair,"pistols")

        def entries(action):
            status,data=self.post(action,{})
            self.assertEqual(status,200)
            return {r.get("demo_hash") or r["demo_sha256"]:r for r in data["demos"]}

        with (patch("bobby.scout_server._run_worker",side_effect=AssertionError("parser called")),
              patch.object(self.server.local.service,"snapshot",side_effect=AssertionError("original read")),
              patch.object(self.server.local.service,"verified_reader",side_effect=AssertionError("original read")),
              patch.object(self.db,"read_matchup_evidence",wraps=self.db.read_matchup_evidence) as reads):
            self.assertEqual(self.post("studio-catalog",{},token="b"*64)[0],403)
            studio=entries("studio-catalog")
            self.assertEqual(reads.call_count,4)
            self.assertEqual(entries("studio-catalog"),studio)
            self.assertEqual(reads.call_count,4)
            inspector=entries("review-queue")
            self.assertEqual(reads.call_count,4)
            for d,names,leaf in (
                (pair,["Sample Squad","Sample Rivals"],"1-679d4d-uuid.dem"),
                (partial,["Sample Rivals"],"2-79d4da-uuid.dem"),
                (none,[],"3-c3d4ef-uuid.dem"),(unsafe,["Aurora"],None),
            ):
                for catalog in (studio,inspector):
                    self.assertEqual((catalog[d]["team_names"],catalog[d]["filename"],catalog[d]["map_name"]),
                                     (names,leaf,"de_mirage"))
            status,opened=self.post("studio-open",{"demo_hash":pair,"coverage_key":"pistols"})
            self.assertEqual(status,200)
            self.assertEqual(opened["report"]["recording"]["team_names"],studio[pair]["team_names"])
        self.assertEqual(self.db.get_audit_payload(pair,"pistols"),baseline)
        diagnostics=self.post("diagnostics")[1]
        self.assertEqual((diagnostics["schema_version"],diagnostics["parser_calls_this_session"]),
                         (SCHEMA_VERSION,0))

    def test_bounded_catalog_keeps_all_entries_and_never_bootstraps_a_parser(self):
        a,b=("a"*64,"b"*64)
        self.seed(a,"firstdem.dem","Sample Squad","Sample Rivals")
        self.seed(b,"seconddemo.dem","Aurora","Unknown")
        with (patch("bobby.scout_matchups._MAX_PICKER_READS",1),
              patch.object(self.db,"read_matchup_evidence",wraps=self.db.read_matchup_evidence) as reads):
            first=self.post("studio-catalog")[1]["demos"]
            self.assertEqual(len(first),2)
            self.assertEqual(sum(bool(x["team_names"]) for x in first),1)
            self.assertEqual(reads.call_count,1)
            second=self.post("studio-catalog")[1]["demos"]
            self.assertEqual(sum(bool(x["team_names"]) for x in second),2)
            self.assertEqual(reads.call_count,2)
        self.seed(a,"newwrite.dem","Changed CT","Sample Rivals")
        aliases={r["demo_hash"]:r for r in self.post("studio-catalog")[1]["demos"]}
        self.assertEqual(aliases[a]["team_names"],["Changed CT","Sample Rivals"])

    def test_normal_replay_adds_metadata_only_and_never_trusts_advertising_fields(self):
        digest=sha256(self.demo.read_bytes()).hexdigest()
        row=self.server.local.service.entry_info(self.eid)
        path,size,mtime,fid=row
        self.db.record_file(path,size,mtime,digest,file_identity=fid)
        original=self.seed(digest,self.demo.name,"Sample Squad","Sample Rivals",path=path)
        original["recording"]["team_names"]=["Invented One","Invented Two"]
        intact=deepcopy(original)
        self.assertEqual(label_replay_recording(original)["recording"]["team_names"],
                         ["Sample Squad","Sample Rivals"])
        self.assertEqual(original,intact)
        original["rounds"][0]["source"]["demoSha256"]="f"*64
        self.assertEqual(label_replay_recording(original)["recording"]["team_names"],[])
        status,data=self.post("open",self.selector)
        self.assertEqual(status,200)
        self.assertEqual(data["recording"]["team_names"],["Sample Squad","Sample Rivals"])
        self.assertNotIn("team_names",self.db.get_audit_payload(digest,"pistols")["evidence"]["report"]["recording"])
        self.assertEqual(self.post("diagnostics")[1]["parser_calls_this_session"],0)


if __name__=="__main__":
    unittest.main()
