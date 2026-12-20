"""Regression safeguards for the private Batch 2 evidence bridge."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from bobby.scout_contacts import select_contacts
from bobby.scout_extract import _attach_batch2, _batch2_death_liveness, _batch2_native_utility
from bobby.scout_server import ScoutRequestHandler, _without_batch2, _write_worker_response


def encode(payload):
    return json.dumps(payload, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode("ascii")


ROSTER = [{"id": "1", "label": "Blue", "side": "CT"}, {"id": "2", "label": "Orange", "side": "T"}]


def hit(tick, **extra):
    return {"tick": tick, "is_warmup_period": False, "attacker_steamid": 2, "user_steamid": 1,
            "attacker_team_num": 2, "user_team_num": 3, "dmg_health": 10, "dmg_armor": 2,
            "weapon": "ak47", "attacker_last_place_name": "LongA",
            "user_last_place_name": "BombsiteA", **extra}


class Batch2BridgeTests(unittest.TestCase):
    def test_full_combat_does_not_change_openers_or_serialize_private_rows(self):
        source = {"player_hurt": [hit(205), hit(234), hit(260), hit(265), hit(401), hit(270, is_warmup_period=True)],
                  "player_death": [hit(302)]}
        before = select_contacts(source, ROSTER, freeze_tick=200, end_tick=400)
        full = {}
        after = select_contacts(source, ROSTER, freeze_tick=200, end_tick=400, full_combat=full)
        self.assertEqual(encode(before), encode(after))
        self.assertEqual([e["tick"] for e in after["firstDamage"]], [205])
        self.assertEqual([e["tick"] for e in full["damage"]], [205, 234, 260, 265])
        self.assertEqual([e["tick"] for e in full["kill"]], [302])
        self.assertEqual(full["coverage"], {"damage": "complete", "kill": "complete"})
        self.assertEqual(full["damage"][0]["victimNativeCallout"], "BombsiteA")
        self.assertNotIn("weaponEvidence", full["damage"][0])
        self.assertNotIn(b"234", encode(after))

    def test_affirmative_and_absent_streams_require_different_proof(self):
        source = {"player_hurt": [hit(209), hit(285, user_team_num=None), {"unclocked": True}]}
        full = {}
        summary = select_contacts(source, ROSTER, freeze_tick=200, end_tick=400, full_combat=full)
        self.assertEqual(full["uncertainTicks"], {"damage": [None, 285], "kill": []})
        self.assertEqual(full["coverage"], {"damage": "partial", "kill": "unavailable"})
        self.assertEqual(summary["coverage"]["damage"], "unknown")
        self.assertEqual([d["tick"] for d in full["damage"]], [209])
        with patch("bobby.scout_contacts._BATCH2_MAX_CONTACTS", 1):
            old = select_contacts({"player_death": [hit(208), hit(209)]}, ROSTER, freeze_tick=200, end_tick=400)
            source = {"player_death": [hit(208), hit(209)]}
            out = {}
            self.assertEqual(select_contacts(source, ROSTER, freeze_tick=200, end_tick=400, full_combat=out), old)
            self.assertEqual(out["coverage"]["kill"], "unavailable")
            self.assertEqual(out["uncertainTicks"]["kill"], [None])
            self.assertEqual(out["kill"], [])

    def test_utility_never_treats_throwers_native_callout_as_an_effect(self):
        thrower = {"user_steamid": 2, "user_team_num": 2, "tick": 242, "is_warmup_period": False,
                   "user_last_place_name": "BombsiteB", "entityid": 313}
        affirmed = {**thrower, "detonation_last_place_name": "BombsiteA", "entityid": 314}
        actors = {"flashbang_detonate": [thrower, affirmed, {**affirmed, "tick": 244, "user_team_num": 3}]}
        self.assertEqual(_batch2_native_utility(actors, ROSTER, 200, 400),
                         [{"id": "flashbang_detonate:242:314", "tick": 242, "side": "T",
                           "source": "flashbang_detonate", "nativeCallout": "BombsiteA",
                           "locationSource": "native_effect_callout", "entityId": 314}])
        self.assertEqual(_batch2_native_utility({"flashbang_detonate": [affirmed, affirmed]}, ROSTER, 200, 400), [])

    def test_reused_regulation_death_liveness_requires_exact_unique_match(self):
        death = hit(250, attacker_is_alive=True, total_rounds_played=2)
        combat = {}
        select_contacts({"player_death": [death]}, ROSTER, freeze_tick=200, end_tick=400, full_combat=combat)
        report = {"source": {"demoSha256": "digest"}, "round": 3}

        def derive(rows, *, digest="digest"):
            return _batch2_death_liveness(combat, SimpleNamespace(digest=digest, rows=rows), report)["kill"][0]

        self.assertIs(derive([death])["attackerAliveAtEvent"], True)
        self.assertIs(derive([{**death, "attacker_is_alive": False}])["attackerAliveAtEvent"], False)
        for bad in ([], [death, death], [{**death, "tick": 251}],
                    [{**death, "attacker_team_num": 3}], [{**death, "total_rounds_played": 1}],
                    [{**death, "attacker_is_alive": None}]):
            self.assertNotIn("attackerAliveAtEvent", derive(bad))
        self.assertNotIn("attackerAliveAtEvent", derive([death], digest="other"))
        self.assertNotIn("attackerAliveAtEvent", combat["kill"][0])

    def test_attach_keeps_old_moments_and_only_exposes_compact_per_side_payload(self):
        core = [{"side": s, "tactics": {"primaryLabel": s}} for s in ("CT","T")]
        moments = [{"id": "tick-200", "tick": 200}, {"id": "tick-220", "tick": 220},
                   {"id": "tick-230", "tick": 230}, {"id": "tick-230", "tick": 230}]
        report = {"teamOptions": core, "tactics": core[1]["tactics"], "routes": [],
                  "contacts": {}, "plant": None, "moments": moments}
        before = deepcopy(report)
        candidate = lambda tick: {"1": {"tick": tick, "steamid": "1", "is_alive": True, "team_num": 3,
                                        "last_place_name": "BombsiteA", "X": -581, "Y": 404, "Z": 11}}
        data = {tick: candidate(tick) for tick in (200, 215, 220, 230)}
        data[200]["1"].pop("Z")
        source = {"freezeEndTick": 200, "roundEndTick": 400, "mapName": "de_dust2",
                  "roundNumber": 13, "regulationHalf": 2, "verifiedRosterSwap": True,
                  "firstPistolFireTick": 206, "firstPistolWeapon": "glock", "winnerSide": "T"}

        def derive(**args):
            self.assertEqual(args["window"]["scoreEndTick"], 400)
            self.assertEqual(args["retained_moments"], {200: "tick-200", 220: "tick-220"})
            self.assertEqual([f["tick"] for f in args["frames"]], [200, 220])
            self.assertEqual(args["frames"][0]["players"][0]["world"], {"x": -581, "y": 404, "z": None})
            self.assertEqual(args["frames"][1]["players"][0]["world"]["z"], 11)
            self.assertEqual(args["combat"], {"sensitive": "not public"})
            return {"side": args["side"]}

        fake_module = SimpleNamespace(derive_batch2=derive)
        with patch.dict("sys.modules", {"bobby.scout_batch2": fake_module}):
            _attach_batch2(report, ROSTER, [], data, source, {"combat": {"sensitive": "not public"}, "utility": []})
        self.assertNotIn("scoreEndTick", source)
        self.assertEqual(report["tactics"]["batch2"], {"side": "T"})
        self.assertEqual([x["tactics"]["batch2"]["side"] for x in report["teamOptions"]], ["CT","T"])
        self.assertEqual(report["moments"], before["moments"])
        self.assertEqual(_without_batch2({"rounds": [report]}), {"rounds": [before]})
        self.assertNotIn(b"sensitive", encode(report))

    def test_worker_and_http_cap_strip_batch2_before_older_byte_identical_payload(self):
        prior = {"mode": "pistols", "rounds": [{
            "tactics": {"primaryLabel": "Earlier", "loadoutTier": "pistol"},
            "teamOptions": [{"tactics": {"primaryLabel": "Earlier", "loadoutTier": "pistol"}}],
            "moments": [{"tick": 210, "id": "tick-210"}],
            "plant": {"tick": 210, "moment": "tick-210"},
        }]}
        new = deepcopy(prior)
        row = new["rounds"][0]
        row["tactics"]["batch2"] = row["teamOptions"][0]["tactics"]["batch2"] = {
            "postPlant": {"plantTick": 210, "plantMoment": "tick-210"},
        }
        remember = deepcopy(new)
        self.assertIsNone(_without_batch2(prior))
        self.assertEqual(encode(_without_batch2(new)), encode(prior))

        class Handler:
            def _finish(self, status, body, content_type):
                self.result = status, body, content_type

        with TemporaryDirectory() as temp:
            output = Path(temp, "wire.json")
            for payload in (new, prior):
                with patch("bobby.scout_server.MAX_RESPONSE_BYTES", len(encode(payload))):
                    _write_worker_response(output, new, "pistols")
                    self.assertEqual(output.read_bytes(), encode(payload))
                    handler = Handler()
                    ScoutRequestHandler._json(handler, 200, new)
                    self.assertEqual(handler.result, (200, encode(payload), "application/json; charset=utf-8"))
        self.assertEqual(new, remember)


if __name__ == "__main__":
    unittest.main()
