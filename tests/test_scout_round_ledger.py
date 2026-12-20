"""Synthetic lifecycle tests for the isolated MR12 round ledger."""

from copy import deepcopy
import os
from pathlib import Path
import unittest

from bobby.scout_round_ledger import (
    LEDGER_VERSION, _OVERTIME_PROP, build_round_ledger, extract_round_ledger,
)


def fixture(n=24, *, result=None):
    early = {"tick": 130, "is_warmup_period": False, "total_rounds_played": 0, "game_time": 0.5}
    events = {
        "begin_new_match": [{"tick": 1}, {"tick": 1001, "is_warmup_period": False}],
        "round_start": [{"tick": 100, "round": 1}, {"tick": 401, "round": 1, "is_warmup_period": True}],
        "round_freeze_end": [early, {"tick": 450, "is_warmup_period": True}],
        "round_end": [{"tick": 280, "winner": "CT", "is_warmup_period": False, "round": 1}],
        "round_announce_last_round_half": [],
        "weapon_fire": [{"tick": 200, "weapon": "knife", "is_warmup_period": False}],
    }
    initial = [{"id": f"fixture-{i}", "side": "CT" if i < 5 else "T"} for i in range(10)]
    rosters = {}
    for number in range(1, n + 1):
        base = number * 1000
        scope = {"is_warmup_period": False}
        winner = result(number) if result else ("CT" if number % 2 else "T")
        events["round_start"].append({"tick": base, "round": number, **scope})
        events["round_freeze_end"].append({
            "tick": base+100, "total_rounds_played": number-1, "game_time": base / 16,
            "game_phase": 2, **scope,
        })
        events["round_end"].append({
            "tick": base+356, "round": number+1, "total_rounds_played": number,
            "winner": winner, "reason": "t_killed", "game_time": base / 16 + 4,
            "game_phase": 2, **scope,
        })
        events["weapon_fire"].append({
            "tick": base+250, "weapon": "usp_silencer" if number in (1, 13) else "ak47", **scope,
        })
        if number == 12:
            events["round_announce_last_round_half"].append({
                "tick": base, "total_rounds_played": number-1, **scope,
            })
        rosters[number - 1] = deepcopy(initial) if number < 13 else [
            {**p, "side": "T" if p["side"] == "CT" else "CT"} for p in initial
        ]
    return events, rosters


def overtime_fixture(positive=1):
    events, rosters = fixture(27)
    start = next(r for r in events["round_start"] if r["tick"] == 25000)
    freeze = next(r for r in events["round_freeze_end"] if r.get("total_rounds_played") == 24)
    start.update(total_rounds_played=24, is_match_started=True)
    freeze.update(is_match_started=True, game_phase=4, **{_OVERTIME_PROP: positive})
    return events, rosters, start, freeze


class RegulationLedgerTests(unittest.TestCase):
    def test_native_overtime_signal_is_separate_from_regulation_rounds(self):
        events, rosters, _, _ = overtime_fixture()
        # Net state sampled by the R24 score can already reflect transition.
        # It is not the event we use to assert or reject the future OT freeze.
        next(r for r in events["round_end"] if r.get("total_rounds_played") == 24)[_OVERTIME_PROP] = 1
        ledger = build_round_ledger(events, rosters_by_counter=rosters)
        self.assertEqual([r["number"] for r in ledger["rounds"]], list(range(1, 25)))
        self.assertEqual(ledger["overtimeCoverage"], {
            "state": "observed", "reason": "native_overtime_freeze_observed",
            "evidence": {
                "event": "round_freeze_end", "tickClock": "demo",
                "regulationScoreEndTick": 24356, "roundStartTick": 25000,
                "freezeEndTick": 25100, "completedBeforeFreeze": 24,
                "nativeProperty": _OVERTIME_PROP, "nativeValue": 1, "nativeGamePhase": 4,
            },
        })

    def test_tie_phase_number_and_later_counters_are_not_ot_proof(self):
        for invalid in (None, 0, -1, True, "1", 1.0):
            with self.subTest(value=invalid):
                events, rosters, _, freeze = overtime_fixture(invalid)
                freeze.update(is_overtime=True, overtime_playing=1)
                ledger = build_round_ledger(events, rosters_by_counter=rosters)
                self.assertEqual(ledger["coverage"]["verifiedRounds"], 24)
                self.assertEqual(ledger["overtimeCoverage"], {
                    "state": "not_established", "reason": "native_overtime_signal_unverified",
                    "evidence": None,
                })
        events, rosters = fixture()
        ledger = build_round_ledger(events, rosters_by_counter=rosters)
        self.assertEqual(ledger["overtimeCoverage"]["state"], "not_established")
        self.assertIsNone(ledger["overtimeCoverage"]["evidence"])

    def test_ambiguous_or_noncontiguous_ot_stays_unknown(self):
        for damage in (
            lambda e, s, f: s.update(total_rounds_played=25),
            lambda e, s, f: f.update(is_warmup_period=True),
            lambda e, s, f: f.update(is_match_started=False),
            lambda e, s, f: e["round_freeze_end"].append(dict(f)),
            lambda e, s, f: e["round_start"].append({**s, "tick": 25001}),
            lambda e, s, f: e["begin_new_match"].append({"tick": 25005, "is_warmup_period": True}),
            lambda e, s, f: e["round_end"].append({"tick": 25066, "is_warmup_period": False}),
        ):
            with self.subTest(damage=damage):
                events, rosters, start, freeze = overtime_fixture()
                damage(events, start, freeze)
                ledger = build_round_ledger(events, rosters_by_counter=rosters)
                self.assertEqual(ledger["coverage"]["verifiedRounds"], 24)
                self.assertEqual(ledger["overtimeCoverage"], {
                    "state": "not_established",
                    "reason": "contiguous_native_overtime_boundary_unverified",
                    "evidence": None,
                })

    def test_overtime_requires_verified_tied_regulation(self):
        events, rosters, start, _ = overtime_fixture()
        events["round_start"].remove(start)
        no_boundary = build_round_ledger(events, rosters_by_counter=rosters)
        self.assertEqual(no_boundary["coverage"]["verifiedRounds"], 23)
        self.assertEqual(no_boundary["overtimeCoverage"], {
            "state": "not_established", "reason": "tied_regulation_unverified", "evidence": None,
        })
        events, rosters, _, _ = overtime_fixture()
        for broken in ({}, {**rosters, 23: []}):
            with self.subTest(last_roster=bool(broken)):
                ledger = build_round_ledger(events, rosters_by_counter=broken)
                self.assertEqual(ledger["overtimeCoverage"], {
                    "state": "not_established", "reason": "tied_regulation_unverified",
                    "evidence": None,
                })
        events, rosters, _, _ = overtime_fixture()
        first_real_freeze = next(r for r in events["round_freeze_end"] if r["tick"] == 1100)
        first_real_freeze[_OVERTIME_PROP] = 1
        ledger = build_round_ledger(events, rosters_by_counter=rosters)
        self.assertEqual(ledger["coverage"]["stopReason"], "overtime_before_regulation_verified")
        self.assertEqual(ledger["overtimeCoverage"]["state"], "not_established")

    def test_24_regulation_rounds_never_count_played_overtime(self):
        events, rosters = fixture(27)
        events["round_freeze_end"][26]["is_overtime"] = True
        ledger = build_round_ledger(events, rosters_by_counter=rosters)
        self.assertEqual(ledger["version"], LEDGER_VERSION)
        self.assertEqual(ledger["source"]["liveMatchStartTick"], 1001)
        self.assertEqual(ledger["source"]["preMatchKnifeWindows"][0]["freezeEndTick"], 130)
        self.assertEqual(ledger["source"]["nativeWarmupFreezeTicks"], [450])
        records = ledger["rounds"]
        self.assertEqual([r["number"] for r in records], list(range(1, 25)))
        self.assertEqual([r["number"] for r in records if r["phase"] == "regulation_pistol"], [1, 13])
        self.assertEqual([records[i]["source"]["rawEndRound"] for i in (0, 12)], [2, 14])
        self.assertEqual(records[12]["source"]["lastRoundOfHalfTick"], 12000)
        self.assertTrue(records[12]["source"]["verifiedRosterSwap"])
        self.assertEqual(ledger["coverage"]["stopReason"], "regulation_round_cap")
        self.assertEqual(ledger["coverage"]["initialSideWins"], {"CT": 12, "T": 12})
        self.assertEqual(records[-1]["scoreEndTick"], 24356)
        self.assertIsNone(ledger["coverage"]["nextRoundNumber"])

    def test_match_point_closes_early_and_switches_winner_identity(self):
        events, rosters = fixture(18, result=lambda n: "CT" if n <= 12 else "T")
        ledger = build_round_ledger(events, rosters_by_counter=rosters)
        self.assertEqual(ledger["coverage"]["state"], "complete")
        self.assertEqual(ledger["coverage"]["stopReason"], "regulation_decided")
        self.assertEqual(ledger["coverage"]["verifiedRounds"], 13)
        self.assertEqual(ledger["coverage"]["initialSideWins"], {"CT": 13, "T": 0})

    def test_short_prefix_is_partial_and_missing_swap_is_unverified(self):
        events, rosters = fixture(6)
        first = build_round_ledger(events, rosters_by_counter=rosters)
        self.assertEqual(first["coverage"]["state"], "partial")
        self.assertEqual(first["coverage"]["nextRoundNumber"], 7)
        events, rosters = fixture(24)
        for broken in ({}, {**rosters, 12: rosters[0]}, {**rosters, 12: None}):
            ledger = build_round_ledger(events, rosters_by_counter=broken)
            self.assertEqual(ledger["coverage"]["verifiedRounds"], 12)
            self.assertEqual(ledger["coverage"]["stopReason"], "second_regulation_half_unverified")

    def test_no_resuming_after_gap_duplicate_or_false_score_counter(self):
        for damage, reason, kept in (
            (lambda e: e["round_freeze_end"].pop(7), "non_contiguous_regulation_counter", 5),
            (lambda e: e["round_freeze_end"].insert(7, deepcopy(e["round_freeze_end"][7])),
             "duplicate_playable_counter", 5),
            (lambda e: e["round_end"][6].update(total_rounds_played=17),
             "score_counter_does_not_match_freeze", 5),
            (lambda e: e["round_end"].pop(6), "incomplete_native_round_window", 5),
            (lambda e: e["round_end"].insert(6, {**e["round_end"][6], "tick":6380}),
             "multiple_score_events_for_round", 5),
            (lambda e: e["round_announce_last_round_half"].append({"tick": 6000}),
             "halftime_marker_before_round_12", 5),
            (lambda e: e["round_freeze_end"][7].update(overtime_playing=1),
             "overtime_before_regulation_verified", 5),
        ):
            with self.subTest(reason=reason):
                events, rosters = fixture()
                damage(events)
                ledger = build_round_ledger(events, rosters_by_counter=rosters)
                self.assertEqual(ledger["coverage"]["stopReason"], reason)
                self.assertEqual([r["number"] for r in ledger["rounds"]], list(range(1, kept+1)))

    def test_side_conflict_is_not_overwritten_by_new_round(self):
        events, rosters = fixture()
        rosters[6] = rosters[12]
        ledger = build_round_ledger(events, rosters_by_counter=rosters)
        self.assertEqual(ledger["coverage"]["verifiedRounds"], 6)
        self.assertEqual(ledger["coverage"]["stopReason"], "observed_side_swap_before_round_13")
        events, rosters = fixture()
        rosters[15][0]["id"] = "substitute"
        ledger = build_round_ledger(events, rosters_by_counter=rosters)
        self.assertEqual(ledger["coverage"]["verifiedRounds"], 15)
        self.assertEqual(ledger["coverage"]["stopReason"], "later_regulation_roster_unverified")

    def test_played_post_restart_prefix_does_not_double_count_prior_rounds(self):
        events, rosters = fixture(4)
        # A native new epoch at the second start, then counters genuinely reset.
        events["begin_new_match"].append({"tick": 2001, "is_warmup_period": False})
        events["weapon_fire"][2]["weapon"] = "glock"
        for row in events["round_freeze_end"][3:]:
            row["total_rounds_played"] -= 1
        for row in events["round_end"][2:]:
            row["total_rounds_played"] -= 1
        ledger = build_round_ledger(events, rosters_by_counter=rosters)
        self.assertEqual(ledger["source"]["liveMatchStartTick"], 2001)
        self.assertEqual([r["freezeEndTick"] for r in ledger["rounds"]], [2100, 3100, 4100])

    def test_invalid_source_and_native_decoder_errors_safely_unverified(self):
        self.assertEqual(build_round_ledger({"round_start": [None]})["coverage"]["stopReason"],
                         "invalid_native_event_stream")
        self.assertEqual(build_round_ledger({})["coverage"]["stopReason"],
                         "first_regulation_pistol_unverified")

        class Broken:
            def parse_events(self, *args, **kw):
                raise RuntimeError("private decoder error")
        ledger = extract_round_ledger(Broken())
        self.assertEqual(ledger["coverage"]["stopReason"], "native_decoder_unavailable")
        self.assertFalse(ledger["rounds"])


    def test_roster_decoder_failure_preserves_event_only_first_half(self):
        events, _ = fixture()

        class Frame:
            def __init__(self, rows):
                self.rows = rows

            def to_dict(self, orient):
                return self.rows

        class NoRoster:
            def parse_events(self, names, *, other):
                return [(key, Frame(events[key])) for key in names]

            def parse_ticks(self, *args, **kwargs):
                raise RuntimeError("roster inaccessible")

            def parse_header(self):
                return {"map_name": "de_mirage"}

        ledger = extract_round_ledger(NoRoster(), demo_sha256="a" * 64)
        self.assertEqual(ledger["coverage"]["verifiedRounds"], 12)
        self.assertEqual(ledger["coverage"]["stopReason"], "second_regulation_half_unverified")
        self.assertEqual(ledger["source"]["rosterSampling"], "unavailable")
        self.assertEqual(ledger["source"]["demoSha256"], "a" * 64)
        self.assertEqual(ledger["source"]["mapName"], "de_mirage")


class NativeOvertimeFixtureTest(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("BOBBY_TEST_NATIVE_OVERTIME"),
                         "set BOBBY_TEST_NATIVE_OVERTIME to the Awpy automated-test fixture")
    def test_awpy_faceit_mirage_gives_only_regulation_cards_and_a_native_ot_marker(self):
        # The fixture is published solely for automated testing. No auto-download
        # or re-distribution; expect the caller's local published bytes.
        # https://github.com/pnxenopoulos/awpy-fixtures/blob/main/manifest.json
        from bobby.adapters import _hash
        from bobby.scout_extract import extract_scout_rounds

        path = Path(os.environ["BOBBY_TEST_NATIVE_OVERTIME"])
        self.assertEqual(_hash(path),
                         "b1295d828786d637b06c2d2accbdc219600301642bd3a2f263ccdc404689ffde")
        rows = extract_scout_rounds(path, mode="regulation")
        self.assertEqual([row["round"] for row in rows], list(range(1, 25)))
        self.assertEqual(rows[-1]["source"]["roundEndTick"], 154362)
        self.assertEqual(rows[-1]["source"]["roundLedgerCoverage"]["initialSideWins"],
                         {"CT": 12, "T": 12})
        overtime = rows[0]["source"]["overtimeCoverage"]
        self.assertTrue(all(row["source"]["overtimeCoverage"] == overtime for row in rows))
        self.assertEqual(overtime["state"], "observed")
        self.assertEqual(overtime["evidence"]["roundStartTick"], 154906)
        self.assertEqual(overtime["evidence"]["freezeEndTick"], 156602)
        self.assertEqual(overtime["evidence"]["completedBeforeFreeze"], 24)
        self.assertEqual(overtime["evidence"]["nativeProperty"], _OVERTIME_PROP)
        self.assertEqual(overtime["evidence"]["nativeValue"], 1)
