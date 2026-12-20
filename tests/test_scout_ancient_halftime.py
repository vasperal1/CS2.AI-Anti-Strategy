"""MR12 halftime exact-boundary and historical-side regression.

The small fixtures exercise boundary conflicts without advertising a real-demo
reproduction. For native Ancient QA, set BOBBY_TEST_REGULATION_ANCIENT to a
complete private fixture (nothing is included or printed from that recording).
"""

from copy import deepcopy
import os
from pathlib import Path
import subprocess
import sys
import unittest

from bobby.scout_extract import _positions, _regulation_swap, _select_regulation_pistols
from bobby.scout_round_ledger import build_round_ledger
from test_scout_round_ledger import fixture


def _r13(events, key):
    ticks = {"round_start": 13000, "round_freeze_end": 13100, "round_end": 13356}
    return next(r for r in events[key] if r["tick"] == ticks[key])


class HalftimeBoundaryTests(unittest.TestCase):
    def test_independent_one_or_two_tick_marker_offsets_stay_exact(self):
        for offset in (-2, -1, 1, 2):
            with self.subTest(offset=offset):
                events, rosters = fixture()
                _r13(events, "round_start")["tick"] -= offset
                freeze = _r13(events, "round_freeze_end")
                freeze["tick"] += offset
                freeze["game_time"] += offset / 64
                # Changed row ordering does not change the recorded identity.
                rosters[12].reverse()
                pistols, gap = _select_regulation_pistols(events)
                self.assertIsNone(gap)
                self.assertEqual([p["roundNumber"] for p in pistols], [1, 13])
                r13 = build_round_ledger(events, rosters_by_counter=rosters)["rounds"][12]
                self.assertTrue(r13["source"]["verifiedRosterSwap"])
                for key, expected in (("roundStartTick", 13000 - offset),
                                      ("freezeEndTick", 13100 + offset), ("roundEndTick", 13356)):
                    self.assertEqual(pistols[1][key], expected)
                    self.assertEqual(r13[key], expected)

    def test_both_modes_discard_ambiguous_halftime_evidence(self):
        for key, tick_delta, reason in (
            ("round_start", -2, "round start"),
            ("round_start", 2, "round start"),
            ("round_start", 100, "round start"),
            ("round_freeze_end", 0, "freeze boundary"),
            ("round_end", 0, "scoring boundary"),
            ("round_end", 2, "scoring boundary"),
        ):
            with self.subTest(key=key, tick_delta=tick_delta):
                events, rosters = fixture()
                duplicate = dict(_r13(events, key))
                duplicate["tick"] += tick_delta
                events[key].append(duplicate)
                self.assertTrue(_regulation_swap(rosters))
                pistols, gap = _select_regulation_pistols(events)
                self.assertEqual([p["roundNumber"] for p in pistols], [1])
                self.assertIn(reason, gap)
                reg = build_round_ledger(events, rosters_by_counter=rosters)
                self.assertEqual(len(reg["rounds"]), 12)

    def test_missing_or_contradictory_reconnect_roster_abstains(self):
        for issue in ("disconnected", "different_player", "duplicate", "stale_first_half"):
            with self.subTest(issue=issue):
                events, rosters = fixture()
                if issue == "disconnected":
                    rosters[12].pop()
                elif issue == "different_player":
                    rosters[12][0]["id"] = "different"
                elif issue == "duplicate":
                    rosters[12].append(deepcopy(rosters[12][0]))
                else:
                    rosters[12] = rosters[0]
                self.assertFalse(_regulation_swap(rosters))
                ledger = build_round_ledger(events, rosters_by_counter=rosters)
                self.assertEqual(ledger["coverage"]["stopReason"], "second_regulation_half_unverified")
                self.assertEqual(ledger["coverage"]["verifiedRounds"], 12)

    def test_ancient_replay_requires_post_swap_side_and_alive_exact_positions(self):
        events, rosters = fixture()
        before, after = rosters[0], rosters[12]
        ticks = build_round_ledger(events, rosters_by_counter=rosters)["rounds"][12]
        frame = {p["id"]: {"team_num": 2 if p["side"] == "T" else 3, "is_alive": True,
                           "X": -2000 + 50 * i, "Y": 800 - 30 * i, "Z": 48}
                 for i, p in enumerate(after)}
        options = {"map_name": "de_ancient", "patch_version": "14189"}
        self.assertEqual(ticks["freezeEndTick"], 13100)
        self.assertEqual(_positions(before, frame, **options), [])
        dots = _positions(after, frame, **options)
        self.assertEqual(len(dots), 10)
        self.assertEqual({p["id"]: p["side"] for p in dots}, {p["id"]: p["side"] for p in after})
        frame[after[0]["id"]]["team_num"] = 3 if after[0]["side"] == "T" else 2
        frame[after[1]["id"]]["is_alive"] = False
        frame[after[2]["id"]]["X"] = None
        surviving = _positions(after, frame, **options)
        self.assertEqual({p["id"] for p in surviving}, {p["id"] for p in after[3:]})


ROOT = Path(__file__).resolve().parents[1]
REAL = os.environ.get("BOBBY_TEST_REGULATION_ANCIENT")

# Hard-coded numeric overview extents are a check on observed coordinate
# projection, not a claim about full map geometry or new build alignment.
NATIVE_CHECK = r"""
from pathlib import Path
import math, sys
from demoparser2 import DemoParser
from bobby.scout_extract import extract_scout_rounds

path = Path(sys.argv[1])
parser = DemoParser(str(path))
assert parser.parse_header()["map_name"] == "de_ancient", "not an Ancient fixture"
events = dict((name, frame.to_dict("records")) for name, frame in parser.parse_events(
    ["begin_new_match", "round_start", "round_freeze_end", "round_end"],
    other=["total_rounds_played", "is_warmup_period"]))
live = max(r["tick"] for r in events["begin_new_match"] if r.get("is_warmup_period") is not True)
freezes = [r["tick"] for r in events["round_freeze_end"]
           if r["tick"] >= live and r["is_warmup_period"] is False
           and r["total_rounds_played"] == 12]
assert len(freezes) == 1, "R13 fixture freeze boundary not unique"
freeze = freezes[0]
pistols = extract_scout_rounds(path)
regulation = extract_scout_rounds(path, mode="regulation")
assert [r["round"] for r in pistols] == [1, 13], "R13 missing from Pistols"
assert len(regulation) >= 13 and regulation[12]["round"] == 13, "R13 missing from Regulation"
r1 = {row["id"]: row["side"] for row in pistols[0]["roster"]}
assert len(r1) == 10, "R1 reference roster unavailable"
post = {pid: ("T" if side == "CT" else "CT") for pid, side in r1.items()}
starts = [r["tick"] for r in events["round_start"] if r.get("total_rounds_played") == 12
          and r["is_warmup_period"] is False and live < r["tick"] < freeze]
assert len(starts) == 1, "R13 fixture start boundary not unique"
assert pistols[1]["source"]["tickRate"] == regulation[12]["source"]["tickRate"]
ticks = [freeze, freeze + 5 * pistols[1]["source"]["tickRate"]]
observed = parser.parse_ticks(["team_num","is_alive","X","Y","Z"], ticks=ticks).to_dict("records")
sides = {2:"T", 3:"CT"}
for r in (pistols[1], regulation[12]):
    assert r["source"]["roundStartTick"] == starts[0], "wrong R13 start"
    assert r["source"]["freezeEndTick"] == freeze, "wrong R13 freeze"
    assert {p["id"]: p["side"] for p in r["roster"]} == post, "wrong R13 historical roster"
    for t in ticks:
        m = next((m for m in r["moments"] if m["tick"] == t), None)
        assert m, "exact R13 opening frame omitted"
        expected = {}
        for native in observed:
            pid = str(native["steamid"])
            if native["tick"] != t or native["is_alive"] is not True or pid not in post:
                continue
            assert pid not in expected, "fixture has duplicate positional actor"
            assert sides[native["team_num"]] == post[pid], "fixture contradicts halftime reversal"
            x,y,z = (native[k] for k in ("X","Y","Z"))
            if not all(type(v) in (float, int) and math.isfinite(v) for v in (x,y,z)):
                continue
            px,py = (x+2953)/5120*100, (2164-y)/5120*100
            if 0 <= px <= 100 and 0 <= py <= 100:
                expected[pid] = (x,y,z,px,py)
        seen = {p["id"]: p for p in m["players"]}
        assert seen.keys() == expected.keys(), "R13 renders incorrect valid alive actor set"
        if t == freeze:
            assert len(seen) == 10, "R13 fixture is missing the expected ten opening actors"
        for pid,(x,y,z,px,py) in expected.items():
            row = seen[pid]
            assert row["side"] == post[pid] and row["isAlive"] is True
            assert row["world"] == {"x":x,"y":y,"z":z}
            assert abs(row["x"]-px) < 0.000051 and abs(row["y"]-py) < 0.000051
"""


@unittest.skipUnless(REAL, "set a private BOBBY_TEST_REGULATION_ANCIENT path")
class NativeAncientHalftimeTests(unittest.TestCase):
    def test_r13_exact_freeze_and_opening_dots_match_native_in_both_modes(self):
        process = subprocess.run(
            [os.environ.get("BOBBY_TEST_SERVER_PYTHON") or sys.executable,
             "-c", NATIVE_CHECK, str(Path(REAL).resolve())],
            cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONDONTWRITEBYTECODE": "1"},
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=180,
        )
        # Only expose a static assertion reason; never dump coordinates/player IDs.
        reason = next((line.split("AssertionError: ", 1)[1] for line in reversed(process.stderr.splitlines())
                       if line.startswith("AssertionError: ")), "native worker failed")
        self.assertEqual(process.returncode, 0, reason)
