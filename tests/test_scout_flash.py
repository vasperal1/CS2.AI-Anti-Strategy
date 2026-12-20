"""Synthetic acceptance tests for the standalone flash reducer."""

from dataclasses import replace
import math
import unittest

from bobby.scout_flash import NativeStream, Scope, reduce_flash_impact


HASH = "a" * 64
SCOPE = Scope(HASH, 100, 4, 200, 500)
ROSTER = [
    {"id": "100", "side": "CT"},
    {"id": "200", "side": "CT"},
    {"id": "300", "side": "T"},
    {"id": "400", "side": "T"},
]


def det(tick=250, entity=11, player=100, side=3, **extra):
    return {"tick": tick, "entityid": entity, "user_steamid": str(player),
            "user_team_num": side, "is_warmup_period": False, **extra}


def blind(tick=250, entity=11, thrower=100, victim=300, a_side=3, v_side=2, seconds=2.75, **extra):
    return {"tick": tick, "entityid": entity, "attacker_steamid": str(thrower),
            "user_steamid": str(victim), "attacker_team_num": a_side, "user_team_num": v_side,
            "blind_duration": seconds, "is_warmup_period": False, **extra}


def stream(name, rows, *, digest=HASH, epoch=100, clock="demo"):
    return NativeStream(name, digest, epoch, clock, rows)


def run(detonations, blinds, scope=SCOPE):
    return reduce_flash_impact(scope, ROSTER, stream("flashbang_detonate", detonations),
                               stream("player_blind", blinds))


class FlashImpactTest(unittest.TestCase):
    def test_repeated_same_victim_counts_once_and_keeps_refs(self):
        result = run([det()], [blind(), blind(), blind(victim=200, v_side=3, seconds=.6),
                               blind(victim=100, v_side=3, seconds=.45)])
        row, = result["flashes"]
        self.assertEqual(row["status"], "observed")
        self.assertEqual(row["confirmedCounts"], {"enemy": 1, "teammate": 1, "self": 1})
        enemy, = [x for x in row["recipients"] if x["relation"] == "enemy"]
        self.assertEqual(enemy["reportedDurationSeconds"], 2.75)
        self.assertEqual(enemy["blindSourceOrdinals"], [0, 1])

    def test_same_tick_same_actor_separate_grenade_ids_and_id_reuse(self):
        rows = run([det(), det(entity=12), det(tick=251)],
                   [blind(victim=300), blind(entity=12,victim=400),
                    blind(tick=251,victim=200,v_side=3)])["flashes"]
        self.assertEqual([x["detonationTick"] for x in rows], [250,250,251])
        self.assertEqual([x["entityId"] for x in rows], [11,12,11])
        self.assertEqual([x["recipients"][0]["victimId"] for x in rows], ["300","400","200"])

    def test_duplicate_detonation_key_not_resolved_by_matching_victim(self):
        outcome = run([det(), det()], [blind()])
        row, = outcome["flashes"]
        self.assertEqual(row["status"], "ambiguous")
        self.assertEqual(row["confirmedCounts"], {"enemy":None, "teammate":None, "self":None})
        self.assertEqual(row["detonationSourceOrdinals"], [0,1])
        self.assertEqual(outcome["unlinkedBlindRows"], 1)

    def test_no_hit_rows_empty_or_unavailable_are_unknown_never_misses(self):
        for rows in ([], None):
            with self.subTest(rows=rows):
                result = run([det()],rows)
                row, = result["flashes"]
                self.assertEqual(result["blindStream"], "empty" if rows == [] else "unavailable")
                self.assertEqual(row["status"], "unknown")
                self.assertIsNone(row["confirmedCounts"]["enemy"])
                self.assertEqual(row["recipients"], [])

    def test_native_blinds_without_a_detonation_stream_stay_unattributed(self):
        result = run([], [blind()])
        self.assertEqual(result["detonationStream"], "empty")
        self.assertEqual(result["blindStream"], "read")
        self.assertEqual(result["unlinkedBlindRows"], 1)
        self.assertEqual(result["flashes"], [])

    def test_wrong_scope_blinds_do_not_attach_matching_native_values(self):
        for change in ({"clock":"server"}, {"digest":"c"*64}, {"epoch":99}):
            rec = reduce_flash_impact(SCOPE,ROSTER,stream("flashbang_detonate",[det()]),
                                     stream("player_blind",[blind()],**change))
            row, = rec["flashes"]
            self.assertEqual(rec["blindStream"],"scope_mismatch")
            self.assertEqual(row["status"],"unknown")
            self.assertIsNone(row["confirmedCounts"]["enemy"])
        rec = reduce_flash_impact(SCOPE,ROSTER,stream("flashbang_detonate",[det()],epoch=99),
                                 stream("player_blind",[blind()]))
        self.assertEqual(rec["detonationStream"],"scope_mismatch")
        self.assertEqual(rec["flashes"],[])

    def test_exact_join_and_native_historical_sides_no_inferred_repair(self):
        for b in (blind(tick=249), blind(entity=12), blind(thrower=200),
                  blind(entity=None), blind(v_side=3), blind(victim=999),
                  blind(match_epoch_tick=99), blind(tick_clock="server"),
                  blind(seconds=float("nan")), blind(seconds=0), blind(seconds=10**1000)):
            with self.subTest(blind={k:v for k,v in b.items() if k!="blind_duration"}):
                result = run([det()],[b])
                row, = result["flashes"]
                self.assertEqual(result["unlinkedBlindRows"], 1)
                self.assertIsNone(row["confirmedCounts"]["enemy"])
                self.assertFalse(row["recipients"])

    def test_repeated_reported_durations_conflict_not_averaged(self):
        row, = run([det()],[blind(seconds=.5),blind(seconds=3)])["flashes"]
        self.assertEqual(row["status"],"partial")
        self.assertEqual(row["confirmedCounts"]["enemy"], 1)
        self.assertIsNone(row["recipients"][0]["reportedDurationSeconds"])
        self.assertEqual(row["unresolvedBlindOrdinals"],[0,1])

    def test_effect_window_boundaries_not_warmup_or_later(self):
        scope=replace(SCOPE,opening_end_tick=350)
        results=run([det(tick=199),det(tick=200),det(tick=350),det(tick=351)],
                    [blind(tick=199),blind(tick=200),blind(tick=350),blind(tick=351)],scope)
        self.assertEqual([r["detonationTick"] for r in results["flashes"]],[200,350])
        self.assertEqual([r["confirmedCounts"]["enemy"] for r in results["flashes"]],[1,1])
        raw=blind()
        raw["is_warmup_period"]=True
        row,=run([det()],[raw])["flashes"]
        self.assertIsNone(row["confirmedCounts"]["enemy"])

    def test_wrong_stream_type_and_invalid_exact_window_are_rejected(self):
        rec=reduce_flash_impact(SCOPE,ROSTER,stream("hegrenade_detonate",[det()]),
                               stream("player_blind",[blind()]))
        self.assertEqual(rec["detonationStream"],"scope_mismatch")
        with self.assertRaises(ValueError):
            run([det()],[blind()],replace(SCOPE,opening_end_tick=501))


if __name__ == "__main__":
    unittest.main()
