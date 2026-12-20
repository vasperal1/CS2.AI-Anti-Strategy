"""Synthetic projection checks plus optional production real-map QA.

BOBBY_TEST_MULTIMAP_MIRAGE and BOBBY_TEST_MULTIMAP_ANCIENT point at private
uncompressed recordings with both regulation pistols. BOBBY_TEST_SERVER_PYTHON
selects the native decoder environment. No recordings or player IDs are
written to this test file, test stdout, or a release.
"""

from contextlib import closing
import hashlib
import http.client
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import unittest

from bobby.scout_extract import _project
import test_scout_beta_http as previous


MAPS = {
    "mirage": ("Mirage", "de_mirage", -3230.0, 1713.0, 5.0),
    "ancient": ("Ancient", "de_ancient", -2953.0, 2164.0, 5.0),
}
FIXTURES = {name: os.environ.get("BOBBY_TEST_MULTIMAP_" + name.upper()) for name in MAPS}

# Independent raw-parser cross-check, not an import of Bobby's extractor.
# Input is supplied via subprocess stdin so private event IDs aren't CLI args.
VERIFY_NATIVE = r"""
import sys, json
from demoparser2 import DemoParser
spec=json.load(sys.stdin)
parser=DemoParser(sys.argv[1])
assert parser.parse_header().get("map_name")==spec["map"], "map identity changed"
for evidence in spec["position"]:
    rows=parser.parse_ticks(["X","Y","Z"],ticks=[evidence["tick"]],
                            players=[int(evidence["id"])]).to_dict("records")
    xyz=[row for row in rows if row.get("tick")==evidence["tick"]
         and str(row.get("steamid"))==evidence["id"]]
    assert len(xyz)==1, "position could not be joined back to one native actor at exact tick"
    assert all(xyz[0][axis.upper()]==evidence["world"][axis] for axis in "xyz"), "world coordinates changed"
groups={}
for kind in sorted({event["source"] for event in spec["events"]}):
    groups[kind]=parser.parse_event(kind).to_dict("records")
for e in spec["events"]:
    assert any(r.get("tick")==e["tick"] and str(r.get("attacker_steamid"))==e["attackerId"]
        and str(r.get("user_steamid"))==e["victimId"] for r in groups[e["source"]]), "exact native event not found"
"""


class MultimapProjectionTests(unittest.TestCase):
    def test_finite_raw_world_coordinate_is_preserved_before_distinct_map_projection(self):
        given = {"X": -100.25, "Y": 300.75, "Z": 123.456789}
        expected_raw = {"x": -100.25, "y": 300.75, "z": 123.456789}
        seen = set()
        for _, map_id, x0, y0, scale in MAPS.values():
            with self.subTest(map=map_id):
                px, py, world = _project(given, map_id)
                self.assertEqual(world, expected_raw)
                self.assertAlmostEqual(px, (given["X"] - x0) * 100 / (scale * 1024), places=3)
                self.assertAlmostEqual(py, (y0 - given["Y"]) * 100 / (scale * 1024), places=3)
                seen.add((px, py))
                self.assertIsNone(_project({"X": x0-1, "Y": y0, "Z": 0}, map_id),
                                  "Out-of-viewport position was clamped into a fake pin")
        self.assertEqual(len(seen), 2, "Both maps silently reused the same projection")
        self.assertIsNone(_project(given, "de_unknown"))


@unittest.skipUnless(any(FIXTURES.values()), "opt in with one or two private real-map fixtures")
class MultimapRealHttpTests(previous.BetaServerFixture, unittest.TestCase):
    def test_mirage_two_pistols(self):
        self.verify_map("mirage")

    def test_ancient_two_pistols(self):
        self.verify_map("ancient")

    def verify_map(self, name):
        if not FIXTURES[name]:
            self.skipTest(f"set BOBBY_TEST_MULTIMAP_{name.upper()}")
        path = Path(FIXTURES[name])
        self.assertTrue(path.is_file(), "The opted-in fixture could not be read")
        display, map_id, x0, y0, scale = MAPS[name]
        with path.open("rb") as handle:
            digest = hashlib.file_digest(handle, "sha256").hexdigest() if hasattr(hashlib, "file_digest") else None
        with path.open("rb") as stream:
            with closing(http.client.HTTPConnection("127.0.0.1", self.port, timeout=180)) as conn:
                conn.request("POST", "/api/scout", body=stream, headers={
                    "Origin": self.origin, "Content-Type": "application/octet-stream",
                    "X-Bobby-Demo-Name": "opt-in-local-test.dem", "Content-Length": str(path.stat().st_size),
                })
                with conn.getresponse() as response:
                    self.assertEqual(response.status, 200)
                    result = json.load(response)
        self.assertEqual(result["map"], display)
        self.assertEqual(result["recording"]["availableHalves"], [1, 2])
        self.assertEqual(result["recording"]["missingHalves"], [])
        if digest is not None:
            self.assertEqual(result["demoSha256"], digest)
        rounds = result["rounds"]
        self.assertEqual([rnd["round"] for rnd in rounds], [1, 13])
        self.assertTrue(rounds[1]["source"]["verifiedRosterSwap"])
        verification = {"map": map_id, "position": [], "events": []}
        for half, rnd in enumerate(rounds, 1):
            source = rnd["source"]
            self.assertEqual(source["regulationHalf"], half)
            self.assertEqual(source["mapName"], map_id)
            self.assertEqual(source["tickClock"], "demo")
            self.assertEqual(source["projection"], f"{name}-world-northup-v1")
            self.assertEqual(source["projectionConfig"], {
                "originX": x0, "originY": y0, "scale": scale, "referencePixels": 1024,
            })
            moments = {m["id"]: m["tick"] for m in rnd["moments"]}
            self.assertEqual(min(moments.values()), source["freezeEndTick"])
            self.assertEqual(max(moments.values()), source["roundEndTick"])
            self.assertLessEqual(source["freezeEndTick"], source["firstPistolFireTick"])
            self.assertLessEqual(source["firstPistolFireTick"], source["roundEndTick"])
            self.assertEqual(len(moments), len(rnd["moments"]))
            confirmed = []
            for m in rnd["moments"]:
                for player in m["players"]:
                    if player["x"] is None or player["y"] is None:
                        continue
                    world = player["world"]
                    self.assertTrue(all(math.isfinite(world[k]) for k in "xyz"))
                    px = (world["x"] - x0) * 100 / (scale * 1024)
                    py = (y0 - world["y"]) * 100 / (scale * 1024)
                    self.assertAlmostEqual(player["x"], px, places=3)
                    self.assertAlmostEqual(player["y"], py, places=3)
                    confirmed.append({"tick": m["tick"], "id": player["id"], "world": world})
            self.assertTrue(confirmed, "No projected positions were exported")
            verification["position"].append(confirmed[len(confirmed)//2])
            contact = rnd["contacts"]
            for label, entries in (
                ("damage", contact["firstDamage"]), ("kill", contact["firstKill"]),
                ("finalKill", contact["finalKills"]),
            ):
                self.assertEqual(bool(entries), contact["coverage"][label] == "observed")
                self.assertLessEqual(len({e["tick"] for e in entries}), 1)
                self.assertEqual(len({e["id"] for e in entries}), len(entries))
                for e in entries:
                    self.assertEqual(moments[e["moment"]], e["tick"])
                    self.assertGreaterEqual(e["tick"], source["freezeEndTick"])
                    self.assertLessEqual(e["tick"], source["roundEndTick"])
                    self.assertNotEqual(e["attackerSide"], e["victimSide"])
                    if label == "finalKill":
                        self.assertEqual(e["tick"], source["roundEndTick"])
                    verification["events"].append({key: e[key] for key in (
                        "tick", "attackerId", "victimId", "source",
                    )})
        self.assertTrue(verification["events"], "No positive contact evidence in either fixture pistol")
        native = subprocess.run(
            [os.environ.get("BOBBY_TEST_SERVER_PYTHON") or sys.executable, "-c", VERIFY_NATIVE, str(path)],
            text=True, input=json.dumps(verification), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=120,
        )
        self.assertEqual(native.returncode, 0, "Independent native coordinate/event check failed")
