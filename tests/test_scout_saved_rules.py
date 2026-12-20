"""Batch 5.1: read-only native rule inputs, lossless split and decoder-free refresh."""
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from bobby import scout_extract as sx
from bobby.scout_saved_rules import (capture_rules, join_report, refresh_report_findings,
                                     remember_setup, split_report)
from bobby.scout_server import _without_batch1


def sample():
    # Same ten roster IDs and native fields used by the parser, no binary input.
    roster = [{"id":str(i), "label":"P"+str(i), "team":"A" if i<6 else "B",
               "side":"T" if i<6 else "CT"} for i in range(1, 11)]
    freeze, end, rate = 640, 3200, 64
    pins = {freeze,freeze+5*rate,freeze+10*rate,end}
    ticks = list(range(freeze, end+1, rate))
    idx = {t:{p["id"]:{"steamid":p["id"],"tick":t,"team_num":2 if p["side"]=="T" else 3,
                         "is_alive":True,"last_place_name":"Middle" if p["side"]=="T" else "BombsiteA",
                         "X":200,"Y":400,"Z":20} for p in roster} for t in ticks}
    src = {"mapName":"de_mirage","roundPhase":"regulation_buy","roundNumber":2,"patchVersion":14196,
           "freezeEndTick":freeze,"roundEndTick":end,"tickRate":rate,"positionSampleStepTicks":rate}
    contact = {"coverage":{"damage":"unknown","kill":"unknown"},"firstDamage":[],"firstKill":[]}
    views = []
    for side in ("CT","T"):
        setup, known, summary, sample = sx._opening_labels(roster,side,idx,freeze=freeze,
                            score=end,rate=rate,map_name="de_mirage",repeated=False)
        snap = sx._setup_snapshot(roster,side,idx,target_tick=freeze+10*rate,score_tick=end,
                                  contacts=contact,pins=pins,map_name="de_mirage")
        views.append({"side":side,"setup":setup,"known":known,"summary":summary,
                      "openingPositionSample":sample,"openingSetupRule":None,"setupSnapshots":[snap]})
    row = {"id":"abc:r2","round":2,"source":src,"roster":roster,"teamOptions":views,
           "moments":[{"id":f"tick-{t}","tick":t,"players":[]} for t in sorted(pins)],
           "routes":sx._routes(roster,idx,ticks,map_name="de_mirage"),
           "contacts":contact,"plant":None,"plantEvidenceCoverage":{"status":"none_observed"},
           "tacticalAddedMomentIds":[],**views[0]}
    with capture_rules() as c:
        remember_setup(row,pins,False)
        sx._attach_tactical(row,roster,ticks,idx,None,14196,awp_holders_by_side={"T":[],"CT":["6"]})
    return {"rounds":[row],"mode":"regulation"}, c


def wire_roundtrip(obj):
    return json.loads(json.dumps(obj, allow_nan=False))


class SavedRulesTests(unittest.TestCase):
    def test_codec_and_rules_are_independent_and_open_never_decodes_a_demo(self):
        payload,c = sample()
        e,f = map(wire_roundtrip,split_report(payload,c))
        self.assertNotIn("tactics",e["report"]["rounds"][0])
        self.assertNotIn("summary",e["report"]["rounds"][0]["teamOptions"][0])
        self.assertNotIn("roster",f["rounds"][0]["fields"])
        public = join_report(e,f)
        self.assertEqual(public,payload)
        self.assertNotIn("frames",public["rounds"][0])
        with (patch.object(sx,"_snapshot_rows",side_effect=AssertionError("decoder called")),
              patch.object(sx,"extract_scout_rounds",side_effect=AssertionError("parser called"))):
            self.assertEqual(refresh_report_findings(e),f)
            from bobby import scout_tactics
            original = scout_tactics.classify_round
            def new_rules(**kw):
                return {**original(**kw),"primaryLabel":"Changed: "+kw["side"]}
            with patch.object(scout_tactics,"classify_round",side_effect=new_rules):
                regenerated=join_report(e,refresh_report_findings(e))
            self.assertEqual([v["tactics"]["primaryLabel"] for v in regenerated["rounds"][0]["teamOptions"]],
                             ["Changed: CT","Changed: T"])
            self.assertNotEqual(regenerated,payload)
            self.assertEqual(join_report(e,f),payload)

    def test_pruned_coverage_not_resurrected(self):
        payload,c=sample()
        trimmed=_without_batch1(payload)
        self.assertIsNotNone(trimmed)
        e,f=split_report(trimmed,c)
        self.assertEqual(join_report(e,refresh_report_findings(e)),trimmed)
        self.assertEqual(join_report(e,f),trimmed)

    def test_unknown_format_and_missing_recipe_require_explicit_rescout(self):
        payload,c=sample()
        e,f=split_report(payload,{})
        self.assertEqual(join_report(e,f),payload)
        with self.assertRaisesRegex(ValueError,"Re-scout"):refresh_report_findings(e)
        e,_=split_report(payload,c)
        e["inputs"]["rounds"].clear()
        with self.assertRaisesRegex(ValueError,"Re-scout"):refresh_report_findings(e)

    def test_capture_contexts_isolated(self):
        with capture_rules() as first:
            with capture_rules() as second:
                remember_setup({"id":"inner"},[1,2],True)
            remember_setup({"id":"outer"},[3,4],False)
        remember_setup({"id":"outside"},[],False)
        self.assertEqual(set(first["rounds"]),{"outer"})
        self.assertEqual(set(second["rounds"]),{"inner"})

    @unittest.skipUnless(os.environ.get("BOBBY_TEST_REGULATION_MIRAGE"), "set real Mirage validation fixture")
    def test_real_both_modes_recompute_without_demo(self):
        from bobby.scout_server import _recording_payload
        path=Path(os.environ["BOBBY_TEST_REGULATION_MIRAGE"])
        for mode in ("pistols","regulation"):
            with self.subTest(mode=mode):
                with capture_rules() as c:
                    rows=sx.extract_scout_rounds(path, mode=mode)
                payload=_recording_payload(rows,rows[0]["source"]["demoSha256"],"fixture.dem",None,
                                           strict_map=True,mode=mode)
                e,f=map(wire_roundtrip,split_report(payload,c))
                self.assertEqual(join_report(e,f),payload)
                with patch.object(sx,"_snapshot_rows",side_effect=AssertionError("decoder called")):
                    self.assertEqual(join_report(e,refresh_report_findings(e)),payload)
