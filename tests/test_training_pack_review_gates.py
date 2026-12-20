import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bobby.dataset_store import DatasetError, DatasetStore
from bobby.training_pack_revision import rubric_provenance


DIGEST="2"*64


def packet(name="de_mirage", confidence=.85):
    return {"format":"cs2ai-studio-training-v2","schema_revision":1,"provenance":rubric_provenance(),
            "rounds":[{"demo_sha256":DIGEST,"round_number":1,"map_name":name,"replay_mode":"pistols",
                       "confidence":confidence,"verdict_status":"verified","evidence_ticks":[4806],
                       "evidence":{"first_gun_contact":{"tick":4813}},
                       "round_verdict":{"CT":{"primary_tactic":"anchor"}},
                       "annotations":[{"tick":4806,"side":"CT","players":["Player-5"],
                                       "player_states":{"players":[{"player":"Player-5","hp":999}]}}]}]}


class ReviewGateTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.lib=Path(self.tmp.name)/"library.sqlite3"
        self.store=DatasetStore(Path(self.tmp.name)/"datasets.sqlite3",library_path=self.lib)

    def test_agent_never_self_certifies_or_rewrites_telemetry(self):
        r=self.store.import_json(packet(),"ideas","agent")
        self.assertEqual(r["needs_review_count"],1)
        self.assertFalse(self.lib.exists())
        self.assertEqual(self.store.list_sets()[0]["needs_review_count"],1)
        overlay=self.store.round_overlay(DIGEST,1,"ideas",replay_mode="pistols")
        self.assertFalse(overlay["human_signed_off"])
        self.assertEqual(overlay["verdict_status"],"unverified")
        self.assertNotIn("player_states",overlay["annotations"][0])
        with self.store._db() as c:
            self.assertIsNone(c.execute("SELECT evidence_json FROM rounds").fetchone()[0])
        signed=self.store.record_human_review("ideas",DIGEST,1,"pistols",review_revision=overlay["review_revision"])
        self.assertTrue(signed["human_signed_off"])
        self.assertEqual(signed["review_status"],"needs_review")
        self.assertIn("polygon_revision_unverified",signed["review_reasons"])
        self.assertNotIn("confidence_below_threshold",signed["review_reasons"])
        self.store.clear_quarantine()
        self.assertEqual(self.store.export_pack(None,"ideas",profile="production")["rounds"],[])

    def test_legacy_route_and_prose_stay_archived_not_verified(self):
        row={"demo_sha256":DIGEST,"round_number":1,"map_name":"de_mirage",
             "routes":["Player-2 went A to mid"],"analysis":"unstructured game commentary",
             "evidence":{"zone_timings":"T -> B at unknown timestamp","first_contact":{"tick":4800}}}
        r=self.store.import_json(row,"historic","human")
        self.assertEqual({w["code"] for w in r["validation_warnings"]},
                         {"legacy_route_unmapped","legacy_prose_omitted"})
        prompt=self.store.export_pack(None,"historic")["rounds"][0]["evidence"]
        self.assertEqual(prompt["zone_timings"],[])
        self.assertNotIn("analysis",prompt)
        self.assertEqual(prompt["first_gun_contact"]["status"],"unknown")
        archive=self.store.export_pack(None,"historic",profile="archive")["rounds"][0]["evidence"]
        self.assertEqual(archive["first_contact"]["tick"],4800)
        self.assertEqual(archive["routes"],row["routes"])
        self.assertEqual(archive["analysis"],row["analysis"])

    def test_confidence_and_default_map_boundary(self):
        self.store.import_json(packet("de_anubis",.849999),"ideas","agent")
        signed=self.store.record_human_review("ideas",DIGEST,1,"pistols")
        self.assertIn("confidence_below_threshold",signed["review_reasons"])
        self.assertIn("map_unmapped",signed["review_reasons"])
        self.assertEqual(self.store.export_pack(None,"ideas")["rounds"][0]["evidence"]["zone_coverage"],"unmapped")
        with self.assertRaises(DatasetError):
            self.store.import_json(packet(confidence=True),"ideas","agent")
        with self.assertRaises(DatasetError):
            self.store.import_json(packet(confidence="0.85"),"ideas","agent")

    def test_replaced_member_invalidates_signoff_and_stale_review(self):
        payload=packet()
        self.store.import_json(payload,"ideas","agent")
        initial=self.store.round_overlay(DIGEST,1,"ideas",replay_mode="pistols")["review_revision"]
        self.store.record_human_review("ideas",DIGEST,1,"pistols",review_revision=initial)
        signed_rev=self.store.round_overlay(DIGEST,1,"ideas",replay_mode="pistols")["review_revision"]
        self.store.import_json(payload,"ideas","agent")
        self.assertTrue(self.store.round_overlay(DIGEST,1,"ideas")["human_signed_off"])
        changed=copy.deepcopy(payload)
        changed["rounds"][0]["round_verdict"]["CT"]["summary_note"]="reviewed separately"
        self.store.import_json(changed,"ideas","agent",conflict_mode="replace_set_rounds")
        self.assertFalse(self.store.round_overlay(DIGEST,1,"ideas")["human_signed_off"])
        with self.assertRaisesRegex(DatasetError,"round changed"):
            self.store.record_human_review("ideas",DIGEST,1,"pistols",review_revision=signed_rev)

    def test_production_rechecks_native_source_map_revision_and_split(self):
        trusted=({"first_gun_contact":{"tick":4806}},
                 [{"player":"Player-5","number":5,"side":"CT"}],{4806},"a")
        with patch("bobby.training_pack_ingest.REVIEWED_POLYGONS",{"de_mirage":"reviewed-fixture-only"}), \
             patch.object(DatasetStore,"_native_review_source",return_value=trusted) as native:
            payload=packet()
            other=copy.deepcopy(payload["rounds"][0])
            other["round_number"]=13
            payload["rounds"].append(other)
            self.store.import_json(payload,"ideas","agent")
            self.store.set_split(DIGEST,1,"train_fewshot")
            with self.assertRaisesRegex(DatasetError,"same recording"):
                self.store.set_split(DIGEST,13,"golden_eval")
            self.store.record_human_review("ideas",DIGEST,1,"pistols")
            eval_pack=packet()
            eval_digest="3"*64
            eval_pack["rounds"][0]["demo_sha256"]=eval_digest
            eval_pack["rounds"][0]["round_number"]=13
            self.store.import_json(eval_pack,"ideas","agent")
            self.store.set_split(eval_digest,13,"golden_eval")
            self.store.record_human_review("ideas",eval_digest,13,"pistols")
            exported=self.store.export_pack(None,"ideas",profile="production")["rounds"]
            evaluated=self.store.export_pack(None,"ideas","golden_eval",profile="production")["rounds"]
            self.assertEqual([r["round_number"] for r in exported],[1])
            self.assertEqual([r["round_number"] for r in evaluated],[13])
            with self.assertRaisesRegex(DatasetError,"train_fewshot or golden_eval"):
                self.store.export_pack(None,"ideas","unassigned",profile="production")
            self.assertEqual(len(exported),1)
            self.assertEqual(exported[0]["evidence"]["first_gun_contact"]["tick"],4806)
            native.return_value=(*trusted[:3],"changed")
            self.assertEqual(self.store.export_pack(None,"ideas",profile="production")["rounds"],[])
        self.assertEqual(self.store.export_pack(None,"ideas",profile="production")["rounds"],[])
