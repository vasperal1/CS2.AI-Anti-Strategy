"""Small synthetic phase lifecycle regressions; no binary demo dependency."""

import unittest

from bobby.adapters import _live_windows
from bobby.scout_extract import _select_first_pistol


def phases(starts, freezes, ends, match_starts):
    return {
        "begin_new_match": [{"tick": t} for t in match_starts],
        "round_start": [{"tick": t} for t in starts],
        "round_freeze_end": [{"tick": t, "total_rounds_played": completed, "is_warmup_period": warmup}
                             for t, completed, warmup in freezes],
        "round_end": [{"tick": t, "is_warmup_period": warmup} for t, warmup in ends],
    }


class BetaRoundGateTests(unittest.TestCase):
    def test_knife_and_cancelled_rounds_are_not_beta_pistols(self):
        events = phases(
            starts=[50, 200, 430, 475, 600, 900],
            freezes=[(90, 0, True), (250, 0, False), (660, 0, False), (960, 1, False)],
            ends=[(130, True), (400, False), (850, False)],
            match_starts=[50, 601],
        )
        self.assertEqual(list(_live_windows(events)), [(1, 600, 660, 850)])
        self.assertEqual(events["round_freeze_end"][1]["total_rounds_played"], 0)

    def test_repeated_scoring_round_without_restart_boundary_is_not_guessed(self):
        events = phases(
            starts=[200, 400],
            freezes=[(250, 0, False), (450, 0, False)],
            ends=[(380, False), (600, False)],
            match_starts=[200],
        )
        with self.assertRaises(ValueError):
            list(_live_windows(events))

    def first_pistol_stream(self):
        # Both pre-match knife and real pistol can say "round 1" in freeze or
        # event results. Identity must come from complete native boundaries
        # and the live-match marker, not the displayed end event ordinal.
        events = phases(
            starts=[100, 500, 1000],
            freezes=[(164, 0, False), (628, 0, False), (1128, 1, False)],
            ends=[(420, False), (884, False), (1384, False)],
            match_starts=[1, 501],
        )
        events["round_freeze_end"][1]["game_time"] = 20.0
        for row in events["round_end"]:
            row.update(winner="CT", game_time=24.0, round=2)
        events["weapon_fire"] = [
            {"tick": 188, "weapon": "weapon_knife", "is_warmup_period": False},
            {"tick": 342, "weapon": "bayonet", "is_warmup_period": False},
            {"tick": 650, "weapon": "knife", "is_warmup_period": False},
            {"tick": 700, "weapon": "weapon_glock", "is_warmup_period": False},
            {"tick": 1150, "weapon": "p250", "is_warmup_period": False},
        ]
        return events

    def test_beta_excludes_knife_and_pins_exact_first_pistol_window(self):
        source = _select_first_pistol(self.first_pistol_stream())
        self.assertEqual([source[k] for k in
                          ("roundStartTick", "freezeEndTick", "roundEndTick", "firstPistolFireTick")],
                         [500, 628, 884, 700])
        self.assertEqual(source["tickRate"], 64)
        self.assertEqual(source["parserEndRound"], 2)
        self.assertEqual(source["firstPistolWeapon"], "glock")
        self.assertEqual(len(source["preMatchKnifeWindows"]), 1)
        self.assertEqual(source["preMatchKnifeWindows"][0]["freezeEndTick"], 164)

    def test_beta_refuses_to_promote_unknown_phases_to_pistol(self):
        no_marker = self.first_pistol_stream()
        no_marker["begin_new_match"].clear()
        with self.assertRaisesRegex(ValueError, "match-start marker"):
            _select_first_pistol(no_marker)
        only_knife = self.first_pistol_stream()
        only_knife["weapon_fire"][3]["weapon"] = "knife"
        with self.assertRaisesRegex(ValueError, "no recorded pistol fire"):
            _select_first_pistol(only_knife)
        wrong_clock = self.first_pistol_stream()
        wrong_clock["round_end"][1]["game_time"] = 24.25
        with self.assertRaisesRegex(ValueError, "tick rate"):
            _select_first_pistol(wrong_clock)
