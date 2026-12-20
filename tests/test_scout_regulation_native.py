"""Opt-in exact native all-regulation QA on private replay fixtures.

Set BOBBY_TEST_REGULATION_DUST, BOBBY_TEST_REGULATION_MIRAGE and/or
BOBBY_TEST_REGULATION_ANCIENT to paths. BOBBY_TEST_SERVER_PYTHON selects the
native decoder environment. No recording bytes, private player IDs or
subprocess outputs are printed by these tests.
"""

from pathlib import Path
import os
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
CORPUS = {"DUST": "de_dust2", "MIRAGE": "de_mirage", "ANCIENT": "de_ancient"}
FIXTURES = {name: os.environ.get(f"BOBBY_TEST_REGULATION_{name}") for name in CORPUS}

NATIVE_CHECK = r"""
import json, sys
from collections import Counter
from pathlib import Path

from demoparser2 import DemoParser
from bobby.scout_extract import extract_scout_rounds
from bobby.scout_server import MAX_REGULATION_RESPONSE_BYTES

path, expected_map = Path(sys.argv[1]), sys.argv[2]
parser = DemoParser(str(path))
assert parser.parse_header()["map_name"] == expected_map, "fixture is on the wrong map"
events = {name: frame.to_dict("records") for name, frame in parser.parse_events(
    ["begin_new_match", "round_start", "round_freeze_end", "round_end"],
    other=["is_warmup_period", "total_rounds_played", "game_time"],
)}
marker = max(r["tick"] for r in events["begin_new_match"] if r.get("is_warmup_period") is not True)
freezes = sorted((r for r in events["round_freeze_end"] if r.get("is_warmup_period") is False
                 and r["tick"] >= marker), key=lambda row: row["tick"])
starts = sorted(r["tick"] for r in events["round_start"] if r.get("is_warmup_period") is not True)
side_map = {2:"T", 3:"CT", "T":"T", "CT":"CT"}
scores = [r for r in events["round_end"] if r.get("is_warmup_period") is False
          and r.get("winner") in side_map]
# Count by first-half team, not by side after the halftime reversal.
wins = Counter()
truth = []
for number in range(1, 25):
    if number > len(freezes):
        break
    row = freezes[number - 1]
    if row["total_rounds_played"] != number - 1:
        break
    freeze = row["tick"]
    start = max((tick for tick in starts if tick < freeze), default=None)
    next_start = min((tick for tick in starts if tick > freeze), default=float("inf"))
    matching = [row for row in scores if freeze < row["tick"] < next_start]
    if start is None or len(matching) != 1:
        break
    score = matching[0]
    winner = side_map[score["winner"]]
    initial = winner if number <= 12 else {"CT":"T", "T":"CT"}[winner]
    wins[initial] += 1
    truth.append((number, start, freeze, score["tick"], winner))
    if max(wins.values()) == 13:
        break
assert 13 <= len(truth) <= 24 and (max(wins.values()) == 13 or len(truth) == 24), (
    "opt-in fixtures must independently verify a complete MR12 match"
)

report = extract_scout_rounds(path, mode="regulation")
assert isinstance(report, list) and 13 <= len(report) <= 24
assert [r["round"] for r in report] == list(range(1, 1 + len(truth))), (
    "regulation terminated incorrectly, misnumbered, or duplicated a round"
)
assert len({r["id"] for r in report}) == len(report), "duplicate round IDs"
matched = [(r["round"], r["source"]["roundStartTick"], r["source"]["freezeEndTick"],
            r["source"]["roundEndTick"], r["source"]["winnerSide"]) for r in report]
assert matched == truth, "regulation start/freeze/score samples disagree with native independent join"
for r in report:
    source = r["source"]
    coverage = source["roundLedgerCoverage"]
    assert coverage["state"] == "complete" and coverage["verifiedRounds"] == len(truth)
    assert coverage["nextRoundNumber"] is None
    assert coverage["initialSideWins"] == dict(wins)
    assert source["mapName"] == expected_map and source["tickClock"] == "demo"
    assert source["roundPhase"] == ("regulation_pistol" if r["round"] in (1, 13) else "regulation_buy")
    assert min(m["tick"] for m in r["moments"]) == source["freezeEndTick"]
    assert max(m["tick"] for m in r["moments"]) == source["roundEndTick"]
    assert len({m["id"] for m in r["moments"]}) == len(r["moments"])
first_roster = {p["id"]:p["side"] for p in report[0]["roster"]}
assert len(first_roster) == 10
reverse = {pid:{"CT":"T", "T":"CT"}[side] for pid,side in first_roster.items()}
for r in report:
    expected = first_roster if r["round"] <= 12 else reverse
    assert {p["id"]:p["side"] for p in r["roster"]} == expected, "historical side attribution changed"
assert len(json.dumps(report, allow_nan=False).encode("utf-8")) <= MAX_REGULATION_RESPONSE_BYTES
default = extract_scout_rounds(path)
assert [r["round"] for r in default] == [1,13], "default pistol scope changed"
for r in default:
    check = report[r["round"] - 1]
    for field in ["roundStartTick","freezeEndTick","roundEndTick","tickClock","mapName"]:
        assert check["source"][field] == r["source"][field], "scope changed an exact native fact"
"""


@unittest.skipUnless(any(FIXTURES.values()), "set private BOBBY_TEST_REGULATION_* fixture paths")
class RealRegulationTests(unittest.TestCase):
    def verify_map(self, name):
        if not FIXTURES[name]:
            self.skipTest(f"set BOBBY_TEST_REGULATION_{name}")
        path = Path(FIXTURES[name]).resolve()
        self.assertTrue(path.is_file(), "Opt-in fixture not found")
        process = subprocess.run(
            [os.environ.get("BOBBY_TEST_SERVER_PYTHON") or sys.executable,
             "-c", NATIVE_CHECK, str(path), CORPUS[name]],
            cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONDONTWRITEBYTECODE": "1"},
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=180,
        )
        # Keep private IDs and paths out of failure output too. If available,
        # an explicit assertion reason is static text from NATIVE_CHECK.
        reason = next((line.split("AssertionError: ", 1)[1] for line in reversed(process.stderr.splitlines())
                       if line.startswith("AssertionError: ")), "native worker failed")
        self.assertEqual(process.returncode, 0, f"{name}: {reason}")

    def test_dust_exact_regulation(self):
        self.verify_map("DUST")

    def test_mirage_exact_regulation(self):
        self.verify_map("MIRAGE")

    def test_ancient_exact_regulation(self):
        self.verify_map("ANCIENT")
