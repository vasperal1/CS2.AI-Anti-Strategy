"""Training-only projection of authoritative saved native facts."""
import unittest

from bobby.scout_studio import _utility
from bobby.training_native_contacts import derive_contacts
from bobby.training_pack_revision import compact_player_states, project_pack

CT = {"steamId": "ct", "side": "CT"}
T = {"steamId": "t", "side": "T"}
ROSTER = [{"id": "ct", "side": "CT"}, {"id": "t", "side": "T"}]


def at(tick, weapon, *, hp=None, armor=None, attacker=T, victim=CT, warmup=False):
    return {"isWarmup": warmup, "tick": tick, "weapon": weapon, "damageHealth": hp,
            "damageArmor": armor, "attacker": attacker, "victim": victim}


def derive(hurt=(), deaths=(), hurt_status="observed", death_status="observed"):
    return derive_contacts({"schemaVersion": 2, "tickClock": "demo", "combat": {
        "player_hurt": {"status": hurt_status, "rows": hurt},
        "player_death": {"status": death_status, "rows": deaths},
    }}, ROSTER, 4700, 4900)


class TrainingNative(unittest.TestCase):
    def test_utility_chip_never_starts_tactical_clock(self):
        sample = derive([at(4800,"smokegrenade",hp=1), at(4812,"glock",hp=14)])
        self.assertEqual(sample["first_damage"]["tick"], 4800)
        self.assertEqual(sample["first_gun_contact"]["tick"], 4812)
        self.assertEqual(sample["first_gun_contact"]["contact_kind"], "ballistic")
        lethal = derive([at(4800,"smokegrenade",hp=1), at(4812,"glock",hp=14)], [at(4806,"hegrenade")])
        self.assertEqual(lethal["first_gun_contact"]["tick"], 4806)
        self.assertEqual(lethal["first_gun_contact"]["contact_kind"], "lethal_utility")

    def test_same_tick_events_and_neutral_damage(self):
        wrong = [at(4790,"glock",hp=12,attacker=CT), at(4791,"glock",hp=10,warmup=True),
                 at(4792,"world",hp=12,attacker={}), at(4793,"glock",hp=9,victim=T)]
        first = derive([*wrong, at(4800,"glock",hp=0,armor=6),
                        at(4800,"usp_silencer",hp=7,attacker=CT,victim=T)])
        self.assertEqual(len(first["first_damage"]["events"]), 1)
        self.assertEqual(len(first["first_gun_contact"]["events"]), 2)
        self.assertEqual(first["first_gun_contact"]["tick"], 4800)

    def test_missing_stream_or_old_tick_is_not_evidence(self):
        incomplete = derive([at(4800,"glock",hp=12)], death_status="unavailable")
        self.assertEqual(incomplete["first_damage"]["status"], "observed")
        self.assertEqual(incomplete["first_gun_contact"]["status"], "unknown")
        old = {"rounds":[{"evidence":{"first_contact":{"tick":4800}}}]}
        clean = project_pack(old)
        self.assertNotIn("first_contact", clean["rounds"][0]["evidence"])
        self.assertIsNone(clean["rounds"][0]["evidence"]["first_gun_contact"]["tick"])
        self.assertEqual(project_pack(old,archive=True)["rounds"][0]["evidence"]["first_contact"]["tick"], 4800)

    def test_fire_uses_ignition_and_listener_coverage(self):
        def payload(state, rows):
            return {"utility":{"inferno_startburn":{"rows":rows,"status":state},
                               "molotov_detonate":{"rows":[at(4800,"molotov")],"status":"observed"}}}
        clean = _utility(payload("observed", [at(4800,"molotov")]), 4700, 4900)
        self.assertNotIn("molotov_detonate",clean)
        self.assertEqual(clean["inferno_startburn"]["observed_count"], 1)
        for status, expected in [("observed","none_observed"), ("partial","partial"), ("unavailable","unavailable")]:
            row = _utility(payload(status, []),4700,4900)["inferno_startburn"]
            self.assertEqual((row["status"],row["observed_count"]),(expected,0))

    def test_compact_only_verified_deaths_and_preserve_false_and_zero(self):
        src = {"status":"observed","players":[
            {"player":"Player-1","side":"CT","is_alive":False,"balance":0,"health":0,"last_place_name":"Cave"},
            {"player":"Player-2","side":"CT","is_alive":None,"balance":0,"spotted":False},
            {"player":"Player-6","side":"T","is_alive":True,"balance":0,"spotted":False}]}
        out = compact_player_states(src)
        self.assertEqual(out["status"],"partial")
        self.assertEqual(out["missing_fields"],["is_alive"])
        self.assertEqual(out["players"][0],{"player":"Player-1","side":"CT","is_alive":False,"balance":0,"last_place_name":"Cave"})
        self.assertIs(out["players"][1]["spotted"],False)
        self.assertEqual(out["players"][1]["balance"],0)
        self.assertIsNone(src["players"][1]["is_alive"])

if __name__ == "__main__":
    unittest.main()

