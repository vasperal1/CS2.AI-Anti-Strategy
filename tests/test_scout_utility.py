"""Synthetic unit tests for the demo-library adapter; no proprietary fixture."""

import unittest

from bobby.scout_utility import extract_utility


CT = 76561199999999997
OPPONENT = 76561199999999999


class Decoder:
    def __init__(self, *, events=None, inventory=None):
        self.events = events or {}
        self.inventory = inventory

    def parse_event(self, name):
        return self.events.get(name, [])

    def parse_events(self, names):
        return [(name, self.events[name]) for name in names if name in self.events]

    def parse_ticks(self, properties, *, ticks, players):
        if self.inventory is None:
            raise RuntimeError("inventory unavailable")
        return self.inventory


def parse(parser, **kwargs):
    return extract_utility(parser, start_tick=100, freeze_tick=200, opening_end_tick=500,
                           player_ids={str(CT): "Fixture CT"}, **kwargs)


def item(tick, item_name, steamid=CT):
    return {"item_name": item_name, "steamid": steamid, "tick": tick}


def fire(tick, weapon, steamid=CT):
    return {"tick": tick, "weapon": weapon, "user_steamid": str(steamid)}


def inventory(tick, items, player=CT, team=3, alive=True):
    return {"tick": tick, "steamid": player, "team_num": team,
            "is_alive": alive, "inventory": items}


class TestUtility(unittest.TestCase):
    def test_windows_and_actor_and_exact_stages(self):
        rows = parse(Decoder(events={
            "item_purchase": [
                item(99, "HE grenade"), item(201, "HE grenade"),
                item(100, "Flashbang"), item(200, "High Explosive Grenade", OPPONENT),
            ],
            "weapon_fire": [
                fire(199, "weapon_hegrenade"), fire(501, "weapon_hegrenade"),
                fire(203, "weapon_hegrenade", OPPONENT), fire(500, "weapon_flashbang"),
                fire(310, "weapon_ak47"),
            ],
            "flashbang_detonate": [fire(500, "weapon_flashbang"), fire(504, "weapon_flashbang")],
        }, inventory=[inventory(200, ["USP-S", "Flashbang"])]))
        self.assertEqual([v["item"] for v in rows], ["Flashbang"])
        row = rows[0]
        self.assertEqual(row["player_id"], str(CT))
        self.assertTrue(row["bought"])
        self.assertTrue(row["carried"])
        self.assertTrue(row["thrown"])
        self.assertTrue(row["detonated"])
        self.assertEqual(row["purchaseTick"], 100)
        self.assertEqual(row["carryTick"], 200)
        self.assertEqual(row["throwTick"], 500)
        self.assertEqual(row["detonationTick"], 500)

    def test_effect_is_not_release_and_purchase_is_not_carry(self):
        rows = parse(Decoder(events={
            "item_purchase": [item(130, "Smoke Grenade")],
            "smokegrenade_detonate": [fire(230, "weapon_smokegrenade")],
        }, inventory=[inventory(200, ["USP-S", "Knife"])]))
        row, = rows
        self.assertEqual(row["item"], "Smoke")
        self.assertTrue(row["bought"])
        self.assertFalse(row["carried"])  # Known negative at this exact tick only.
        self.assertIsNone(row["thrown"])
        self.assertTrue(row["detonated"])
        self.assertIsNone(row["throwTick"])
        self.assertEqual(row["detonationTick"], 230)

    def test_conflicting_and_missing_inventories_are_unknown(self):
        buys = {"item_purchase": [item(130, "Smoke Grenade")]}
        for sample in (None,
                       [inventory(199, ["USP-S", "Smoke Grenade"])],
                       [inventory(200, ["USP-S"], alive=False)],
                       [inventory(200, ["USP-S"], team=2)],
                       [inventory(200, ["USP-S"]), inventory(200, ["USP-S", "Smoke Grenade"])]):
            with self.subTest(sample=sample):
                row, = parse(Decoder(events=buys, inventory=sample))
                self.assertTrue(row["bought"])
                self.assertIsNone(row["carried"])
                self.assertIsNone(row["thrown"])

    def test_carry_can_have_unknown_purchase_and_preserves_count(self):
        row, = parse(Decoder(inventory=[
            inventory(300, ["USP-S", "Flashbang", "Flashbang"]),
            inventory(200, ["USP-S", "Smoke Grenade"]),
        ]), sample_tick=300)
        self.assertIsNone(row["bought"])
        self.assertTrue(row["carried"])
        self.assertEqual(row["evidence"]["inventory"]["count"], 2)
        self.assertIsNone(row["thrown"])

    def test_no_positive_evidence_never_fabricates_a_status(self):
        rows = parse(Decoder(events={"item_purchase": [item(130, "Kevlar Vest")]},
                             inventory=[inventory(200, ["USP-S", "Knife"])]))
        self.assertEqual(rows, [])
        self.assertEqual(parse(Decoder()), [])
        with self.assertRaises(ValueError):
            parse(Decoder(), sample_tick=501)

    def test_selected_side_controls_inventory_sample(self):
        decoder = Decoder(inventory=[
            inventory(200, ["Glock-18", "HE grenade"], team=2),
            inventory(200, ["USP-S", "Smoke Grenade"], team=3),
        ])
        self.assertEqual([r["item"] for r in parse(decoder, side="T")], ["HE grenade"])
        self.assertEqual([r["item"] for r in parse(decoder, side="CT")], ["Smoke"])
        with self.assertRaises(ValueError):
            parse(decoder, side="SPECTATOR")


if __name__ == "__main__":
    unittest.main()
