"""Review scope filters affect listing only; exact flag keys and exports survive."""
import unittest
from unittest.mock import patch

from bobby.scout_saved_rules import split_report
from test_scout_batch_http import fixture_round
import test_scout_local_service as fixture


class ReviewMapFilters(unittest.TestCase):
    setUp=fixture.LocalHTTP.setUp
    post=fixture.LocalHTTP.post

    def put(self, key, char, *, catalog=True):
        digest=char*64
        rnd=fixture_round(1)
        for point in rnd["moments"]:
            point["id"]=f"tick-{point['tick']}"
        point=rnd["moments"][0]
        rnd["source"]["demoSha256"]=digest
        rnd["openingMoment"]=point["id"]
        view=rnd["teamOptions"][1]
        view["tactics"]={
            "side":"T","confidence":"partial","primaryLabel":"Uncertain approach",
            "anchorTick":point["tick"],"anchorMoment":point["id"],
            "lurk":{"playerId":"sample","player":"Example","tick":point["tick"],
                    "moment":point["id"],"distanceVerified":False},
            "lurkCoverage":"partial",
        }
        payload={"demoSha256":digest,"recording":{"sha256":digest,"mapKey":key,"sourceName":"example.dem"},
                 "sourceName":"example.dem","mapKey":key,"rounds":[rnd],"mode":"pistols"}
        evidence,findings=split_report(payload)
        local=self.server.local
        self.db.save_analysis(digest,**local.versions("pistols"),rules_version=local.rules,
                              evidence=evidence,findings=findings,map_name=key if catalog else None)
        return digest

    def test_hidden_maps_and_exact_map_are_filtered_before_paging(self):
        # Lock ordering interval so the first two flags in unfiltered pages
        # really are from an unaudited map, not wall-clock dependent.
        with patch("bobby.scout_storage._now",return_value=10):
            self.put("de_cache","1")
            self.put("de_mirage","2")
            self.put("de_anubis","3")
            self.put("de_ancient","4",catalog=False)
        _,old=self.post("review-queue",{"filter":"unsure","limit":1})
        self.assertEqual(old["items"][0]["map_name"],"de_cache")
        self.assertEqual(old["total_count"],8)
        _,one=self.post("review-queue",{"filter":"unsure","hide_unaudited":True,"limit":1})
        self.assertEqual(one["items"][0]["map_name"],"de_mirage")
        self.assertEqual((one["total_count"],one["next_offset"]),(4,1))
        _,two=self.post("review-queue",{"filter":"unsure","hide_unaudited":True,"limit":3,"offset":1})
        self.assertEqual(two["total_count"],4)
        self.assertIsNone(two["next_offset"])
        keys={(r["demo_sha256"],r["rule_key"],r["target_tick"]) for r in one["items"]+two["items"]}
        self.assertEqual(len(keys),4)  # Same-tick UI grouping never merges flags.
        self.assertEqual(old["demos"],one["demos"])
        self.assertEqual({r["map_name"]:r["audited"] for r in one["maps"]},
                         {"de_mirage":True,"de_ancient":True,"de_dust2":True,"de_cache":False,"de_anubis":False})
        _,map_only=self.post("review-queue",{"filter":"lurk","map_name":"de_ancient"})
        self.assertEqual([r["map_name"] for r in map_only["items"]],["de_ancient"])  # Old catalog has no map.
        _,empty=self.post("review-queue",{"map_name":"de_anubis","hide_unaudited":True})
        self.assertEqual((empty["items"],empty["total_count"],empty["next_offset"]),([],0,None))
        self.assertFalse(self.calls)

    def test_filtered_scope_is_not_crowded_out_by_other_map_catalog(self):
        with patch("bobby.scout_storage._now",return_value=10):
            self.put("de_cache","1")
            self.put("de_ancient","2")
        with patch("bobby.scout_local.MAX_REVIEW_COVERAGES",1):
            _,exact=self.post("review-queue",{"map_name":"de_ancient"})
        self.assertEqual({r["map_name"] for r in exact["items"]},{"de_ancient"})
        self.assertEqual([r["map_name"] for r in exact["demos"]],["de_cache"])
        self.assertFalse(exact["truncated"])
        self.assertTrue(exact["demos_truncated"])

    def test_reviewed_defaults_keep_all_notes_and_filters_do_not_gate_open_save_or_export(self):
        self.put("de_cache","1")
        _,queue=self.post("review-queue",{"map_name":"de_cache"})
        item=queue["items"][0]
        target={k:item[k] for k in ("demo_sha256","coverage_key","round_number","rule_key","target_tick")}
        status,saved=self.post("review-save",dict(target,verdict="correct",note="Private verification"))
        self.assertEqual(status,200)
        _,included=self.post("review-queue",{"filter":"reviewed"})
        self.assertEqual([r["note"] for r in included["items"]],["Private verification"])
        _,hidden=self.post("review-queue",{"filter":"reviewed","hide_unaudited":True})
        self.assertEqual(hidden["items"],[])
        self.assertEqual(self.post("export-audit",{"mode":"verdicts"})[1]["review_labels"],[saved["label"]])
        status,opened=self.post("review-queue",dict(target,action="open"))
        self.assertEqual(status,200)
        self.assertEqual(opened["target_tick"],item["target_tick"])
        self.assertEqual(self.post("review-queue",dict(target,action="open",hide_unaudited=True))[0],400)
        self.assertEqual(self.post("review-save",dict(target,verdict="correct",map_name="de_cache"))[0],400)
        self.assertFalse(self.calls)

    def test_strict_option_validation_and_existing_token_guard(self):
        for bad in ({"map_name":"all"},{"map_name":"Ancient"},{"map_name":None},
                    {"map_name":["de_ancient"]},{"map_name":"de_ancient/"},
                    {"hide_unaudited":0},{"hide_unaudited":"true"},{"hide_unaudited":None}):
            self.assertEqual(self.post("review-queue",bad)[0],400,bad)
        self.assertEqual(self.post("review-queue",{"map_name":"de_ancient","hide_unaudited":True},token="b"*64)[0],403)
