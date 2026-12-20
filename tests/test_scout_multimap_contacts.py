"""Exact evidence regression: distinguish damage, kills and tied actors."""

import unittest

from bobby.scout_contacts import select_contacts


CT1 = "10000000000000001"
CT2 = "10000000000000002"
CT3 = "10000000000000003"
T1 = "10000000000000051"
T2 = "10000000000000052"
T3 = "10000000000000053"
T4 = "10000000000000054"
ROSTER = [{"id": sid, "side": side, "label": f"Fictional {i}"}
          for i, (sid, side) in enumerate(((CT1, "CT"), (CT2, "CT"), (CT3, "CT"),
                                           (T1, "T"), (T2, "T"), (T3, "T"), (T4, "T")))]


def event(tick, attacker=CT1, victim=T1, *, attacker_side=3, victim_side=2,
          health=5, armor=0, warmup=False):
    return {"tick": tick, "is_warmup_period": warmup, "attacker_steamid": int(attacker),
            "user_steamid": int(victim), "attacker_team_num": attacker_side, "user_team_num": victim_side,
            "dmg_health": health, "dmg_armor": armor, "weapon": "glock",
            "attacker_last_place_name": "CTSpawn", "user_last_place_name": "TSpawn"}


class MultimapContactTests(unittest.TestCase):
    def contacts(self, *, damage, kills):
        return select_contacts({"player_hurt": damage, "player_death": kills,
                                "weapon_fire": [], "hegrenade_detonate": []},
                               ROSTER, freeze_tick=100, end_tick=200)

    def test_earlier_damage_is_not_a_kill_and_same_tick_actors_survive(self):
        result = self.contacts(damage=[
            event(95),                              # Outside the regulation window.
            event(101, victim=CT3, victim_side=3),  # Friendly damage isn't enemy contact.
            event(102, health=0, armor=0),          # No recorded damage.
            event(103, warmup=True),
            event(108, health=0, armor=2),          # Real armor damage, not a kill.
            event(130),
        ], kills=[
            event(99), event(106, victim=CT3, victim_side=3),
            event(130, CT1, T1), event(130, CT2, T2),
            event(200, CT2, T3), event(200, CT3, T4),  # Scoring tick itself is live for evidence.
            event(201),  # Must be excluded from the last group.
        ])
        self.assertEqual(result["coverage"]["damage"], "observed")
        self.assertEqual(result["coverage"]["kill"], "observed")
        self.assertEqual(result["coverage"]["finalKill"], "observed")
        self.assertEqual([e["tick"] for e in result["firstDamage"]], [108])
        self.assertEqual([(e["tick"], e["attackerId"], e["victimId"]) for e in result["firstKill"]],
                         [(130, CT1, T1), (130, CT2, T2)])
        self.assertEqual([(e["tick"], e["attackerId"], e["victimId"]) for e in result["finalKills"]],
                         [(200, CT2, T3), (200, CT3, T4)])
        for group in ("firstKill", "finalKills"):
            self.assertEqual(len({e["id"] for e in result[group]}), 2,
                             "A same-tick event lost its distinct identity")
            self.assertEqual(len({e["moment"] for e in result[group]}), 1,
                             "Same-tick events must point to the same exact replay moment")

    def test_earlier_or_tied_unknown_actor_suppresses_unverified_first(self):
        for tick in (110, 125):
            with self.subTest(tick=tick):
                uncertain = event(tick)
                uncertain["attacker_team_num"] = 2  # Historical roster explicitly says CT.
                result = self.contacts(damage=[], kills=[uncertain, event(125, CT2, T2)])
                self.assertEqual(result["coverage"]["kill"], "unknown")
                self.assertEqual(result["firstKill"], [])

    def test_no_valid_enemy_kill_does_not_reuse_damage_pin(self):
        result = self.contacts(damage=[event(100)], kills=[event(99)])
        self.assertEqual(result["coverage"]["damage"], "observed")
        self.assertEqual(result["coverage"]["kill"], "none_observed")
        self.assertEqual([e["tick"] for e in result["firstDamage"]], [100])
        self.assertEqual(result["firstKill"], [])
        self.assertEqual(result["finalKills"], [])

    def test_empty_kill_stream_remains_unknown(self):
        result = self.contacts(damage=[event(100)], kills=[])
        self.assertEqual(result["coverage"]["kill"], "unknown")
        self.assertEqual(result["coverage"]["finalKill"], "unknown")
        self.assertEqual(result["firstKill"], [])
