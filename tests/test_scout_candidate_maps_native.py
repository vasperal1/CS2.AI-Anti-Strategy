"""Coordinate-only map QA; private replay files are optional and never bundled."""

from copy import deepcopy
from math import isfinite
import hashlib
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import unittest
from zipfile import ZipFile

from bobby.scout_extract import _positions, _projection_source
from test_scout_batch_http import InjectedServer, ROOT, fixture_round
from bobby.scout_server import DEMO_MAGIC


PROFILES = {
    "CACHE": ("de_cache", "Cache", "cs2-cache-world-northup-14191-candidate-v1", -2000.0, 3250.0, 5.5),
    "ANUBIS": ("de_anubis", "Anubis", "anubis-world-northup-14191-candidate-v1", -2796.0, 3328.0, 5.22),
}
FIXTURES = {name: os.environ.get("BOBBY_TEST_CANDIDATE_" + name) for name in PROFILES}
RELEASE = os.environ.get("BOBBY_TEST_CANDIDATE_ZIP")


class CandidateProjectionTests(unittest.TestCase):
    def test_exact_patch_projects_but_every_invalid_point_preserves_world(self):
        actor = {"id": "fictional-player", "side": "CT", "label": "Fictional player"}
        for map_id, _, expected_id, x0, y0, scale in PROFILES.values():
            with self.subTest(map=map_id):
                source = _projection_source(map_id, "14191")
                self.assertEqual(source["projection"], expected_id)
                self.assertEqual(source["projectionMode"], "coordinate_only")
                self.assertEqual(source["projectionConfig"], {
                    "originX": x0, "originY": y0, "scale": scale, "referencePixels": 1024,
                })
                actual_profile = source["projectionProfile"]
                self.assertIs(actual_profile["candidateOnly"], True)
                self.assertIs(actual_profile["mapArchiveVerified"], False)
                self.assertIs(actual_profile["geometryVerified"], False)
                self.assertEqual(actual_profile["patchFamily"], "14191")
                self.assertRegex(actual_profile["overviewSha256"], r"^[0-9a-f]{64}$")
                base = {"X": x0 + 1024*scale*.25, "Y": y0 - 1024*scale*.60, "Z": 1608.03125,
                        "team_num": 3, "is_alive": True, "last_place_name": "RecordedNativeLabel"}
                def pin(row, patch):
                    return _positions([actor], {actor["id"]: row}, map_name=map_id, patch_version=patch)[0]
                inside = pin(base, "14191")
                self.assertEqual((inside["x"], inside["y"]), (25, 60))
                self.assertEqual(inside["projectionStatus"], "candidate_projected")
                self.assertEqual(inside["world"], {axis.lower(): base[axis] for axis in "XYZ"})
                self.assertEqual(inside["nativeCallout"], "RecordedNativeLabel")
                outside = pin({**base, "X": x0 - 0.25}, "14191")
                self.assertIsNone(outside["x"])
                self.assertIsNone(outside["y"])
                self.assertEqual(outside["projectionStatus"], "outside_overview")
                self.assertEqual(outside["world"]["x"], x0 - 0.25, "A point outside was clamped or dropped")
                for patch in ("14190", "141910", None):
                    with self.subTest(unverified=patch):
                        missing = _projection_source(map_id, patch)
                        self.assertEqual(missing["projectionAlignment"], "unverified")
                        self.assertEqual(missing["projectionMode"], source["projectionMode"])
                        self.assertEqual(missing["projectionStatus"], source["projectionStatus"])
                        self.assertEqual(missing["projection"], source["projection"])
                        self.assertEqual(missing["projectionConfig"], source["projectionConfig"])
                        self.assertEqual(missing["projectionProfile"], source["projectionProfile"])
                        self.assertEqual(pin(base, patch), inside)

    def test_local_api_rejects_falsified_review_or_geometry_and_accepts_unreviewed(self):
        base = fixture_round(1)
        base.update(map="Cache")
        base["source"].update(mapName="de_cache", patchVersion="14191",
                              **_projection_source("de_cache", "14191"))
        scenario = [base]
        app = InjectedServer(lambda path, team: scenario)
        self.addCleanup(app.stop)
        status, good = app.submit(DEMO_MAGIC + b"fictional candidate")
        self.assertEqual(status, 200)
        self.assertEqual(good["recording"]["projection"]["mode"], "coordinate_only")
        self.assertIs(good["recording"]["projection"]["geometryVerified"], False)
        for name, alter in (
            ("stale patch", lambda r: r["source"].update(patchVersion="14190")),
            ("wrong map transform", lambda r: r["source"]["projectionConfig"].update(originX=0)),
            ("invented geometry proof", lambda r: r["source"]["projectionProfile"].update(geometryVerified=True)),
        ):
            with self.subTest(name=name):
                changed = deepcopy(base)
                alter(changed)
                scenario[0] = changed
                status, bad = app.submit(DEMO_MAGIC + b"fictional candidate")
                self.assertEqual(status, 422)
                self.assertNotIn("rounds", bad)
        unknown = deepcopy(base)
        unknown["source"].update(patchVersion="14190", **_projection_source("de_cache", "14190"))
        scenario[0] = unknown
        status, only = app.submit(DEMO_MAGIC + b"fictional candidate")
        self.assertEqual(status, 200)
        candidate = only["recording"]["projection"]
        self.assertTrue(candidate["available"])
        self.assertEqual(candidate["mode"], "coordinate_only")
        self.assertEqual(candidate["alignment"], "unverified")
        self.assertIs(candidate["patchMatchesFamily"], False)


NATIVE = r"""
import sys
from math import isfinite
from pathlib import Path
from demoparser2 import DemoParser
from bobby.scout_extract import extract_scout_rounds
from bobby.scout_server import MAX_REGULATION_RESPONSE_BYTES
import json

fixture, map_id, map_label, projection, x0, y0, scale = sys.argv[1:]
path = Path(fixture)
x0,y0,scale = map(float, (x0,y0,scale))
parser = DemoParser(str(path))
header = parser.parse_header()
assert header.get("map_name") == map_id and header.get("patch_version") == "14191", "wrong fixture map or patch"
events = {key:table.to_dict("records") for key, table in parser.parse_events(
    ["begin_new_match","round_start","round_freeze_end","round_end"],
    other=["is_warmup_period", "total_rounds_played"])}
live = max(r["tick"] for r in events["begin_new_match"] if r.get("is_warmup_period") is not True)
freezes = sorted((r for r in events["round_freeze_end"] if r.get("is_warmup_period") is False
                  and r["tick"] >= live),key=lambda r:r["tick"])
starts = sorted(r["tick"] for r in events["round_start"] if r.get("is_warmup_period") is not True)
sides = {2:"T",3:"CT","T":"T","CT":"CT"}
wins = {"T":0, "CT":0}
windows=[]
for i,row in enumerate(freezes[:24]):
    if row.get("total_rounds_played") != i: break
    freeze = row["tick"]
    start = max((tick for tick in starts if tick < freeze), default=None)
    following = min((tick for tick in starts if tick > freeze), default=float("inf"))
    ends = [e for e in events["round_end"] if e.get("is_warmup_period") is False
            and freeze < e["tick"] < following and e.get("winner") in sides]
    if start is None or len(ends) != 1: break
    end = ends[0]
    winning_side = sides[end["winner"]]
    initial = winning_side if i < 12 else {"T":"CT","CT":"T"}[winning_side]
    wins[initial] += 1
    windows.append((i+1,start,freeze,end["tick"]))
    if max(wins.values())==13: break
assert 13<=len(windows)<=24 and (max(wins.values())==13 or len(windows)==24), "fixture does not verify full regulation"
pistols = extract_scout_rounds(path)
regulation = extract_scout_rounds(path, mode="regulation")
assert [r["round"] for r in pistols] == [1,13], "default pistol scope changed"
assert len(json.dumps(regulation, separators=(",",":"), allow_nan=False).encode("utf-8")) <= MAX_REGULATION_RESPONSE_BYTES
assert [(r["round"],r["source"]["roundStartTick"],r["source"]["freezeEndTick"],r["source"]["roundEndTick"])
        for r in regulation] == windows, "reported round boundaries disagree with native metadata"
roster1 = {p["id"]: p["side"] for p in regulation[0]["roster"]}
roster2 = {p["id"]: p["side"] for p in regulation[12]["roster"]}
assert len(roster1)==10 and roster2=={pid:{"CT":"T","T":"CT"}[side] for pid,side in roster1.items()}, "halftime side mapping changed"

for rounds in (pistols,regulation):
    for r in rounds:
        source=r["source"]
        assert r["map"]==map_label and source["mapName"]==map_id and source["patchVersion"]=="14191"
        assert source["projection"]==projection and source["projectionMode"]=="coordinate_only"
        profile=source["projectionProfile"]
        assert profile["candidateOnly"] is True and profile["geometryVerified"] is False and profile["mapArchiveVerified"] is False
        assert source["projectionConfig"]=={"originX":x0,"originY":y0,"scale":scale,"referencePixels":1024}
        for m in r["moments"]:
            for p in m["players"]:
                world=p["world"]
                assert all(isfinite(world[axis]) for axis in "xyz")
                px=(world["x"]-x0)*100/(scale*1024)
                py=(y0-world["y"])*100/(scale*1024)
                if 0<=px<=100 and 0<=py<=100:
                    assert p["projectionStatus"]=="candidate_projected"
                    assert abs(p["x"]-px)<.00006 and abs(p["y"]-py)<.00006
                else:
                    assert p["projectionStatus"]=="outside_overview" and p["x"] is None and p["y"] is None

selected = [p for r in pistols for m in r["moments"] if m["tick"]==r["source"]["freezeEndTick"]+320
            for p in m["players"] if p["x"] is not None]
assert len(selected)>=10, "insufficient plotted evidence at +5s across both pistols"
for r in pistols:
    moment=next(m for m in r["moments"] if m["tick"]==r["source"]["freezeEndTick"]+320)
    native = {str(row["steamid"]): row for row in
              parser.parse_ticks(["X","Y","Z"],ticks=[moment["tick"]]).to_dict("records")}
    for point in moment["players"]:
        row=native[point["id"]]
        assert all(row[k.upper()]==point["world"][k] for k in "xyz"), "export changed native coordinates or actor tick"

print(map_label, "regulation", len(regulation), "projection", projection)
"""


@unittest.skipUnless(any(FIXTURES.values()), "set BOBBY_TEST_CANDIDATE_CACHE or ANUBIS to private fixtures")
class CandidateRealMapTests(unittest.TestCase):
    def verify(self, key):
        if not FIXTURES[key]:
            self.skipTest("set BOBBY_TEST_CANDIDATE_" + key)
        path = Path(FIXTURES[key]).resolve()
        self.assertTrue(path.is_file(), "Opt-in fixture not found")
        process = subprocess.run(
            [os.environ.get("BOBBY_TEST_SERVER_PYTHON") or sys.executable, "-c", NATIVE, str(path),
             *map(str, PROFILES[key])], cwd=ROOT,
            env={**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONDONTWRITEBYTECODE": "1"},
            text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=200,
        )
        # Deliberately do not surface private paths, raw samples or player IDs
        # even if an optional fixture doesn't follow its expected contract.
        safe_reason = next((line.partition(": ")[2] for line in reversed(process.stderr.splitlines())
                            if line.startswith("AssertionError: ")), "native verification failed")
        self.assertEqual(process.returncode, 0, f"{key}: {safe_reason}")
        self.assertIn(f"{PROFILES[key][1]} regulation", process.stdout)

    def test_cache_pistols_and_regulation(self):
        self.verify("CACHE")

    def test_anubis_pistols_and_regulation(self):
        self.verify("ANUBIS")


@unittest.skipUnless(RELEASE, "opt in with BOBBY_TEST_CANDIDATE_ZIP (archive only, not Windows execution)")
class CandidateArchiveTests(unittest.TestCase):
    def test_no_recordings_or_unapproved_map_art_are_bundled(self):
        prohibited = {".dem", ".zst", ".vpk", ".nav", ".bsp", ".vtf", ".vtex_c", ".dds"}
        authored = {
            "CS2.AI/web/radar/ancient-1024.png":
                "c411b136581bce466010def09e7518634bbb30ca98e812af9123f597097db16d",
            "CS2.AI/web/radar/mirage-1024.png":
                "29ee84f3f5c75ee375d5a368f65556388e9203cdac95416f0ca730ee2480a513",
            "CS2.AI/web/radar/cache-1024.png":
                "ead1f3a6b707c06d921d48f1bccac73ffc94bb35692902e47b8668176003175c",
            "CS2.AI/web/radar/dust2-1024.png":
                "63c630150c2d85d3701f5c168164d802ab53e6af8d8a3d71eaf224166f2e5b96",
            "CS2.AI/web/radar/anubis-1024.png":
                "43acca235021f7997d17381752363909d1eab02fc3512a19cbb3e3620aa32570",
        }
        with ZipFile(RELEASE) as z:
            self.assertIsNone(z.testzip())
            for name in z.namelist():
                file = PurePosixPath(name)
                self.assertNotIn(file.suffix.lower(), prohibited, file.name)
                if file.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".gif"}:
                    self.assertIn(name, authored)
                self.assertNotIn(".bobby-private-qa", file.parts)
            for name, digest in authored.items():
                self.assertEqual(hashlib.sha256(z.read(name)).hexdigest(), digest)
            self.assertIn("CS2.AI/web/radar/SETPos-CC-BY-4.0.txt", z.namelist())
            self.assertIn(b"Minimaps by", z.read("CS2.AI/THIRD_PARTY_NOTICES.md"))
