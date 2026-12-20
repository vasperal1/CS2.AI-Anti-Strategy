"""Shared trades use only actual saved v2 row identities and exact actor evidence."""
from copy import deepcopy
from itertools import permutations
import unittest

from bobby.scout_core_trades import link_trades


SIDE = {"11": "CT", "12": "CT", "13": "CT", "21": "T", "22": "T"}
ROSTER = [{"id": ident, "side": side} for ident, side in SIDE.items()]


def _person(actor, xyz=None, alive=None):
    return {"steamId": actor, "side": SIDE.get(actor), "isAlive": alive,
            "world": dict(zip(("x","y","z"), xyz)) if xyz is not None else None,
            "positionSource": "native_event_actor" if xyz is not None else None}


def death(tick, ordinal, attacker, victim, *, event_id=None, xyz=None, counter=5, alive=True):
    return {"tick": tick, "sourceOrdinal": ordinal, "nativeEventId": event_id,
            "completedRounds": counter, "isWarmup": False,
            "attacker": _person(attacker, alive=alive), "victim": _person(victim, xyz=xyz, alive=False),
            "weapon": "world" if attacker is None else "ak47"}


def packet(*deaths):
    return {"status": "observed" if deaths else "none_observed", "rows": list(deaths), "reason": None}


def packed(actor, xyz=(0,0,0), *, alive=True, exact=True, same=True, side=None):
    return [actor, exact, same, side if side is not None else (2 if SIDE[actor] == "T" else 3),
            alive, "BombsiteA", *xyz, None]


def pin(tick, actor):
    return {"tick": tick, "id": f"tick-{tick}", "players": [{"id": actor, "side": SIDE[actor], "isAlive": True}]}


class CoreTradesTests(unittest.TestCase):
    def test_native_event_id_and_original_table_ordinal_and_precise_3d(self):
        a = death(1200, 91, "21", "11", event_id="engine:a", xyz=(0, 0, 0))
        b = death(1520, 97, "12", "21")
        frames = {"frames": [[1200, [packed("11", (999,999,999), alive=False),
                                    packed("12", (0,0,600))]],
                             [1520, [packed("12")]]],
                  "moments": [pin(1200,"12"), pin(1520,"12")], "round_number": 6}
        self.assertEqual(link_trades(packet(b, a), frames, ROSTER, 64), {
            "coverage": "complete", "pairs": [
                {"initial_death_id": "engine:a", "response_death_id": 97,
                 "initial_source_ordinal": 91, "response_source_ordinal": 97,
                 "initial_tick": 1200, "response_tick": 1520, "elapsed_seconds": 5,
                 "distance_units": 600, "within_trade_distance": True,
                 "moment_ids": ["tick-1200", "tick-1520"]}]})

    def test_strict_time_at_both_supported_rates(self):
        for rate in (64, 128):
            for ticks, expected in ((0,0), (1,1), (5*rate,1), (5*rate+1,0)):
                with self.subTest(rate=rate,ticks=ticks):
                    x = packet(death(1200,0,"21","11"), death(1200+ticks,1,"12","21"))
                    out = link_trades(x, [[1200,[packed("12")]]], ROSTER, rate)
                    self.assertEqual(len(out["pairs"]), expected)
                    if expected:
                        self.assertEqual(out["pairs"][0]["elapsed_seconds"], ticks / rate)

    def test_same_tick_responder_liveness_cannot_use_nearest_or_stale_rows(self):
        x = packet(death(1200,0,"21","11"), death(1201,1,"12","21"))
        for t, p in ((1199,packed("12")), (1201,packed("12")), (1200,packed("12",alive=False)),
                     (1200,packed("12",alive=None)), (1200,packed("12",exact=False)),
                     (1200,packed("12",same=False)), (1200,packed("12",side=2))):
            with self.subTest(t=t,p=p):
                self.assertEqual(link_trades(x, [[t,[p]]], ROSTER, 64), {"coverage":"complete","pairs":[]})
        duplicate_frame = [[1200,[packed("12")]], [1200,[packed("12",alive=False)]]]
        duplicate_actor = [[1200,[packed("12"), ["12"]]]]
        prior_world = packet(*x["rows"], death(1199,2,None,"12"))
        same_tick_world = packet(*x["rows"], death(1200,2,None,"12"))
        same_response_tick = packet(*x["rows"], death(1201,2,None,"12"))
        for bad in (duplicate_frame,duplicate_actor):
            self.assertFalse(link_trades(x,bad,ROSTER,64)["pairs"])
        for withheld in (prior_world,same_tick_world,same_response_tick):
            self.assertEqual(link_trades(withheld,[[1200,[packed("12")]]],ROSTER,64),
                             {"coverage":"complete","pairs":[]})

    def test_null_missing_position_and_unverified_pin_do_not_fabricate_seek(self):
        x = packet(death(1200,5,"21","11"), death(1208,7,"12","21"))
        for missing in ((10,0,None),(10,0,float("inf"))):
            out = link_trades(x, {"frames":[[1200,[packed("12",missing)]]],
                                  "moments":[pin(1200,"12"),pin(1200,"12"),pin(1208,"12")]}, ROSTER,64)
            p, = out["pairs"]
            self.assertIsNone(p["distance_units"])
            self.assertIsNone(p["within_trade_distance"])
            self.assertEqual(p["moment_ids"], [None,None])
        for xyz, expected in (((0,0,600),True), ((0,0,601),False)):
            frame = {"frames":[[1200,[packed("11",alive=False),packed("12",xyz)]]],
                     "moments":[pin(1200,"12"), {**pin(1208,"12"),"id":"tick-1209"}]}
            p, = link_trades(x,frame,ROSTER,64)["pairs"]
            self.assertIs(p["within_trade_distance"],expected)
            self.assertEqual(p["moment_ids"],["tick-1200",None])

    def test_no_friendly_fire_or_world_events_are_credited_as_responses(self):
        for a,b in ((death(1200,0,"11","12"), death(1205,1,"21","11")),
                    (death(1200,0,"21","11"), death(1205,1,"22","21")),
                    (death(1200,0,"21","11"), death(1205,1,None,"21"))):
            with self.subTest(a=a,b=b):
                self.assertEqual(link_trades(packet(a,b), [[1200,[packed("12")]]], ROSTER, 64),
                                 {"coverage":"complete","pairs":[]})

    def test_one_response_per_chain_role_sort_is_stable_by_tick_then_ordinal(self):
        # One T kills two CTs at the same clock tick. A CT trades the T and
        # then dies to the other T. The middle event can occupy both roles.
        events = (death(1200,4,"21","11"), death(1200,3,"21","13"),
                  death(1202,20,"12","21"), death(1204,21,"22","12"))
        frames = [[1200,[packed("12")]], [1202,[packed("22")]]]
        for ordering in permutations(events):
            x = packet(*ordering)
            copy = deepcopy(x)
            out = link_trades(x, frames, ROSTER,64)
            self.assertEqual([(p["initial_death_id"],p["response_death_id"]) for p in out["pairs"]],
                             [(3,20),(20,21)])
            self.assertEqual(x,copy)

    def test_incomplete_unavailable_and_contradictory_streams(self):
        A, B = death(1200,4,"21","11"), death(1202,20,"12","21")
        duplicate_identity = {**B,"nativeEventId":4}  # explicit vs ordinal fallback collision
        for stream in (None, {}, {"status": "limit_exceeded", "rows": []}):
            self.assertEqual(link_trades(stream,[],ROSTER,64),{"coverage":"unknown","pairs":[]})
        self.assertEqual(link_trades(packet(),[],ROSTER,64),{"coverage":"complete","pairs":[]})
        for stream in ({"status":"partial","rows":[A,B]}, packet(A,duplicate_identity),
                       packet(A,{**B,"sourceOrdinal":4}), packet(A,{**B,"sourceOrdinal":None}),
                       packet(A,{**B,"completedRounds":7}), packet(A,A,B), packet(A,{**B,"isWarmup":True}),
                       packet(A,{**B,"attacker": _person("22")|{"side":"CT"}})):
            self.assertEqual(link_trades(stream,[[1200,[packed("12")]]],ROSTER,64),
                             {"coverage":"partial","pairs":[]})
        self.assertEqual(link_trades(packet(A,B),[],ROSTER,64.0),{"coverage":"unknown","pairs":[]})
        self.assertEqual(link_trades(packet(A,B),[],ROSTER+[ROSTER[0]],64),{"coverage":"unknown","pairs":[]})

    def test_full_saved_window_and_counter_is_enforced_without_using_neighboring_round(self):
        a, b = death(1200,4,"21","11"), death(1202,20,"12","21")
        native = {"schemaVersion":2, "tickClock":"demo",
                  "window":{"tickRate":64,"roundStartTick":1100,"freezeEndTick":1200,"roundEndTick":1300},
                  "combat":{"player_death":packet(a,b)}}
        frame = {"frames":[[1200,[packed("12")]]],"round_number":6}
        self.assertEqual(len(link_trades(native,frame,ROSTER,64)["pairs"]),1)
        self.assertEqual(link_trades(native,frame,ROSTER,128),{"coverage":"unknown","pairs":[]})
        self.assertEqual(link_trades(native,{**frame,"round_number":13},ROSTER,64),
                         {"coverage":"partial","pairs":[]})
        native["window"]["roundEndTick"]=1201
        self.assertEqual(link_trades(native,frame,ROSTER,64),{"coverage":"partial","pairs":[]})
