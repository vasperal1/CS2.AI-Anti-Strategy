"""Folder matchup display: source proof, bounded old-cache reads, opt-in worker only."""
import hashlib
from unittest.mock import patch
import unittest

from bobby.scout_matchups import MatchupCache, matchup_from_evidence
from bobby.scout_server import DEMO_MAGIC
from bobby.scout_saved_rules import split_report
from test_scout_batch_http import fixture_round
import test_scout_local_service as fixture


def proven_row(digest, ct="Team North", t="Team River"):
    row=fixture_round(1)
    row["source"]["demoSha256"]=digest
    for v in row["teamOptions"]:
        v["team"],v["opponent"]=(ct,t) if v["side"]=="CT" else (t,ct)
    for p in row["roster"]:
        p["team"]=ct if p["side"]=="CT" else t
    return row


class SavedMatchup(unittest.TestCase):
    def test_requires_starting_sides_recorded_roster_and_exact_recording(self):
        digest="4"*64
        row=proven_row(digest)
        report={"demoSha256":digest,"recording":{"sha256":digest},"rounds":[row]}
        self.assertEqual(matchup_from_evidence(split_report(report)[0],digest),("Team North","Team River"))
        row["teamOptions"].reverse()
        self.assertEqual(matchup_from_evidence(split_report(report)[0],digest),("Team North","Team River"))
        self.assertIsNone(matchup_from_evidence(split_report(report)[0],"7"*64))
        row["roster"][0]["team"]="Different label"
        self.assertIsNone(matchup_from_evidence(split_report(report)[0],digest))
        report["rounds"]=[proven_row(digest,"CT team (name unavailable)","Team River")]
        self.assertIsNone(matchup_from_evidence(split_report(report)[0],digest))
        report["rounds"]=[proven_row(digest)]
        report["rounds"][0]["round"]=13
        self.assertIsNone(matchup_from_evidence(split_report(report)[0],digest))


class MatchupHTTP(unittest.TestCase):
    setUp=fixture.LocalHTTP.setUp
    post=fixture.LocalHTTP.post
    wait=fixture.LocalHTTP.wait

    def test_verified_saved_matchup_and_bounded_old_cache_need_no_source_reads(self):
        digest=hashlib.sha256(self.demo.read_bytes()).hexdigest()
        def parser(*_args,**_kwargs):
            return [proven_row(digest)]
        self.server.analyzer=parser
        job=self.post("start",self.selector)[1]
        self.assertEqual(self.wait(job["jobId"])["status"],"complete")
        self.assertEqual(self.post("inventory")[1]["entries"][0]["teamMatchup"],["Team North","Team River"])
        self.server.local.matchups.forget()  # Represent a legacy evidence-only library.
        with patch.object(self.server.local,"fingerprint",side_effect=AssertionError("Home opened demo bytes")):
            with patch("bobby.scout_matchups.MAX_BACKFILL_ROWS",0):
                _,before=self.post("inventory")
                self.assertTrue(before["matchupsPending"])
                self.assertNotIn("teamMatchup",before["entries"][0])
            with patch.object(self.db,"read_matchup_evidence",wraps=self.db.read_matchup_evidence) as read:
                self.assertEqual(self.post("inventory")[1]["entries"][0]["teamMatchup"],["Team North","Team River"])
                self.assertEqual(self.post("inventory")[1]["entries"][0]["teamMatchup"],["Team North","Team River"])
                read.assert_called_once()
            # Durable, evidence-versioned metadata is reused on a restarted cache.
            self.server.local.matchups=MatchupCache(self.service)
            with patch.object(self.db,"read_matchup_evidence",side_effect=AssertionError("memo lost after restart")):
                self.assertEqual(self.post("inventory")[1]["entries"][0]["teamMatchup"],["Team North","Team River"])
        self.assertGreaterEqual(self.post("identify-teams",{"id":self.eid})[0],400)
        metrics=self.post("diagnostics")[1]
        self.assertEqual((metrics["parser_calls_this_session"],metrics["team_identifications_this_session"]),(1,0))

    def test_identify_only_when_requested_and_hint_never_marks_analyzed(self):
        matched={"teamMatchup":["Team North","Team River"],"atTick":250,"source":"verified_opening_freeze"}
        def fake(path, *, on_start):
            self.assertNotEqual(path,self.demo)
            self.assertEqual(path.read_bytes(),self.demo.read_bytes())
            on_start()
            return matched
        with patch("bobby.scout_server._run_identify_worker",side_effect=fake) as worker:
            row=self.post("inventory")[1]["entries"][0]
            self.assertTrue(row["canIdentifyTeams"])
            self.assertNotIn("teamMatchup",row)
            worker.assert_not_called()
            self.assertEqual(self.post("identify-teams",{"id":self.eid},token="f"*64)[0],403)
            self.assertEqual(self.post("identify-teams",{"id":str(self.demo)})[0],400)
            self.assertEqual(self.post("identify-teams",{"id":self.eid,"path":str(self.demo)})[0],400)
            worker.assert_not_called()
            status,result=self.post("identify-teams",{"id":self.eid})
            self.assertEqual(status,200)
            self.assertEqual(result["teamMatchup"],matched["teamMatchup"])
            self.assertEqual(result["identificationEvidence"]["atTick"],250)
            self.server.local.matchups=MatchupCache(self.service)
            self.assertEqual(self.post("identify-teams",{"id":self.eid})[1],result)
            row=self.post("inventory")[1]["entries"][0]
            self.assertEqual((row["status"],row["teamMatchup"]),("not_analyzed",matched["teamMatchup"]))
            self.assertEqual(self.post("storage")[1]["analyzedCount"],0)
            self.assertEqual(self.post("export-audit",{"mode":"verdicts"})[1]["review_labels"],[])
            self.demo.write_bytes(DEMO_MAGIC+b"different bytes at same path")
            self.assertGreaterEqual(self.post("identify-teams",{"id":self.eid})[0],400)
            self.assertNotIn("teamMatchup",self.post("inventory")[1]["entries"][0])
            worker.assert_called_once()
        diag=self.post("diagnostics")[1]
        self.assertEqual((diag["parser_calls_this_session"],diag["team_identifications_this_session"]),(0,1))
        self.assertEqual(self.calls,[])

    def test_incomplete_identification_reports_unknown(self):
        with patch("bobby.scout_server._run_identify_worker",return_value=None):
            self.assertEqual(self.post("identify-teams",{"id":self.eid}),
                             (200,{"teamMatchup":None,"identificationStatus":"unknown"}))
        row=self.post("inventory")[1]["entries"][0]
        self.assertEqual((row["status"],row["identificationStatus"]),("not_analyzed","unknown"))
        self.assertEqual(self.post("storage")[1]["analyzedCount"],0)
