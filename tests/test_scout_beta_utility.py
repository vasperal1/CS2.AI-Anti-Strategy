"""Synthetic beta utility evidence: preserve exact stage distinctions."""

import unittest

from bobby.scout_utility import extract_utility


ROOK = "10000000000000001"
NOVA = "10000000000000002"
OTHER = "10000000000000003"


class FixtureParser:
    def __init__(self, events, inventory):
        self.events = events
        self.inventory = inventory

    def parse_events(self, requested):
        return [(name, self.events[name]) for name in requested if name in self.events]

    def parse_event(self, name):
        return self.events.get(name, [])

    def parse_ticks(self, fields, *, ticks, players):
        return self.inventory


def inventory(sid, items, *, tick=250, alive=True, side=3):
    return {"steamid": sid, "tick": tick, "is_alive": alive, "team_num": side, "inventory": items}


def event(tick, who, weapon=None):
    return {"user_steamid": who, "tick": tick, "weapon": weapon}


class BetaUtilityTests(unittest.TestCase):
    def get_rows(self, events, samples):
        rows = extract_utility(FixtureParser(events, samples), start_tick=100,
                               freeze_tick=200, sample_tick=250, opening_end_tick=320,
                               player_ids={ROOK: "Rook", NOVA: "Nova"})
        return {(row["player_id"], row["item"]): row for row in rows}

    def test_purchase_inventory_release_and_detonation_are_independent(self):
        rows = self.get_rows({
            "item_purchase": [
                {"steamid": ROOK, "tick": 155, "item_name": "weapon_smokegrenade"},
                {"steamid": ROOK, "tick": 77, "item_name": "weapon_flashbang"},  # before buy window
                {"steamid": ROOK, "tick": 210, "item_name": "weapon_flashbang"},  # after buy window
            ],
            "weapon_fire": [
                event(180, ROOK, "smokegrenade"),  # before freeze
                event(285, ROOK, "smokegrenade"),
                event(321, ROOK, "smokegrenade"),  # after opening
                event(278, OTHER, "flashbang"),  # not the selected CT team
            ],
            "hegrenade_detonate": [event(291, NOVA)],
            "smokegrenade_detonate": [event(310, ROOK)],
            "inferno_startburn": [event(258, NOVA)],  # does not distinguish Molotov/incendiary
        }, [
            inventory(ROOK, ["weapon_usp_silencer"]),  # robust negative at that exact tick
            inventory(NOVA, ["weapon_usp_silencer", "weapon_hegrenade"]),
        ])
        self.assertEqual(set(rows), {(ROOK, "Smoke"), (NOVA, "HE grenade")})
        smoke = rows[ROOK, "Smoke"]
        self.assertIs(smoke["bought"], True)
        self.assertIs(smoke["carried"], False)
        self.assertIs(smoke["thrown"], True)
        self.assertIs(smoke["detonated"], True)
        self.assertEqual(smoke["evidence"]["purchase"]["ticks"], [155])
        self.assertEqual(smoke["evidence"]["inventory"], {"source": "inventory", "tick": 250, "count": 0})
        self.assertEqual(smoke["evidence"]["throw"]["ticks"], [285])
        self.assertEqual(smoke["detonationTick"], 310)
        he = rows[NOVA, "HE grenade"]
        self.assertIsNone(he["bought"])
        self.assertIs(he["carried"], True)
        self.assertIsNone(he["thrown"])
        self.assertIs(he["detonated"], True)
        self.assertIsNone(he["throwTick"])
        self.assertEqual(he["detonationTick"], 291)

    def test_conflicting_empty_stale_or_inapplicable_inventory_stays_unknown(self):
        events = {"weapon_fire": [event(294, ROOK, "flashbang")]}
        cases = [
            [inventory(ROOK, ["weapon_flashbang"]), inventory(ROOK, ["weapon_usp_silencer"])],
            [inventory(ROOK, [])],
            [inventory(ROOK, ["weapon_flashbang"], tick=249)],
            [inventory(ROOK, ["weapon_flashbang"], alive=False)],
            [inventory(ROOK, ["weapon_flashbang"], side=2)],
        ]
        for i, records in enumerate(cases):
            with self.subTest(case=i):
                row = self.get_rows(events, records)[ROOK, "Flashbang"]
                self.assertIsNone(row["carried"])
                self.assertIsNone(row["carryTick"])
                self.assertIs(row["thrown"], True)
                self.assertEqual(row["throwTick"], 294)
