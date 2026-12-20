"""Exact +10s setup observations are distinct from the existing +5s setup."""

import unittest

from bobby.scout_extract import _setup_snapshot


class SetupSnapshotTests(unittest.TestCase):
    target = 740  # freeze 100 + 10 * 64
    score = 1000
    roster = [{"id": str(i), "side": "CT" if i <= 5 else "T"} for i in range(1, 11)]

    def sample(self, *, tick=None, dead=(), unlabeled=()):
        return {p["id"]: {"tick": self.target if tick is None else tick,
                          "team_num": 3 if p["side"] == "CT" else 2,
                          "is_alive": p["id"] not in dead,
                          "last_place_name": None if p["id"] in unlabeled else "CTSpawn"}
                for p in self.roster}

    def result(self, indexed, *, side="CT", score=None, hit=None, coverage="observed"):
        contacts = {"coverage": {"damage": coverage},
                    "firstDamage": [] if hit is None else [{"tick": hit}, {"tick": hit}]}
        pins = {self.target: "Opening utility ends"}
        if hit is not None:
            pins[hit] = "First opposing damage"
        return _setup_snapshot(self.roster, side, indexed, target_tick=self.target,
                               score_tick=self.score if score is None else score,
                               contacts=contacts, pins=pins, map_name="de_dust2")

    def test_complete_snapshot_uses_observed_living_denominator_and_exact_pin(self):
        rows = self.sample(dead=("3", "5"))
        result = self.result({self.target: rows}, hit=731)
        self.assertEqual(result["status"], "observed")
        self.assertTrue(result["known"])
        self.assertEqual(result["offsetSeconds"], 10)
        self.assertEqual(result["targetTick"], result["sampleTick"])
        self.assertEqual(result["setup"], "3 CT Spawn")
        self.assertEqual(result["labels"], [{"callout": "CT Spawn", "nativeCallout": "CTSpawn", "count": 3}])
        self.assertEqual(result["moment"], "tick-740")
        self.assertEqual(result["counts"], {"roster": 5, "alive": 3, "dead": 2, "labeled": 3, "unknown": 0})
        self.assertEqual(result["firstOpposingDamage"],
                         {"relation": "before_snapshot", "tick": 731, "moment": "tick-731"})
        t = self.result({self.target: rows}, side="T")
        self.assertEqual(t["counts"]["alive"], 5)
        self.assertEqual(t["counts"]["dead"], 0)

    def test_no_labeled_claim_from_partial_rows_or_missing_labels(self):
        rows = self.sample(dead=("5",), unlabeled=("3",))
        del rows["1"]
        rows["2"]["team_num"] = 2
        result = self.result({self.target: rows})
        self.assertFalse(result["known"])
        self.assertEqual(result["reason"], "historical_side_snapshot_incomplete")
        self.assertEqual(result["setup"], "Unknown")
        self.assertEqual(result["counts"], {"roster": 5, "alive": 2, "dead": 1, "labeled": 1, "unknown": 2})
        self.assertEqual(len(result["labels"]), 1)
        self.assertEqual(result["sampleTick"], self.target)
        label_unverified = self.result({self.target: self.sample(unlabeled=("3",))})
        self.assertEqual(label_unverified["reason"], "incomplete_native_labels")
        self.assertEqual(label_unverified["status"], "unknown")
        self.assertEqual(label_unverified["counts"]["labeled"], 4)

    def test_strictly_live_and_exact_tick_required(self):
        rows = self.sample()
        for score in (self.target - 1, self.target):
            with self.subTest(score=score):
                result = self.result({self.target: rows}, score=score, hit=700)
                self.assertEqual(result["reason"], "score_at_or_before_snapshot")
                self.assertIsNone(result["moment"])
                self.assertIsNone(result["sampleTick"])
                self.assertIsNone(result["counts"]["alive"])
                self.assertEqual(result["firstOpposingDamage"]["relation"], "not_established")
        for no_exact_rows in ({self.target-1: rows},
                              {self.target: self.sample(tick=self.target-1)},
                              {self.target: {}}):
            result = self.result(no_exact_rows)
            self.assertEqual(result["reason"], "exact_snapshot_unavailable")
            self.assertIsNone(result["moment"])
            self.assertIsNone(result["sampleTick"])

    def test_damage_timing_is_factual_and_never_assumed_from_unreadable_contact(self):
        rows = {self.target: self.sample()}
        self.assertEqual(self.result(rows, hit=740)["firstOpposingDamage"]["relation"], "at_snapshot")
        self.assertEqual(self.result(rows, hit=800)["firstOpposingDamage"]["relation"], "after_snapshot")
        for coverage in ("none_observed", "unknown"):
            field = self.result(rows, hit=700, coverage=coverage)["firstOpposingDamage"]
            self.assertEqual(field, {"relation": "not_established", "tick": None, "moment": None})
        field = self.result(rows)["firstOpposingDamage"]
        self.assertEqual(field, {"relation": "not_established", "tick": None, "moment": None})

    def test_no_known_setup_if_all_players_on_side_recorded_dead(self):
        rows = self.sample(dead=("1", "2", "3", "4", "5"))
        result = self.result({self.target: rows})
        self.assertEqual(result["reason"], "no_living_players_in_snapshot")
        self.assertEqual(result["counts"]["dead"], 5)
        self.assertEqual(result["counts"]["alive"], 0)
        self.assertEqual(result["setup"], "Unknown")

