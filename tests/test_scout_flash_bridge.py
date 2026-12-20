"""Independent plaintext JSON bridge contract tests."""

from copy import deepcopy
from dataclasses import replace
import json
import unittest

from bobby.scout_extract import _EVENT_NAMES, _read_scout_events
from bobby.scout_flash import (
    bind_opening_flash_moments, bridge_flash_impacts, native_flash_tags, plan_opening_flashes,
)
from bobby.scout_flash import NativeStream, Scope, reduce_flash_impact


HASH = "e" * 64
SCOPE = Scope(HASH, 100, 1, 200, 500, opening_end_tick=300)
ROSTER = [{"id": "100", "side": "CT"}, {"id": "200", "side": "CT"}, {"id": "300", "side": "T"}]


def demo_stream(name, rows):
    return NativeStream(name, HASH, 100, "demo", rows)


def det(entity, tick=250):
    return {"tick":tick, "entityid":entity, "user_steamid":"100", "user_team_num":3, "is_warmup_period":False}


def blind(entity, victim="300", team=2, duration=2.0, tick=250):
    return {"tick":tick, "entityid":entity, "attacker_steamid":"100", "attacker_team_num":3,
            "user_steamid":victim, "user_team_num":team, "blind_duration":duration,
            "is_warmup_period":False}


def fixture(ticks=None):
    ticks = [250, 250] if ticks is None else ticks
    item = {"item":"Flashbang", "player":"Fixture CT", "side":"CT", "player_id":"100",
            "detonated":True,"detonationTick":ticks[0],"thrown":True,"throwTick":248,
            "evidenceMoments":{"throwTick":"tick-248","detonationTick":f"tick-{ticks[0]}"},
            "evidence":{"effect":[{"source":"flashbang_detonate","tick":t} for t in ticks],
                        "throw":{"source":"weapon_fire","ticks":[248]}}}
    return {
        "round":1, "utility":[item],
        "teamOptions":[{"side":"CT","utility":[deepcopy(item)]},{"side":"T","utility":[]}],
        "moments":[{"id":"tick-248","tick":248},{"id":"tick-250","tick":250}],
        "source":{"demoSha256":HASH,"liveMatchStartTick":100,"tickClock":"demo",
                  "freezeEndTick":200,"roundEndTick":500,"openingEndTick":300},
    }


def project(row, detonations, blinds, *, tags=True):
    dets=demo_stream("flashbang_detonate",detonations)
    hits=reduce_flash_impact(SCOPE,ROSTER,dets,demo_stream("player_blind",blinds))
    return bridge_flash_impacts(row,SCOPE,hits,native_flash_tags(SCOPE,dets) if tags else None)


class BridgeTest(unittest.TestCase):
    def test_plan_adds_only_positive_pins_and_requires_exact_position_sample(self):
        dto=fixture()
        window={"freezeEndTick":200,"roundEndTick":300,"liveMatchStartTick":100,
                "roundNumber":1,"tickRate":64}
        utility={"CT":dto["utility"],"T":[]}
        events={"flashbang_detonate":[det(11),det(22)],
                "player_blind":[blind(11),blind(22,victim="200",team=3)]}
        projected,coverage,pins=plan_opening_flashes(events,ROSTER,window,HASH,utility)
        self.assertEqual([*pins],[250])
        self.assertIn("2 recorded flash detonations",pins[250])
        self.assertEqual(coverage["boundEffectEntries"],2)
        refs=projected["CT"][0]["flashImpacts"]
        self.assertTrue(all(x["moment"] is None for x in refs))
        bind_opening_flash_moments(projected,{249:[{"id":"100"}],250:[]},pins)
        self.assertTrue(all(x["moment"] is None for x in refs))
        bind_opening_flash_moments(projected,{250:[{"id":"100"}]},pins)
        self.assertEqual([x["moment"] for x in refs],["tick-250","tick-250"])
        self.assertEqual(projected["CT"][0]["evidence"],utility["CT"][0]["evidence"])
        none,_,no_pins=plan_opening_flashes({"flashbang_detonate":events["flashbang_detonate"]},
                                            ROSTER,window,HASH,utility)
        self.assertEqual(no_pins,{})
        self.assertTrue(all(x["status"]=="unknown" for x in none["CT"][0]["flashImpacts"]))

    def test_core_batch_missing_blind_keeps_old_events_without_retry(self):
        class Frame:
            def to_dict(self, shape):
                return [] if shape == "records" else None
        class Decoder:
            def __init__(self):
                self.calls=[]
            def parse_events(self, names, *, player, other):
                self.calls.append((names,player,other))
                return [("weapon_fire",Frame()),("flashbang_detonate",Frame())]
        d=Decoder()
        result=_read_scout_events(d,["game_time"])
        self.assertEqual(len(d.calls),1)
        self.assertIn("player_blind",d.calls[0][0])
        self.assertEqual(d.calls[0][1],["team_num","last_place_name"])
        self.assertIn("weapon_fire",result)
        self.assertNotIn("player_blind",result)

    def test_rejected_optional_core_request_falls_back_to_legacy(self):
        class Decoder:
            def __init__(self):
                self.calls=[]
            def parse_events(self,names,**kwargs):
                self.calls.append(names)
                if "player_blind" in names:
                    raise RuntimeError("Older decoder cannot read optional event")
                return []
        d=Decoder()
        self.assertEqual(_read_scout_events(d,[]),{})
        self.assertEqual(d.calls[1],_EVENT_NAMES)

    def test_legacy_dto_cannot_attest_a_single_obvious_candidate(self):
        row=fixture([250])
        result=project(row,[det(11)],[blind(11)],tags=False)
        self.assertEqual(result["utility"],row["utility"])
        self.assertEqual(result["flashImpactCoverage"],
                         {"status":"unavailable","reason":"no_native_entity_tags"})

    def test_same_actor_same_tick_stays_two_refs_after_json_roundtrip(self):
        row=fixture()
        result=json.loads(json.dumps(project(row,[det(11),det(22)],
            [blind(11),blind(22,victim="200",team=3,duration=.3)])))
        effects=result["utility"][0]["flashImpacts"]
        self.assertEqual([x["effectRef"] for x in effects],["flash-effect-1","flash-effect-2"])
        self.assertEqual([x["moment"] for x in effects],["tick-250","tick-250"])
        self.assertEqual([x["confirmedCounts"] for x in effects],[
            {"enemy":1,"teammate":0,"self":0},{"enemy":0,"teammate":1,"self":0}])
        self.assertEqual(result["teamOptions"][0]["utility"][0]["flashImpacts"], effects)
        self.assertEqual(result["utility"][0]["throwTick"],248)
        self.assertEqual(result["utility"][0]["evidence"],row["utility"][0]["evidence"])
        encoded=json.dumps(effects)
        for forbidden in ("entityId","throwerId","victimId","ordinal","demoSha256","throwTick"):
            self.assertNotIn(forbidden,encoded)

    def test_unknown_recording_with_exact_detonation_pin_keeps_null_counts(self):
        result=project(fixture([250]),[det(123)],None)
        impact,=result["utility"][0]["flashImpacts"]
        self.assertEqual(impact["status"],"unknown")
        self.assertEqual(impact["moment"],"tick-250")
        self.assertEqual(impact["confirmedCounts"],{"enemy":None,"teammate":None,"self":None})

    def test_nearest_release_and_wrong_native_tick_cannot_create_effect(self):
        row=fixture([251])  # Nearby flash tick, not a valid association.
        result=project(row,[det(11,tick=250)],[blind(11)])
        self.assertNotIn("flashImpacts",result["utility"][0])
        self.assertEqual(result["flashImpactCoverage"]["status"],"unavailable")
        row=fixture([250])
        # This superficially plausible marker has the wrong tick.
        row["moments"]=[{"id":"tick-250","tick":249},{"id":"tick-248","tick":248}]
        p,=project(row,[det(11)],[blind(11)])["utility"][0]["flashImpacts"]
        self.assertIsNone(p["moment"])
        self.assertEqual(p["detonationTick"],250)

    def test_wrong_epoch_and_duplicate_raw_attestation_are_not_assigned(self):
        row=fixture([250])
        row["utility"][0]["flashImpacts"]=[{"effectRef":"stale","entityId":123}]
        row["source"]["liveMatchStartTick"]=99
        a=project(row,[det(11)],[blind(11)])
        self.assertNotIn("flashImpacts",a["utility"][0])
        self.assertEqual(a["flashImpactCoverage"]["reason"],"scope_mismatch")
        row["source"]["liveMatchStartTick"]=100
        b=project(row,[det(11),det(11)],[blind(11)])
        self.assertNotIn("flashImpacts",b["utility"][0])

    def test_duplicate_legacy_group_prevents_attachment_in_all_views(self):
        dto=fixture([250])
        dto["utility"].append(deepcopy(dto["utility"][0]))
        result=project(dto,[det(11)],[blind(11)])
        self.assertEqual(result["flashImpactCoverage"]["duplicateUtilityBindings"],1)
        self.assertNotIn("flashImpacts",result["teamOptions"][0]["utility"][0])

    def test_out_of_opening_window_and_cross_epoch_tags_are_not_used(self):
        row=fixture([301])
        a=project(row,[det(11,tick=301)],[blind(11,tick=301)])
        self.assertNotIn("flashImpacts",a["utility"][0])
        row=fixture([250])
        dets=demo_stream("flashbang_detonate",[det(11)])
        hits=reduce_flash_impact(SCOPE,ROSTER,dets,demo_stream("player_blind",[blind(11)]))
        tag,=native_flash_tags(SCOPE,dets)
        wrong=replace(tag,recording_scope=(HASH,98,"demo",1))
        result=bridge_flash_impacts(row,SCOPE,hits,[wrong])
        self.assertEqual(result["flashImpactCoverage"]["reason"],"no_native_entity_tags")


if __name__=="__main__":
    unittest.main()
