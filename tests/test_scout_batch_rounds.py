"""Synthetic native phase and exact historical lineup gates for MR12."""

from copy import deepcopy
import unittest

from bobby.scout_extract import _regulation_swap, _select_regulation_pistols


def phase_stream():
    result = {
        "begin_new_match": [{"tick": 1001, "is_warmup_period": False}],
        "round_start": [{"tick": 100}],
        "round_freeze_end": [{"tick": 164, "is_warmup_period": False,
                              "total_rounds_played": 0, "game_time": 0.0}],
        "round_end": [{"tick": 420, "is_warmup_period": False,
                       "winner": "CT", "game_time": 4.0, "round": 2}],
        "weapon_fire": [{"tick": 188, "weapon": "weapon_knife", "is_warmup_period": False}],
        "round_announce_last_round_half": [{"tick": 12000, "is_warmup_period": False}],
    }
    for number in range(1, 15):
        start = number * 1000
        result["round_start"].append({"tick": start})
        result["round_freeze_end"].append({"tick": start + 128, "is_warmup_period": False,
                                          "total_rounds_played": number - 1, "game_time": start / 16})
        result["round_end"].append({"tick": start + 384, "winner": "CT", "is_warmup_period": False,
                                    "game_time": start / 16 + 4.0, "round": number + 1})
        result["weapon_fire"].append({"tick": start + 200, "is_warmup_period": False,
                                      "weapon": "glock" if number in (1, 13) else "ak47"})
    return result


class BatchRoundGateTests(unittest.TestCase):
    def test_pistol_one_and_thirteen_not_knife_or_display_index(self):
        windows, gap = _select_regulation_pistols(phase_stream())
        self.assertIsNone(gap)
        self.assertEqual([(r["roundNumber"], r["regulationHalf"]) for r in windows],
                         [(1, 1), (13, 2)])
        self.assertEqual([r["freezeEndTick"] for r in windows], [1128, 13128])
        self.assertEqual(windows[0]["preMatchKnifeWindows"][0]["freezeEndTick"], 164)
        self.assertEqual(windows[1]["completedBefore"], 12)
        self.assertEqual(windows[1]["lastRoundOfHalfTick"], 12000)

    def test_ambiguous_halftime_is_unavailable_not_a_negative_pistol(self):
        for case, alter, why in (
            ("truncated", lambda e: e["round_freeze_end"].__delitem__(slice(-5, None)), "lacks"),
            ("non-contiguous counter", lambda e: e["round_freeze_end"][8].update(total_rounds_played=11), "not continuous"),
            ("overtime", lambda e: e["round_freeze_end"][13].update(is_overtime=True), "overtime"),
            ("wrong halftime marker", lambda e: e["round_announce_last_round_half"][0].update(tick=11000), "announcement"),
            ("missing scoring event", lambda e: e["round_end"].__delitem__(5), "scoring boundary"),
            ("rifle on claimed pistol", lambda e: e["weapon_fire"][13].update(weapon="ak47"), "no recorded pistol fire"),
        ):
            with self.subTest(case=case):
                events = phase_stream()
                alter(events)
                rounds, gap = _select_regulation_pistols(events)
                self.assertEqual([r["roundNumber"] for r in rounds], [1])
                self.assertIn(why, gap)

    def test_player_identity_and_full_side_swap_required(self):
        roster = [{"id": f"fictional-{n}", "side": "CT" if n < 5 else "T"} for n in range(10)]
        rounds = {n: deepcopy(roster) for n in range(12)}
        rounds[12] = [{**p, "side": "T" if p["side"] == "CT" else "CT"} for p in roster]
        self.assertTrue(_regulation_swap(rounds))
        for case, alter in (
            ("one historical round missing", lambda rows: rows.pop(4)),
            ("substitution", lambda rows: rows[7][7].update(id="different-player")),
            ("duplicate roster actor", lambda rows: rows[11][3].update(id="fictional-4")),
            ("missing final swap", lambda rows: rows.update({12: roster})),
        ):
            with self.subTest(case=case):
                changed = deepcopy(rounds)
                alter(changed)
                self.assertFalse(_regulation_swap(changed))

    def test_native_round_clock_allows_one_sample_quantization_but_not_two(self):
        for extra_native_tick in (1, 2):
            with self.subTest(residual=extra_native_tick):
                events = phase_stream()
                # Real parser tracks game-time and native integer ticks
                # separately; only one tick of quantization is tolerated.
                events["round_end"][13]["game_time"] += extra_native_tick / 64
                windows, gap = _select_regulation_pistols(events)
                self.assertEqual(len(windows), 2 if extra_native_tick == 1 else 1)
                if extra_native_tick == 1:
                    self.assertEqual(windows[1]["tickRate"], 64)
                else:
                    self.assertIn("tick rate", gap)
