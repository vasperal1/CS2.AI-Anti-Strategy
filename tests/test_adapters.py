"""Synthetic import and replay checks. No network or parser install required."""

import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from bobby.adapters import load_input
from bobby.store import connect, ingest, report


FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
ARCHIVE = FIXTURES / "synthetic_cs2df.zip"


class AdapterTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.directory = Path(scratch.name)

    def test_zip_actor_zero_and_abort(self):
        data = load_input(ARCHIVE)
        db = connect(":memory:")
        self.addCleanup(db.close)
        ingest(db, data)
        self.assertFalse(ingest(db, load_input(ARCHIVE, format="cs2df")))
        result = report(db)
        self.assertEqual(result["eligible_rounds"], 2)
        self.assertEqual(result["unknown_rounds"], 2)
        self.assertEqual(result["site_plants"], 1)
        self.assertEqual(result["observed_then_plant"], 0)
        first, second = result["evidence"]
        self.assertEqual(first["plant"], {
            "player_id": "10000000000000001", "site": "B", "tick": 2560})
        self.assertIsNone(second["plant"])

    def zip_variant(self, **changes):
        path = self.directory / "variant.zip"
        with zipfile.ZipFile(ARCHIVE) as src:
            members = {k: json.loads(src.read(k)) for k in src.namelist()}
        for name, transform in changes.items():
            key = name + ".json"
            members[key] = transform(members.get(key))
        with zipfile.ZipFile(path, "w") as dst:
            for name, value in members.items():
                dst.writestr(name, json.dumps(value))
        return path

    def test_zip_rejects_unsupported_schema_and_bad_actor(self):
        path = self.zip_variant(manifest=lambda m: dict(m, schemaVersion="cs2-demo-format/9.0"))
        with self.assertRaises(ValueError):
            load_input(path)
        for index in (-1, None, 2, True):
            path = self.zip_variant(bombs=lambda b: [dict(b[1], actorIndex=index)])
            with self.subTest(index=index), self.assertRaises(ValueError):
                load_input(path)

    def test_opt_in_presence_observation_requires_two_consecutive_live_samples(self):
        # Project only the replay columns used by the adapter. These synthetic
        # mutations are not complete, publishable CS2DF replay streams.
        def sample(places, alive, *, player=0, plant_tick=2560):
            block = dict(roundNumber=1, startTick=960, tickStep=8, frameCount=len(places),
                         players=[dict(playerIndex=player, place=places, flags=alive)])
            path = self.zip_variant(
                manifest=lambda m: dict(m, files=dict(m["files"], replay="replay.json")),
                replay=lambda _: dict(placeDict=["Apartments", "Other"], rounds=[block]),
                bombs=lambda b: [dict(b[1], tick=plant_tick)],
            )
            self.assertEqual(load_input(path)["rounds"][0]["routes"], [])
            return load_input(path, mirage_apartments=True)["rounds"][0]["routes"]

        self.assertEqual(sample([1, 0, 0, 1], [1, 1, 1, 1]), [{
            "player_id": "10000000000000001", "site": "B", "status": "observed",
            "start_tick": 968, "end_tick": 976}])
        self.assertEqual(sample([0, 1, 0], [1, 1, 1]), [])  # gap
        self.assertEqual(sample([0, 0], [1, 0]), [])  # dead
        self.assertEqual(sample([0, 0], [1, 1], player=1), [])  # CT
        self.assertEqual(sample([0, 0, 0], [1, 1, 1], plant_tick=968), [])  # tied tick

    def test_classifier_rejects_missing_replay_and_reviewed_json(self):
        for path in (ARCHIVE, FIXTURES / "synthetic_mirage.json"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                load_input(path, mirage_apartments=True)

    def test_csdm_and_analyzer_share_identity_and_clock(self):
        path = FIXTURES / "synthetic.csdm.json"
        desktop = load_input(path)
        self.assertEqual(desktop["demo"]["id"], "csdm:a342f2de")
        first = desktop["rounds"][0]
        self.assertEqual(first["tick_clock"], "csdm:ingame")
        self.assertEqual(first["routes"], [])
        self.assertEqual(first["plant"], {
            "player_id": "10000000000000001", "site": "B", "tick": 83})
        data = json.loads(path.read_bytes())
        data["playerEconomies"] = data.pop("playersEconomies")
        for row in data["playerEconomies"]:
            row["steamId"] = int(row.pop("playerSteamId"))
        data["bombsPlanted"][0]["planterSteamId"] = 10000000000000001
        analyzer = self.directory / "analyzer.json"
        analyzer.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(load_input(analyzer, format="csdm"), desktop)

    def test_missing_csdm_plant_collection_is_not_confirmed_empty(self):
        data = json.loads((FIXTURES / "synthetic.csdm.json").read_bytes())
        del data["bombsPlanted"]
        path = self.directory / "missing.csdm.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(ValueError):
            load_input(path)

    def test_csdm_ignores_only_documented_post_score_plant(self):
        data = json.loads((FIXTURES / "synthetic.csdm.json").read_bytes())
        path = self.directory / "postscore.csdm.json"
        data["rounds"][0]["endOfficiallyTick"] = 140
        data["bombsPlanted"][0]["tick"] = 110
        path.write_text(json.dumps(data), encoding="utf-8")
        self.assertIsNone(load_input(path)["rounds"][0]["plant"])
        data["bombsPlanted"][0]["tick"] = 141
        path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(ValueError):
            load_input(path)
