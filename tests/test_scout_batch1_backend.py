"""Batch 1 extractor handoff and optional wire budget; no native dependency."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from bobby.scout_economy import classify_economy, compact_round_economy
from bobby.scout_extract import _attach_batch1, _awp_inventory_holders, _native_tactical_frame
from bobby.scout_server import ScoutRequestHandler, _without_batch1, _write_worker_response


def wire(value):
    return json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode("ascii")


def kits(roster, tick):
    return [
        {"steamid": p["id"], "tick": tick, "team_num": 2 if p["side"] == "T" else 3,
         "inventory_as_ids": [42, 9 if p["id"] == "5" else 7],
         "armor_value": 100, "has_helmet": False, "has_defuser": False,
         "is_alive": True, "is_warmup_period": False, "is_freeze_period": False}
        for p in roster
    ]


class Batch1BackendTests(unittest.TestCase):
    def test_only_exact_complete_freeze_end_awp_ids_survive_private_projection(self):
        roster = [{"id": str(i), "side": "T" if i <= 5 else "CT"} for i in range(1, 11)]
        freeze = 3200
        samples = kits(roster, freeze)

        def evaluate(rows, *, status="read"):
            return {**classify_economy(rows, roster, freeze_tick=freeze, phase="regulation_buy"),
                    "snapshotStatus": status}

        full = evaluate(samples)
        self.assertEqual(_awp_inventory_holders(full, freeze), {"T": ["5"], "CT": []})
        self.assertEqual(_awp_inventory_holders(full, freeze + 1), {"T": None, "CT": None})
        self.assertNotIn("inventoryItemIds", str(compact_round_economy(full)))
        self.assertNotIn("playerId", str(compact_round_economy(full)))

        wrong_tick = [*samples[:4], {**samples[4], "tick": freeze - 1}, *samples[5:]]
        duplicate = [*samples, samples[4]]
        unknown = [*samples[:4], {**samples[4], "inventory_as_ids": [42, 999999]}, *samples[5:]]
        for bad in (wrong_tick, duplicate, unknown, samples[1:]):
            with self.subTest(case=bad[0]):
                self.assertEqual(_awp_inventory_holders(evaluate(bad), freeze), {"T": None, "CT": []})
        self.assertEqual(_awp_inventory_holders(evaluate([], status="unavailable"), freeze),
                         {"T": None, "CT": None})

    def test_phase_off_grid_native_frames_and_optional_pin_limit(self):
        freeze = 100
        roster = [{"id": "11", "side": "T", "label": "Example"}]
        by_tick = {
            tick: {"11": {"tick": tick, "steamid": "11", "team_num": 2, "is_alive": True,
                          "last_place_name": "LongA", "X": 3, "Y": -5, "Z": 12}}
            for tick in (100, 101, 102, 103, 104, 105, 132)
        }
        by_tick[104]["11"] = {**by_tick[104]["11"], "tick": 103}  # Misindexed player.
        source = {"freezeEndTick": freeze, "roundEndTick": 950, "tickRate": 64,
                  "roundNumber": 1, "firstPistolFireTick": 111, "mapName": "de_dust2"}
        team = {"side": "T", "tactics": {"primaryLabel": "Existing tactic"}}
        report = {"teamOptions": [team], "tactics": team["tactics"], "contacts": {}, "routes": [],
                  "plant": None, "moments": [{"id": "tick-132", "tick": 132, "players": []}]}
        route_frames = [result for tick in range(100, 106)
                        if (result := _native_tactical_frame(tick, by_tick[tick], roster, "de_dust2"))]

        def derive(**kwargs):
            self.assertEqual(kwargs["window"]["roundPhase"], "regulation_pistol")
            self.assertIsNone(kwargs["awp_player_ids_by_side"])
            frames = {row["tick"]: row["players"][0] for row in kwargs["frames"]}
            self.assertEqual(frames[132]["nativeCallout"], "LongA")
            self.assertEqual(frames[132]["callout"], "Long A")
            self.assertEqual(frames[132]["world"], {"x": 3, "y": -5, "z": 12})
            self.assertNotIn(104, frames)
            return {"loadoutTier": "pistol"}

        def bind(proposal, retained):
            self.assertEqual(set(retained), {100, 101, 102, 103, 132})
            return proposal

        with (patch("bobby.scout_batch1.derive_batch1", side_effect=derive),
              patch("bobby.scout_batch1.batch1_anchor_ticks", return_value=(132, 99, 104, 100, 101, 102, 103, 105)),
              patch("bobby.scout_batch1.bind_batch1", side_effect=bind)):
            _attach_batch1(report, roster, route_frames, by_tick, None, None,
                           source, awp_holders_by_side=None)
        self.assertNotIn("roundPhase", source)
        self.assertEqual(report["tactics"], {"primaryLabel": "Existing tactic", "loadoutTier": "pistol"})
        self.assertEqual(report["batch1AddedMomentIds"], [f"tick-{tick}" for tick in range(100, 104)])
        self.assertEqual([m["tick"] for m in report["moments"]], [100, 101, 102, 103, 132])

    def test_worker_and_http_drop_only_batch1_to_existing_limit(self):
        prior = {"mode": "regulation", "rounds": [{
            "plant": {"site": "A", "moment": "tick-21"},
            "plantEvidenceCoverage": {"status": "observed"},
            "contacts": {"firstDamage": [{"tick": 20}]},
            "moments": [{"id": "tick-20", "tick": 20}, {"id": "tick-21", "tick": 21}],
            "tactics": {"primaryLabel": "Old", "anchorMoment": "tick-21"},
            "tacticalAddedMomentIds": ["tick-21"],
            "teamOptions": [{"tactics": {"primaryLabel": "Old", "anchorMoment": "tick-21"}}],
            "flashFollowupEvidence": {"rule": "prior"},
        }]}
        new = deepcopy(prior)
        row = new["rounds"][0]
        row["batch1AddedMomentIds"] = ["tick-24"]
        row["moments"].append({"id": "tick-24", "tick": 24})
        fields = {"loadoutTier": "full", "awpPositions": [{"earlyMoment": "tick-24"}], "openingDuel": None}
        row["tactics"].update(fields)
        row["teamOptions"][0]["tactics"].update(fields)
        snapshot = deepcopy(new)
        self.assertEqual(_without_batch1(new), prior)
        self.assertIsNone(_without_batch1(prior))
        self.assertEqual(new, snapshot)

        class Handler:
            def _finish(self, status, body, kind):
                self.result = (status, body, kind)

        with TemporaryDirectory() as tmp:
            output = Path(tmp) / "response.json"
            for limit, want in ((len(wire(prior)), prior), (len(wire(new)), new)):
                with (self.subTest(limit=limit),
                      patch("bobby.scout_server.MAX_REGULATION_RESPONSE_BYTES", limit)):
                    _write_worker_response(output, new, "regulation")
                    self.assertEqual(output.read_bytes(), wire(want))
                    handler = Handler()
                    ScoutRequestHandler._json(handler, 200, new)
                    self.assertEqual(handler.result, (200, wire(want), "application/json; charset=utf-8"))
            self.assertEqual(new, snapshot)


if __name__ == "__main__":
    unittest.main()
