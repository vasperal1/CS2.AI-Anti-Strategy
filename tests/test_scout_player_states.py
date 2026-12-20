"""Exact optional player-state telemetry, capacity and opt-in cache refresh."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from bobby.scout_extract import _snapshot_rows
from bobby.scout_player_states import (
    NATIVE_DUCKED, classify_team_buy, collect_player_states, is_effectively_blind,
    is_stealth_moving, was_spotted_at_tick,
)
from bobby.scout_saved_rules import capture_rules, join_report, split_report
from bobby.scout_server import _write_worker_response
from test_scout_batch_http import fixture_round
import test_scout_local_service as fixture


class PlayerStates(unittest.TestCase):

    @staticmethod
    def actor(n, tick=110, **extra):
        return {"tick":tick,"steamid":n,"team_num":2 if n<=5 else 3,"is_alive":True,
                "current_equip_value":2400,"health":100,"balance":1800,"armor_value":90,
                "inventory":["Classic Knife","AK-47","Glock-18","Smoke Grenade","Flashbang","Flashbang"],
                "active_weapon_name":"AK-47","has_helmet":True,"has_defuser":False,
                "is_walking":False,NATIVE_DUCKED:True,"yaw":-15.5,"flash_duration":3.3,
                "is_scoped":False,"is_defusing":False,"spotted":True,"last_place_name":"BombsiteB",**extra}

    def test_exact_tick_historical_actor_and_independent_freeze(self):
        dg="a"*64
        roster=[{"id":str(i),"side":"T" if i<=5 else "CT"} for i in range(1,11)]
        moments=[{"id":f"tick-{t}","tick":t} for t in (110,137,165,210)]
        moments[1]["replayOverlay"]={"ruleset":"bobby-replay-overlay-v1","demoSha256":dg,
                                     "roundNumber":2,"tick":137,"flashes":[
            {"playerId":"1","source":"player_blind","remainingSeconds":1.23,"effectId":"flashbang_detonate:9"}]}
        rnd={"id":dg+":r2","round":2,"source":{"roundNumber":2,"demoSha256":dg,"freezeEndTick":110,"roundEndTick":210},
             "roster":roster,"moments":moments}
        freeze={str(n):self.actor(n) for n in range(1,11)}
        indexed={110:freeze,137:{
             "1":self.actor(1,137,inventory=["C4 Explosive","USP-S","High Explosive Grenade"]),
             "2":self.actor(2,137,spotted=True,is_alive=False,inventory=[]),
             "3":self.actor(3,137,team_num=3),
             "4":None,
             "5":self.actor(5,136),
             "6":self.actor(6,137,inventory=["C4 Explosive"]),
             "7":self.actor(7,137,inventory=["new unknown item"]),
             },
             166:{"1":self.actor(1,166)},
             210:{"1":self.actor(1,210,health=0,flash_duration=6)}
        }
        block=collect_player_states(rnd,indexed,freeze_actors={k:v for k,v in freeze.items() if k!="10"})
        self.assertEqual(set(block["samples"]),{"110","137","210"})
        self.assertEqual(block["team_economy"],{"T":{"team_equip_value":12000,"buy_type":"force","sample_tick":110},
                                               "CT":{"team_equip_value":None,"buy_type":None,"sample_tick":None}})
        frame=block["samples"]["137"]
        self.assertEqual(set(frame),{"1","2","6","7"})
        self.assertTrue(frame["1"]["has_c4"])
        self.assertEqual(frame["1"]["secondary"],"usp_silencer")
        self.assertEqual(frame["1"]["utility"]["hegrenade"],1)
        self.assertEqual(frame["1"]["flash_remaining_seconds"],1.23)
        self.assertEqual(frame["1"]["flash_duration"],3.3)
        self.assertEqual(frame["1"]["is_ducking"],True)
        self.assertEqual(block["samples"]["110"]["1"]["primary"],"ak47")
        self.assertEqual(block["samples"]["110"]["1"]["utility"]["flashbang"],2)
        self.assertFalse(block["samples"]["110"]["1"]["has_c4"])
        self.assertIsNone(block["samples"]["110"]["1"]["flash_remaining_seconds"])
        self.assertFalse(frame["2"]["is_alive"])
        self.assertIsNone(frame["2"]["spotted"])
        self.assertIsNone(frame["6"]["has_c4"])
        self.assertIsNone(frame["7"]["utility"])
        self.assertNotIn("inventory",json.dumps(block))
        self.assertNotIn("C4 Explosive",json.dumps(block))
        self.assertEqual(block["samples"]["210"]["1"]["health"],0)

    def test_helpers_keep_missing_distinct_from_false_and_old_packets_unchanged(self):
        for n, cash, expected in [(1,None,"pistol"),(13,38_000,"pistol"),(2,9999,"eco"),
                                  (2,10000,"force"),(2,19999,"force"),(2,20000,"full"),(2,None,None),
                                  (25,20000,None),(2,False,None)]:
            self.assertEqual(classify_team_buy(n,cash),expected)
        for value, expected in [(0,False),(.79,False),(.8,True),(None,None),(True,None)]:
            self.assertEqual(is_effectively_blind(value),expected)
        self.assertIsNone(is_stealth_moving(False,None))
        self.assertTrue(is_stealth_moving(None,True))
        self.assertFalse(is_stealth_moving(False,False))
        self.assertIsNone(was_spotted_at_tick(1))
        self.assertFalse(was_spotted_at_tick(False))
        legacy={"rounds":[{"id":"a","moments":[{"id":"tick-100","tick":100}]}]}
        expanded=deepcopy(legacy)
        expanded["rounds"][0]["player_states"]={"samples":{"100":{"1":{"health":42,"padding":"A"*2000}}}}
        with capture_rules() as capture:
            evidence,findings=split_report(expanded,capture)
        self.assertEqual(evidence["evidenceVersion"],2)
        self.assertEqual(join_report(evidence,findings),expanded)
        with TemporaryDirectory() as tmp, patch("bobby.scout_server.MAX_RESPONSE_BYTES",300):
            out=Path(tmp,"result.json")
            _write_worker_response(out,expanded,"pistols")
            self.assertEqual(json.loads(out.read_text()),legacy)

    def test_existing_positional_read_is_extended_once_and_fallback_retains_baseline(self):
        class Decoder:
            def __init__(self,unsupported):
                self.calls=[]
                self.unsupported=unsupported
            def parse_ticks(self, wanted, *, ticks):
                self.calls.append((wanted,ticks))
                if "inventory" in wanted and self.unsupported:
                    raise ValueError("optional native fields unavailable")
                raw={"steamid":1,"tick":123,"team_num":2,"is_alive":True}
                return type("Frame",(),{"to_dict":lambda _self,form:[raw]})()
        for fail in (False,True):
            parser=Decoder(fail)
            self.assertTrue(_snapshot_rows(parser,{123})[123]["1"]["is_alive"])
            self.assertEqual(len(parser.calls),1+fail)
            self.assertIn("inventory",parser.calls[0][0])
            self.assertIn(NATIVE_DUCKED,parser.calls[0][0])
            self.assertEqual(parser.calls[0][1],[123])
            if fail:
                self.assertNotIn("inventory",parser.calls[1][0])


class PlayerStateRefreshHTTP(unittest.TestCase):
    setUp=fixture.LocalHTTP.setUp
    wait=fixture.LocalHTTP.wait
    post=fixture.LocalHTTP.post

    def test_explicit_refresh_only_and_failed_refresh_keeps_prior_cache(self):
        source=self.demo.read_bytes()
        _,task=self.post("start",self.selector)
        self.assertEqual(self.wait(task["jobId"])["status"],"complete")
        old=self.post("open",self.selector)[1]
        self.assertNotIn("player_states",old["rounds"][0])
        self.assertEqual(self.post("start",dict(self.selector,refreshTelemetry="true"))[0],400)
        _,task=self.post("start",dict(self.selector,refreshTelemetry=False))
        self.assertEqual(self.wait(task["jobId"])["status"],"complete")
        self.assertEqual(self.calls,["pistols"])
        _,task=self.post("start",dict(self.selector,refreshTelemetry=True))
        self.assertEqual(self.wait(task["jobId"])["status"],"failed")
        self.assertEqual(self.post("open",self.selector)[1],old)
        self.assertEqual(self.post("inventory")[1]["entries"][0]["status"],"analyzed")
        self.assertEqual(self.calls,["pistols","pistols"])

        def analyzer(path, team, mode="pistols"):
            self.calls.append(mode)
            row=fixture_round(1)
            tick=row["moments"][0]["tick"]
            row["player_states"]={"samples":{str(tick):{"1":{"health":92}}},"team_economy":{}}
            return [row]
        self.server.analyzer=analyzer
        _,task=self.post("start",dict(self.selector,refreshTelemetry=True))
        self.assertEqual(self.wait(task["jobId"])["status"],"complete")
        current=self.post("open",self.selector)[1]
        self.assertIn("player_states",current["rounds"][0])
        self.assertEqual(current["demoSha256"],old["demoSha256"])
        self.assertEqual((self.post("diagnostics")[1]["parser_calls_this_session"],len(self.calls)),(3,3))
        self.assertEqual(self.demo.read_bytes(),source)
