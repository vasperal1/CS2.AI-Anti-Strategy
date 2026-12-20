"""Synthetic regulation evidence for a hit on the opening killer; no private replay data."""
from copy import deepcopy
import json
import unittest

from bobby.scout_contacts import select_contacts
from bobby.scout_entry import RULE, bind_entry, entry_stream, plan_entry, reserve_entry
from bobby.trade_pins import CapturedDeaths, plan_trade_round, prune_unbound_trade_pins, round_for_trade


SHA = "a" * 64
SIDE = {str(i): 3 if i <= 5 else 2 for i in range(1, 11)}


def combat(attacker, victim, at, weapon, **extra):
    return {"tick": at, "weapon": weapon, "attacker_steamid": attacker, "user_steamid": victim,
            "attacker_team_num": float(SIDE[attacker]), "user_team_num": SIDE[victim],
            "is_warmup_period": False, "total_rounds_played": 7, "is_match_started": True, **extra}


def shot(event):
    return {"tick": event["tick"], "weapon": "weapon_" + event["weapon"],
            "user_steamid": event["attacker_steamid"], "user_team_num": event["attacker_team_num"],
            "is_warmup_period": False, "total_rounds_played": 7, "is_match_started": True}


def fixture(*, at=7279, rate=64, score=9000):
    window = {"roundNumber": 8, "roundPhase": "regulation_buy", "reportMode": "regulation",
              "freezeEndTick": 5000, "scoreEndTick": score, "roundEndTick": score,
              "tickRate": rate, "regulationHalf": 1}
    roster = [{"id": k, "label": "Synthetic", "side": "CT" if v == 3 else "T"} for k, v in SIDE.items()]
    report = round_for_trade(window, roster, SHA, "de_dust2")
    first = combat("2", "7", 7200, "mp9", attacker_is_alive=True)
    reply = combat("8", "2", at, "ak47", dmg_health=27, health=73, dmg_armor=0)
    events = {"player_death": [first], "player_hurt": [reply], "weapon_fire": [shot(first), shot(reply)]}
    indexed = {tick: {k: {"steamid": k, "team_num": v, "tick": tick, "is_alive": k != "7"}
                      for k, v in SIDE.items()} for tick in (7200, at)}
    return report, events, indexed


def plan(report, events, *, stream_sha=SHA, captured_sha=SHA, captured_rows=None):
    source = report["source"]
    contacts = select_contacts(events, report["roster"], freeze_tick=source["freezeEndTick"],
                               end_tick=source["scoreEndTick"])
    report["contacts"] = contacts
    captured = CapturedDeaths(captured_sha, events["player_death"] if captured_rows is None else captured_rows)
    return plan_entry(report, contacts, entry_stream(events, stream_sha), captured,
                      plan_trade_round(report, captured))


def prepare(report, events):
    p = plan(report, events)
    pins = {7200: "First opposing kill"}
    reserve_entry(p, pins, set(pins))
    report["moments"] = [{"id": f"tick-{t}", "tick": t, "label": label} for t, label in pins.items()]
    return p


class EntryTests(unittest.TestCase):
    def test_hit_follows_sole_opening_kill_not_first_damage_and_is_not_a_trade(self):
        report, events, indexed = fixture()
        events["player_hurt"].insert(0, combat("9", "4", 5510, "hegrenade", dmg_health=22, health=78))
        before = deepcopy(events)
        p = prepare(report, events)
        packet = json.loads(json.dumps(bind_entry(report, p, indexed, None)))
        self.assertEqual(events, before)
        self.assertEqual(report["contacts"]["firstDamage"][0]["tick"], 5510)
        self.assertEqual(packet["rule"], RULE)
        self.assertEqual(packet["nativeRoundId"], report["id"])
        self.assertEqual(packet["demoSha256"], SHA)
        self.assertEqual(packet["mapKey"], "de_dust2")
        self.assertEqual(packet["elapsedTicks"], 79)
        self.assertEqual(packet["initial"]["momentId"], "tick-7200")
        self.assertEqual(packet["response"]["momentId"], "tick-7279")
        initial, response = packet["initial"]["receipt"], packet["response"]["receipt"]
        self.assertEqual(initial["id"], report["contacts"]["firstKill"][0]["id"])
        self.assertEqual(response["id"], "player_hurt:1")
        self.assertEqual((response["damageHealth"], response["healthRemaining"]), (27, 73))
        self.assertEqual((response["attackerId"], response["victimId"]), ("8", "2"))
        self.assertEqual((response["weapon"], response["weaponClass"]), ("ak47", "firearm"))
        self.assertTrue(response["attackerAliveAtSample"])
        self.assertNotIn("attackerAliveAtEvent", response)
        self.assertNotIn("tradeEvidence", report)

    def test_window_includes_five_seconds_never_same_tick_or_score_tick(self):
        for rate in (64, 128):
            for elapsed in (0, 1, 5 * rate, 5 * rate + 1):
                with self.subTest(rate=rate, elapsed=elapsed):
                    r, e, _ = fixture(at=7200 + elapsed, rate=rate)
                    self.assertEqual(plan(r, e) is not None, 0 < elapsed <= 5 * rate)
        r, e, _ = fixture(score=7279)
        self.assertIsNone(plan(r, e))

    def test_no_opener_substitution_after_utility_earlier_kill_tie_or_ambiguous_row(self):
        for at, weapon in ((6700, "hegrenade"), (7200, "famas"), (6100, "unknown_weapon")):
            r, e, _ = fixture()
            e["player_death"].append(combat("1", "6", at, weapon, attacker_is_alive=True))
            self.assertIsNone(plan(r, e))
        r, e, _ = fixture()
        e["player_death"].insert(0, {"tick": 6000, "is_warmup_period": False})
        self.assertIsNone(plan(r, e))

    def test_no_credit_for_other_opponent_friendly_fire_or_original_victim(self):
        for attacker, victim in (("8", "4"), ("3", "2"), ("7", "2"), ("2", "2")):
            r, e, _ = fixture()
            hit = combat(attacker, victim, 7279, "ak47", dmg_health=27, health=73)
            e["player_hurt"] = [hit]
            e["weapon_fire"][1] = shot(hit)
            self.assertIsNone(plan(r, e))

    def test_both_endpoints_require_exact_unambiguous_same_weapon_fire(self):
        for pos in (0, 1):
            for key, bad in (("tick", 7269), ("user_steamid", "9"), ("is_match_started", False),
                             ("weapon", "weapon_deagle"), ("total_rounds_played", 8), ("user_team_num", 9)):
                with self.subTest(pos=pos, key=key):
                    r, e, _ = fixture()
                    e["weapon_fire"][pos][key] = bad
                    self.assertIsNone(plan(r, e))
            r, e, _ = fixture()
            e["weapon_fire"].append(e["weapon_fire"][pos].copy())
            self.assertIsNone(plan(r, e))
            r, e, _ = fixture()
            e["weapon_fire"].pop(pos)
            self.assertIsNone(plan(r, e))
        r, e, _ = fixture()
        e["player_hurt"][0]["weapon"] = "m4a1"
        e["weapon_fire"][1]["weapon"] = "weapon_m4a1_silencer"
        self.assertIsNone(plan(r, e))

    def test_non_firearms_unknown_and_utility_are_excluded_at_either_end(self):
        for weapon in ("hegrenade", "inferno", "knife", "taser", "unlisted", "flashbang", "planted_c4"):
            for i, stream in enumerate(("player_death", "player_hurt")):
                with self.subTest(stream=stream, weapon=weapon):
                    r, e, _ = fixture()
                    e[stream][0]["weapon"] = weapon
                    e["weapon_fire"][i] = shot(e[stream][0])
                    self.assertIsNone(plan(r, e))

    def test_wrong_phase_identity_and_missing_health_do_not_turn_into_hits(self):
        for key, val in (("dmg_health", 0), ("dmg_health", -1), ("health", None), ("health", 0),
                         ("health", True), ("health", 99), ("is_match_started", False),
                         ("is_warmup_period", True), ("total_rounds_played", 8),
                         ("attacker_team_num", 3), ("user_team_num", 2)):
            with self.subTest(key=key, value=val):
                r, e, _ = fixture()
                e["player_hurt"][0][key] = val
                self.assertIsNone(plan(r, e))
        for attr in ("stream_sha", "captured_sha"):
            r, e, _ = fixture()
            self.assertIsNone(plan(r, e, **{attr: "e" * 64}))
        r, e, _ = fixture()
        self.assertIsNone(plan(r, e, captured_rows=[{**e["player_death"][0], "tick": 7201}]))

    def test_only_verified_regulation_and_full_historical_roster(self):
        for key, val in (("reportMode", "pistols"), ("roundPhase", "overtime"), ("tickRate", 60),
                         ("scoreEndTick", 9001), ("roundNumber", 7), ("tickClock", "server")):
            r, e, _ = fixture()
            r["source"][key] = val
            self.assertIsNone(plan(r, e))
        for bad in ({"id": "4", "side": "CT"}, {"id": "10", "side": "CT"}, {}):
            r, e, _ = fixture()
            r["roster"][-1] = bad
            self.assertIsNone(plan(r, e))

    def test_dont_duplicate_trade_when_a_hit_precedes_a_trade_or_kill(self):
        r, e, _ = fixture()
        e["player_death"].append(combat("9", "2", 7320, "glock", attacker_is_alive=True))
        self.assertTrue(plan_trade_round(r, CapturedDeaths(SHA, e["player_death"])))
        self.assertIsNone(plan(r, e))
        r, e, idx = fixture()
        p = prepare(r, e)
        self.assertIsNone(bind_entry(r, p, idx, {"evidence": [{"initial": {"tick": 7200}}]}))

    def test_response_on_a_dead_actor_before_or_tied_at_hit_is_ambiguous(self):
        for at in (7100, 7279):
            r, e, _ = fixture()
            e["player_death"].append(combat("8", "8", at, "world", attacker_is_alive=False))
            self.assertIsNone(plan(r, e))

    def test_tied_responses_abstain_and_multiple_ticks_choose_one_earliest_hit(self):
        for at in (7279, 7280):
            r, e, _ = fixture()
            more = combat("9", "2", at, "deagle", dmg_health=21, health=52)
            e["player_hurt"].insert(0, more)
            e["weapon_fire"].append(shot(more))
            p = plan(r, e)
            if at == 7279:
                self.assertIsNone(p)
            else:
                self.assertEqual(p["response"]["tick"], 7279)
                self.assertEqual(p["response"]["sourceOrdinal"], 1)

    def test_unavailable_streams_and_optional_position_budget_preserve_base_pins(self):
        for key in ("player_hurt", "player_death", "weapon_fire"):
            r, e, _ = fixture()
            e[key] = []
            self.assertIsNone(plan(r, e))
        r, e, _ = fixture()
        p = plan(r, e)
        pins, ticks = {7200: "First opposing kill"}, {7200}
        self.assertIsNone(reserve_entry(p, pins, ticks, limit=1))
        self.assertEqual(pins, {7200: "First opposing kill"})
        self.assertEqual(ticks, {7200})
        pins[7279] = "Existing marker"
        ticks.add(7279)
        self.assertEqual(reserve_entry(p, pins, ticks, limit=2), p)
        self.assertEqual(pins[7279], "Existing marker")

    def test_each_exact_sample_and_both_unique_moment_links_are_required(self):
        for at, actor in ((7200, "2"), (7200, "7"), (7279, "8"), (7279, "2")):
            for key, value in (("tick", at - 1), ("steamid", "9"), ("team_num", 42), ("is_alive", None)):
                r, e, indexed = fixture()
                p = prepare(r, e)
                indexed[at][actor][key] = value
                self.assertIsNone(bind_entry(r, p, indexed, None))
            r, e, indexed = fixture()
            p = prepare(r, e)
            indexed[at][actor] = None
            self.assertIsNone(bind_entry(r, p, indexed, None))
        for index in (0, 1):
            for duplicate in (False, True):
                r, e, indexed = fixture()
                p = prepare(r, e)
                if duplicate:
                    r["moments"].append(r["moments"][index].copy())
                else:
                    r["moments"].pop(index)
                self.assertIsNone(bind_entry(r, p, indexed, None))

    def test_unbound_labels_are_pruned_and_scope_changes_hide_detail(self):
        r, e, indexed = fixture()
        p = prepare(r, e)
        changed = deepcopy(r)
        changed["source"]["tickRate"] = 128
        self.assertIsNone(bind_entry(changed, p, indexed, None))
        changed = deepcopy(r)
        changed["contacts"]["coverage"]["kill"] = "unknown"
        self.assertIsNone(bind_entry(changed, p, indexed, None))
        indexed.pop(7279)
        self.assertIsNone(bind_entry(r, p, indexed, None))
        prune_unbound_trade_pins(r, {7200}, None)
        self.assertEqual([m["tick"] for m in r["moments"]], [7200])
