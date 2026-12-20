"""Overtime is a recording-level coverage note, never a playable result row."""

from copy import deepcopy
from hashlib import sha256
import unittest

from bobby.scout_server import DEMO_MAGIC, _recording_payload
from test_scout_regulation_http import regulation_rounds


DIGEST = sha256(DEMO_MAGIC + b"fictional overtime evidence").hexdigest()
OT_PROPERTY = "CCSGameRulesProxy.CCSGameRules.m_nOvertimePlaying"


def observed_rounds(count=24, complete=True):
    rows = regulation_rounds(count, complete=complete)
    score = rows[-1]["source"]["scoreEndTick"]
    proof = {
        "state": "observed", "reason": "native_overtime_freeze_observed",
        "evidence": {
            "event": "round_freeze_end", "tickClock": "demo",
            "regulationScoreEndTick": score, "roundStartTick": score + 20,
            "freezeEndTick": score + 60, "completedBeforeFreeze": 24,
            "nativeProperty": OT_PROPERTY, "nativeValue": 1, "nativeGamePhase": 4,
        },
    }
    for row in rows:
        row["source"]["overtimeCoverage"] = deepcopy(proof)
    return rows


def response(rows, *, mode="regulation"):
    return _recording_payload(rows, DIGEST, "fictional.dem", None,
                              mode=mode, strict_map=True)


def notification(result):
    return result["recording"]["coverage"]["overtimeCoverage"]


class OvertimeTransportTests(unittest.TestCase):
    def test_full_tie_forwards_positive_note_once_without_new_rounds(self):
        rows = observed_rounds()
        result = response(rows)
        self.assertEqual(notification(result), rows[0]["source"]["overtimeCoverage"])
        self.assertEqual([row["round"] for row in result["rounds"]], list(range(1, 25)))
        self.assertEqual(result["recording"]["roundCoverage"]["returnedRoundNumbers"], list(range(1, 25)))
        self.assertTrue(all("overtimeCoverage" not in row["source"] for row in result["rounds"]))
        self.assertTrue(all("overtimeCoverage" in row["source"] for row in rows),
                        "Transport should not mutate source evidence")

    def test_older_pistol_and_older_regulation_reports_have_no_note(self):
        old = response(regulation_rounds(24, complete=True))
        self.assertNotIn("coverage", old["recording"])
        rows = observed_rounds()
        result = response([rows[0], rows[12]], mode="pistols")
        self.assertNotIn("coverage", result["recording"])
        self.assertEqual([row["round"] for row in result["rounds"]], [1, 13])
        self.assertTrue(all("overtimeCoverage" not in row["source"] for row in result["rounds"]))

    def test_partial_untied_mismatched_tallies_do_not_claim_overtime(self):
        partial = observed_rounds(23, complete=False)
        decided = observed_rounds(19, complete=True)
        inconsistent = observed_rounds()
        inconsistent[0]["source"]["winnerSide"] = "T"
        for rows in (partial, decided, inconsistent):
            with self.subTest(rounds=len(rows)):
                result = response(rows)
                self.assertEqual(len(result["rounds"]), len(rows))
                self.assertEqual(notification(result), {
                    "state": "not_established", "reason": "tied_regulation_unverified", "evidence": None,
                })

    def test_conflicting_flags_and_invalid_native_proof_cannot_escape(self):
        attacks = (
            ("nativeProperty", "game_phase"),
            ("nativeValue", True),
            ("nativeValue", 0),
            ("nativeValue", 1.0),
            ("completedBeforeFreeze", 25),
            ("tickClock", "server"),
            ("roundStartTick", 0),
            ("regulationScoreEndTick", 0),
            ("freezeEndTick", 0),
            ("overtimeRoundCount", 8),
        )
        for key, bad in attacks:
            with self.subTest(key=key, bad=bad):
                rows = observed_rounds()
                rows[-1]["source"]["overtimeCoverage"]["evidence"][key] = bad
                result = response(rows)
                self.assertEqual(notification(result)["state"], "not_established")
                self.assertIsNone(notification(result)["evidence"])
                self.assertTrue(all("overtimeCoverage" not in row["source"] for row in result["rounds"]))
        for key in ("absent", "scoreEndTick"):
            with self.subTest(key=key):
                rows = observed_rounds()
                if key == "absent":
                    rows[-1]["source"].pop("overtimeCoverage")
                else:
                    rows[-1]["source"]["scoreEndTick"] -= 1
                result = response(rows)
                self.assertEqual(notification(result)["state"], "not_established")
                self.assertIsNone(notification(result)["evidence"])

    def test_known_unknown_is_preserved_without_implying_no_overtime(self):
        rows = observed_rounds()
        unknown = {"state": "not_established",
                   "reason": "contiguous_native_overtime_boundary_unverified", "evidence": None}
        for row in rows:
            row["source"]["overtimeCoverage"] = deepcopy(unknown)
        self.assertEqual(notification(response(rows)), unknown)


if __name__ == "__main__":
    unittest.main()
