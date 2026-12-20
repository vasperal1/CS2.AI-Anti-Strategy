"""Round-level correctness and relational invariants, using synthetic input."""

import json
from pathlib import Path
import sqlite3
import unittest

from bobby.store import connect, ingest, report


FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "synthetic_mirage.json"


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.db = connect(":memory:")
        self.addCleanup(self.db.close)
        self.data = json.loads(FIXTURE.read_bytes())
        self.rounds = self.data["rounds"]

    def test_round_not_player_is_the_counting_unit(self):
        ingest(self.db, self.data)
        result = report(self.db)
        expected = dict(eligible_rounds=4, classified_rounds=3, observed_rounds=2,
                        not_observed_rounds=1, unknown_rounds=1,
                        site_plants=1, observed_then_plant=1)
        self.assertEqual({k: result[k] for k in expected}, expected)
        rows = result["evidence"]
        self.assertEqual([r["status"] for r in rows],
                         ["observed", "observed", "unknown", "not_observed"])
        self.assertEqual(len(rows[0]["routes"]), 2)
        self.assertEqual(rows[0]["plant"], {"site": "B", "tick": 3200, "player_id": "nova"})
        self.assertIsNone(rows[1]["plant"])
        self.assertEqual(rows[3]["plant"]["site"], "A")

    def test_missing_side_evidence_never_means_negative(self):
        # Remove both the explicit unknown and one of two negative assessments.
        self.rounds[2]["routes"].pop(0)
        self.rounds[3]["routes"].pop(0)
        ingest(self.db, self.data)
        result = report(self.db)
        self.assertEqual(result["not_observed_rounds"], 0)
        self.assertEqual(result["unknown_rounds"], 2)
        self.assertEqual(report(self.db, side="CT")["unknown_rounds"], 4)
        self.assertEqual(report(self.db, site="A")["observed_rounds"], 1)

    def test_exact_round_selection_never_counts_duplicates(self):
        ingest(self.db, self.data)
        pair = report(self.db, round_numbers=[2, 1, 1])
        self.assertEqual(pair["round_numbers"], [1, 2])
        self.assertEqual(pair["eligible_rounds"], 2)
        self.assertEqual(pair["observed_rounds"], 2)
        self.assertEqual(pair["observed_then_plant"], 1)
        self.assertEqual(report(self.db, round_numbers=[])["eligible_rounds"], 0)
        for invalid in ([True], [0], [1.25], "13"):
            with self.subTest(selection=invalid), self.assertRaises(ValueError):
                report(self.db, round_numbers=invalid)

    def test_filters_and_same_round_number_across_demos(self):
        ingest(self.db, self.data)
        self.data["demo"] = {"id": "synthetic-second", "map_name": "de_test"}
        self.rounds[0]["plant"] = None
        ingest(self.db, self.data)
        self.assertEqual(report(self.db)["eligible_rounds"], 8)
        self.assertEqual(report(self.db, "de_mirage")["site_plants"], 1)
        self.assertEqual(report(self.db, "de_test")["site_plants"], 0)
        self.assertEqual(report(self.db, "de_missing")["evidence"], [])
        self.assertEqual(self.db.execute("SELECT count(*) FROM player").fetchone()[0], 3)
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_late_or_simultaneous_approach_is_not_before_a_plant(self):
        for tick in (1600, 1700):
            with self.subTest(tick=tick):
                self.data["demo"] = {"id": str(tick), "map_name": f"test-{tick}"}
                self.rounds[0]["plant"]["tick"] = tick
                ingest(self.db, self.data)
                result = report(self.db, f"test-{tick}")
                self.assertEqual(result["site_plants"], 1)
                self.assertEqual(result["observed_then_plant"], 0)

    def test_clock_and_replay_windows_preserved_without_conversion(self):
        self.rounds[0]["tick_clock"] = "server"
        self.rounds[1].pop("tick_clock")
        ingest(self.db, self.data)
        first, second = report(self.db)["evidence"][:2]
        self.assertEqual(first["tick_clock"], "server")
        self.assertEqual(second["tick_clock"], "demo")
        self.assertEqual((first["start_tick"], first["end_tick"]), (0, 5999))
        self.assertEqual({(r["player_id"], r["start_tick"], r["end_tick"])
                          for r in first["routes"]},
                         {("rook", 1700, 2100), ("nova", 1900, 2400)})

    def test_repeat_ignores_order_but_rejects_conflicting_facts(self):
        self.assertTrue(ingest(self.db, self.data))
        before = report(self.db)
        self.rounds.reverse()
        self.rounds[-1]["appearances"].reverse()
        self.rounds[-1]["routes"].reverse()
        self.assertFalse(ingest(self.db, self.data))
        self.rounds[-1]["plant"]["tick"] += 1
        with self.assertRaises(ValueError):
            ingest(self.db, self.data)
        self.assertEqual(report(self.db), before)

    def test_mid_import_failure_rolls_back_only_that_demo(self):
        self.db.execute("BEGIN")
        ingest(self.db, self.data)
        before = report(self.db)
        self.data["demo"]["id"] = "synthetic-bad"
        self.rounds[0]["appearances"].append({"player_id": "new", "side": "CT"})
        # Duplicate primary key in the last round, after players have been inserted.
        self.rounds[-1]["routes"].append(self.rounds[-1]["routes"][0])
        with self.assertRaises((sqlite3.IntegrityError, ValueError)):
            ingest(self.db, self.data)
        self.assertEqual(report(self.db), before)
        self.assertIsNone(self.db.execute("SELECT id FROM player WHERE id = 'new'").fetchone())
        self.db.rollback()
        self.assertEqual(report(self.db)["eligible_rounds"], 0)

    def test_invalid_evidence_is_rejected(self):
        cases = [
            ("plant", {"player_id": "fern"}),  # CT cannot plant
            ("plant", {"tick": 6000}),
            ("plant", {"tick": True}),
            ("route", {"player_id": "absent"}),
            ("route", {"end_tick": None}),
            ("route", {"start_tick": -1}),
            ("route", {"start_tick": 2500, "end_tick": 2400}),
            ("route", {"status": "guess"}),
        ]
        for kind, changes in cases:
            with self.subTest(kind=kind, changes=changes):
                data = json.loads(FIXTURE.read_bytes())
                first = data["rounds"][0]
                (first["plant"] if kind == "plant" else first["routes"][0]).update(changes)
                with self.assertRaises((ValueError, sqlite3.IntegrityError)):
                    ingest(self.db, data)
                self.assertEqual(report(self.db)["eligible_rounds"], 0)

    def test_direct_updates_cannot_orphan_or_retime_evidence(self):
        ingest(self.db, self.data)
        self.assertEqual(self.db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        for statement in (
            "UPDATE plant SET tick=6000 WHERE round_number=1",
            "UPDATE appearance SET side='CT' WHERE player_id='nova' AND round_number=1",
            "UPDATE route_observation SET end_tick=9000 WHERE round_number=1",
            "UPDATE round SET end_tick=2500 WHERE number=1",
            "UPDATE round SET tick_clock='other' WHERE number=1",
            "DELETE FROM player WHERE id='nova'",
        ):
            with self.subTest(sql=statement), self.assertRaises(sqlite3.IntegrityError):
                self.db.execute(statement)

    def test_deleting_a_demo_does_not_delete_shared_player_or_other_rounds(self):
        ingest(self.db, self.data)
        self.data["demo"]["id"] = "synthetic-other"
        ingest(self.db, self.data)
        self.db.execute("DELETE FROM demo WHERE id='synthetic-other'")
        self.assertEqual(report(self.db)["eligible_rounds"], 4)
        self.assertEqual(self.db.execute("SELECT count(*) FROM player").fetchone()[0], 3)
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])
