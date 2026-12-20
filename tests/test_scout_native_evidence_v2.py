"""Evidence v2 stays lossless for native observations, with explicit gaps/caps."""
import unittest
from unittest.mock import patch

from bobby.scout_extract import _plan_round
from bobby.scout_native_evidence import CapturedNativeEvents, bomb_terminal, freeze_economy
from bobby.scout_saved_rules import _unpack


WINDOW={"roundNumber":1,"roundStartTick":100,"freezeEndTick":200,"roundEndTick":1000,
        "scoreEndTick":1000,"tickRate":64}


def event(tick,**extra):
    return {"tick":tick,"total_rounds_played":0,"is_warmup_period":False,**extra}


def terminal(kind="bomb_defused",*,changes=None):
    fields={"c4":-590,"site":170,"user_team_num":3 if kind=="bomb_defused" else 2}
    fields.update(changes or {})
    return {"bomb_planted":[event(400,c4=-590,site=170,user_team_num=2)],kind:[event(800,**fields)]}


class NativeEvidenceV2(unittest.TestCase):
    def test_terminal_uses_same_c4_not_nearest_or_unverified_event(self):
        for kind in ("bomb_defused","bomb_exploded"):
            self.assertEqual(bomb_terminal(terminal(kind),WINDOW,{"tick":400}),
                             {"status":"observed","tick":800,"kind":kind})
        for changed in ({"c4":-500},{"site":171},{"user_team_num":2},
                        {"is_warmup_period":None},{"total_rounds_played":1}):
            self.assertEqual(bomb_terminal(terminal(changes=changed),WINDOW,{"tick":400})["status"],"unknown")
        conflict=terminal()
        conflict["bomb_exploded"]=terminal("bomb_exploded")["bomb_exploded"]
        self.assertIsNone(bomb_terminal(conflict,WINDOW,{"tick":400})["tick"])
        self.assertIsNone(bomb_terminal(terminal(),WINDOW,{"tick":300})["tick"])

    def test_full_combat_keeps_same_tick_sources_and_environment_events(self):
        common={"user_steamid":"54","user_team_num":3,"user_X":15.0,"user_Y":-25.5,"user_Z":7.0,
                "dmg_health":15,"dmg_armor":2,"weapon":"hegrenade"}
        events={"player_hurt":[event(90,**common),event(440,attacker_steamid="72",attacker_team_num=2,**common),
                               event(440,attacker_steamid="73",attacker_team_num=3,**common),
                               event(447,**common),event(480,is_warmup_period=True)],
                "player_death":[event(800,attacker_steamid="72",attacker_team_num=2,**common)]}
        data=CapturedNativeEvents(events).round(WINDOW)
        hurts=data["player_hurt"]
        self.assertEqual(hurts["status"],"observed")
        self.assertEqual([r["sourceOrdinal"] for r in hurts["rows"]],[1,2,3])
        self.assertEqual([r["attacker"]["steamId"] for r in hurts["rows"]],["72","73",None])
        self.assertEqual(hurts["rows"][0]["victim"]["world"],{"x":15.0,"y":-25.5,"z":7.0})
        self.assertEqual(hurts["rows"][0]["damageHealth"],15)
        self.assertEqual(data["bomb_dropped"]["status"],"unavailable")
        with patch("bobby.scout_native_evidence.MAX_CAPTURED_EVENTS",1):
            self.assertEqual(CapturedNativeEvents(events).round(WINDOW)["player_hurt"]["status"],"limit_exceeded")

    def test_bomb_actor_location_not_mislabeled_as_bomb_or_effect_xyz(self):
        source={"user_steamid":"72","user_team_num":2,"user_X":8.0,"user_Y":0.0,"user_Z":17.0}
        events={"bomb_dropped":[event(240,entindex=313,**source)],
                "flashbang_detonate":[event(270,x=100.0,y=5.0,z=9.0,**source)],
                "inferno_startburn":[event(290,x=500.0,y=6.0,z=25.0,**source)]}
        out=CapturedNativeEvents(events).round(WINDOW)
        dropped=out["bomb_dropped"]["rows"][0]
        self.assertIsNone(dropped["eventWorld"])
        self.assertEqual(dropped["actor"]["world"]["x"],8.0)
        flash=out["flashbang_detonate"]["rows"][0]
        self.assertEqual(flash["effectWorld"]["x"],100.0)
        self.assertEqual(flash["thrower"]["world"]["x"],8.0)
        self.assertEqual(out["molotov_detonate"]["status"],"unavailable")

    def test_exact_freeze_economy_keeps_raw_inventory_and_value(self):
        def sample(tick,steamid):
            return {"tick":tick,"steamid":steamid,"team_num":2,"current_equip_value":2900,
                    "inventory_as_ids":[16,45,49],"inventory":["M4A4","Smoke Grenade","C4"]}
        rows=[sample(200,"2"),sample(201,"3")]
        packet=freeze_economy(rows,[{"id":"2","side":"T"},{"id":"3","side":"T"}],200)
        self.assertEqual(packet["status"],"partial")
        self.assertEqual(len(packet["players"]),1)
        self.assertEqual(packet["players"][0]["equipmentValue"],2900)
        self.assertEqual(packet["players"][0]["inventoryItemIds"],[16,45,49])
        self.assertIsNone(_unpack([[200,[["2",True,True,2,True,"Mid",1,2,3,None]]]])[200]["2"]["yaw"])
        self.assertNotIn("yaw",_unpack([[200,[["2",True,True,2,True,"Mid",1,2,3]]]])[200]["2"])

    def test_legacy_contact_pins_no_longer_overwrite_full_combat_packet(self):
        expected={"damage":[{"tick":420},{"tick":422}],"kill":[{"tick":480}],
                  "coverage":{"damage":"complete","kill":"complete"},"uncertainTicks":{"damage":[],"kill":[]}}
        def contacts(*args,full_combat,**kwargs):
            full_combat.update(expected)
            return {"firstDamage":[{"tick":420}],"firstKill":[{"tick":480}],"finalKills":[]}
        with patch("bobby.scout_extract.select_contacts",side_effect=contacts):
            result=_plan_round(None,lambda *a,**k:[],[],WINDOW,terminal(),compact=True,map_name="de_ancient")
        self.assertEqual(result[6]["combat"],expected)
        self.assertEqual(result[0][420],"First opposing damage")
        self.assertEqual(result[6]["bomb_terminal"]["tick"],800)
