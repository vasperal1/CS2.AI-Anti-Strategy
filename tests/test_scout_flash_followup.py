"""Synthetic guard tests for exact timing evidence, never replay bytes."""
from copy import deepcopy
import json
import unittest

from bobby.scout_flash_followup import (
    RULE, bind_flash_followup, build_flash_streams, plan_flash_followup, reserve_flash_followup,
)
from bobby.trade_pins import CapturedDeaths, prune_unbound_trade_pins, round_for_trade


SHA = "2" * 64
SIDE = {str(i): 3 if i <= 5 else 2 for i in range(1, 11)}
PHASE = {"is_match_started": True, "is_warmup_period": False, "total_rounds_played": 7}


def flash(tick=550, thrower="2", entity=15):
    return {"tick": tick, "entityid": entity, "user_steamid": thrower, "user_team_num": SIDE[thrower], **PHASE}


def combat(tick, attacker, target, **extras):
    return {"tick": tick, "attacker_steamid": attacker, "user_steamid": target,
            "attacker_team_num": SIDE[attacker], "user_team_num": SIDE[target], **PHASE, **extras}


def blind(tick=550, thrower="2", target="7", entity=15, duration=2.0):
    return combat(tick, thrower, target, entityid=entity, blind_duration=duration)


def hit(tick=560, actor="3", target="7", weapon="mp9", damage=22, remaining=78):
    return combat(tick, actor, target, weapon=weapon, dmg_health=damage, health=remaining)


def shot(hurt):
    actor = hurt["attacker_steamid"]
    return {"tick": hurt["tick"], "user_steamid": actor, "user_team_num": SIDE[actor],
            "weapon": "weapon_" + hurt["weapon"], **PHASE}


def fixture(*, at=560, gunner="3", score=900, rate=64, duration=2.0):
    window = {"roundNumber": 8, "roundPhase": "regulation_buy", "reportMode": "regulation",
              "freezeEndTick": 500, "scoreEndTick": score, "roundEndTick": score,
              "tickRate": rate, "regulationHalf": 1, "liveMatchStartTick": 10}
    roster = [{"id": k, "label": "Synthetic", "side": "CT" if v == 3 else "T"} for k, v in SIDE.items()]
    report = round_for_trade(window, roster, SHA, "de_dust2")
    hurt = hit(at, gunner)
    events = {"flashbang_detonate": [flash()], "player_blind": [blind(duration=duration)],
              "player_hurt": [hurt], "weapon_fire": [shot(hurt)]}
    indexed = {tick: {k: {"steamid": k, "team_num": v, "tick": tick, "is_alive": True}
                      for k, v in SIDE.items()} for tick in (550, at)}
    return report, events, indexed


def plan(report, events, *, deaths=(), event_sha=SHA, death_sha=SHA):
    return plan_flash_followup(report, build_flash_streams(events, event_sha),
                               CapturedDeaths(death_sha, list(deaths)))


def prepare(report, events, **opts):
    p = plan(report, events, **opts)
    if not p:
        return None
    pins = {500: "Freeze"}
    reserve_flash_followup(p, pins, set(pins))
    report["moments"] = [{"id": f"tick-{t}", "tick": t, "label": label} for t, label in pins.items()]
    return p


class FlashFollowupTests(unittest.TestCase):
    def test_exact_receipts_positive_teammate_and_thrower_are_distinct(self):
        for gunner, relationship in (("2", "thrower"), ("3", "teammate")):
            r, e, i = fixture(gunner=gunner)
            before = deepcopy(e)
            p = prepare(r, e)
            emitted = json.loads(json.dumps(bind_flash_followup(r, p, i)))
            self.assertEqual(e, before)
            self.assertEqual(emitted["rule"], RULE)
            self.assertEqual(emitted["nativeRoundId"], r["id"])
            row, = emitted["evidence"]
            self.assertEqual(row["relationship"], relationship)
            self.assertEqual(row["elapsedTicks"], 10)
            self.assertEqual(row["flashMomentId"], "tick-550")
            self.assertEqual(row["hitMomentId"], "tick-560")
            self.assertEqual(row["flash"]["entityId"], row["blind"]["entityId"])
            self.assertEqual(row["blind"]["victimId"], row["hit"]["victimId"])
            self.assertEqual(row["hit"]["damageHealth"], 22)
            self.assertEqual(row["blind"]["reportedSeconds"], 2.0)
            self.assertNotIn("caused", row)
            self.assertNotIn("assist", row)

    def test_exclusive_tick_boundary_at_64_and_128_and_fractional_duration(self):
        for rate in (64, 128):
            for dt in (0, 1, rate - 1, rate, rate + 1):
                with self.subTest(rate=rate, elapsed=dt):
                    r, e, _ = fixture(at=550+dt, rate=rate, duration=1)
                    self.assertEqual(plan(r,e) is not None, 0 < dt < rate)
        r, e, _ = fixture(at=551, duration=0.02)
        self.assertIsNotNone(plan(r,e))
        r, e, _ = fixture(at=552, duration=0.02)
        self.assertIsNone(plan(r,e))

    def test_tied_score_is_excluded_at_either_end(self):
        for at, score in ((560,550), (560,560)):
            r, e, _ = fixture(at=at, score=score)
            self.assertIsNone(plan(r,e))

    def test_single_detonation_key_disallows_duplicate_and_wrong_thrower_or_entity(self):
        edits = (("entityid", 16), ("user_steamid", "4"), ("user_team_num", 2),
                 ("tick", 549), ("total_rounds_played", 8), ("match_epoch_tick", 11))
        for field, val in edits:
            r, e, _ = fixture()
            e["flashbang_detonate"][0][field] = val
            self.assertIsNone(plan(r,e))
        for duplicate in (flash(), flash(thrower="4",entity=15)):
            r, e, _ = fixture()
            e["flashbang_detonate"].append(duplicate)
            self.assertIsNone(plan(r,e))

    def test_entity_reuse_at_distinct_tick_and_other_same_tick_effect_separate(self):
        r, e, _ = fixture()
        e["flashbang_detonate"].extend((flash(551, "4", 15), flash(550,"4",16)))
        e["player_blind"].extend((blind(551, "4", "8", 15), blind(550,"4","9",16)))
        p = plan(r,e)
        self.assertEqual(len(p["evidence"]),1)
        self.assertEqual(p["evidence"][0]["blind"]["victimId"], "7")

    def test_reflash_prior_overlap_and_duplicate_recipient_abstain(self):
        for tick, deadline in ((546,False),(550,False),(551,False),(560,False),(561,True)):
            for by in ("2","7","8"):
                with self.subTest(tick=tick,by=by):
                    r, e, _ = fixture()
                    e["flashbang_detonate"].append(flash(tick,by,16))
                    e["player_blind"].append(blind(tick,by,"7",16))
                    self.assertEqual(plan(r,e) is not None, deadline)
        r,e,_ = fixture()
        e["player_blind"].append(e["player_blind"][0].copy())
        self.assertIsNone(plan(r,e))
        r,e,_ = fixture()
        e["flashbang_detonate"].append(flash(510,"8",16))
        e["player_blind"].append(blind(510,"8","7",16,0.25))
        self.assertIsNotNone(plan(r,e))

    def test_unjoined_or_unidentified_reflash_blocks_candidate(self):
        r,e,_ = fixture()
        e["player_blind"].append(blind(551,entity=0))  # Entity not linked to a detonation.
        self.assertIsNone(plan(r,e))
        r,e,_ = fixture()
        e["player_blind"].append({**blind(551,entity=16),"user_steamid":None})
        self.assertIsNone(plan(r,e))

    def test_no_utility_friendly_wrong_target_and_other_side_gunner(self):
        for a,v,w in (("3","7","hegrenade"),("3","7","inferno"),("3","7","taser"),("3","7","knife"),
                      ("3","8","mp9"),("8","7","mp9"),("7","7","mp9")):
            r,e,_ = fixture()
            e["player_hurt"] = [hit(actor=a,target=v,weapon=w)]
            e["weapon_fire"] = [shot(e["player_hurt"][0])]
            self.assertIsNone(plan(r,e))
        r,e,_ = fixture()
        e["player_blind"] = [blind(thrower="8")]
        e["flashbang_detonate"] = [flash(thrower="8")]
        self.assertIsNone(plan(r,e))

    def test_damage_requires_nonzero_hp_remaining_unambiguous_same_tick_shot_and_side(self):
        for key,val in (("health",0),("health",99),("health",None),("health",True),
                        ("dmg_health",0),("dmg_health",None),("dmg_health",True),
                        ("attacker_team_num",2),("is_match_started",False)):
            r,e,_ = fixture()
            e["player_hurt"][0][key] = val
            self.assertIsNone(plan(r,e))
        for key,val in (("tick",559),("user_steamid","4"),("weapon","weapon_ak47"),("total_rounds_played",8)):
            r,e,_ = fixture()
            e["weapon_fire"][0][key] = val
            self.assertIsNone(plan(r,e))
        r,e,_ = fixture()
        e["weapon_fire"].append(e["weapon_fire"][0].copy())
        self.assertIsNone(plan(r,e))
        r,e,_ = fixture()
        e["player_hurt"].append(hit(actor="4",weapon="deagle",remaining=56))
        e["weapon_fire"].append(shot(e["player_hurt"][-1]))
        self.assertIsNone(plan(r,e))

    def test_death_before_or_tied_at_damage_abstains_not_earlier_thrower_death(self):
        for person in ("3","7"):
            for at in (520,550,559,560):
                r,e,_ = fixture()
                world = combat(at,person,person,weapon="world")
                self.assertIsNone(plan(r,e,deaths=[world]))
        r,e,i = fixture()
        p = prepare(r,e,deaths=[combat(520,"2","2",weapon="world")])
        i[550]["2"]["is_alive"] = False
        self.assertIsNotNone(bind_flash_followup(r,p,i))

    def test_digests_lifecycle_and_durations_do_not_fall_back_to_nearest(self):
        for value in (None,-1,0,True,"2.5",float("nan"),float("inf"),6.01):
            r,e,_ = fixture(duration=value)
            self.assertIsNone(plan(r,e))
        for field,val in (("nativeRoundId","different"),("mapName","de_anubis"),("tickClock","server"),
                          ("roundPhase","overtime"),("reportMode","pistols"),("liveMatchStartTick",501)):
            r,e,_ = fixture()
            if field == "nativeRoundId":r["id"] = val
            else:r["source"][field] = val
            self.assertIsNone(plan(r,e))
        r,e,_ = fixture()
        self.assertIsNone(plan(r,e,event_sha="f"*64))
        self.assertIsNone(plan(r,e,death_sha="f"*64))
        for stream in ("player_hurt","flashbang_detonate","player_blind","weapon_fire"):
            r,e,_ = fixture()
            del e[stream]
            self.assertIsNone(plan(r,e))

    def test_keeps_more_than_one_real_recipient_but_no_duplicate_hurt(self):
        r,e,_ = fixture()
        e["player_blind"].append(blind(target="8"))
        e["player_hurt"].append(hit(actor="4",target="8",weapon="famas"))
        e["weapon_fire"].append(shot(e["player_hurt"][-1]))
        self.assertEqual(len(plan(r,e)["evidence"]),2)

    def test_exact_samples_id_team_liveness_required_independent_of_projection(self):
        for at,actor in ((550,"2"),(550,"7"),(560,"3"),(560,"7")):
            for key,bad in (("tick",at-1),("is_alive",None),("team_num",4),("steamid","10")):
                r,e,i = fixture()
                p = prepare(r,e)
                i[at][actor][key] = bad
                self.assertIsNone(bind_flash_followup(r,p,i))
        r,e,i = fixture()
        p = prepare(r,e)
        r["moments"].append(r["moments"][-1].copy())
        self.assertIsNone(bind_flash_followup(r,p,i))
        r,e,i = fixture()
        p = prepare(r,e)
        r["source"]["liveMatchStartTick"] = 11
        self.assertIsNone(bind_flash_followup(r,p,i))

    def test_preserve_prior_label_and_never_allocate_half_a_pair_when_budget_full(self):
        r,e,_ = fixture()
        p = plan(r,e)
        pins = {500: "Freeze", 550: "Existing flash"}
        available = {500,550}
        self.assertIsNone(reserve_flash_followup(p,pins,available,limit=2))
        self.assertEqual(pins,{500:"Freeze",550:"Existing flash"})
        self.assertEqual(available,{500,550})
        self.assertIsNotNone(reserve_flash_followup(p,pins,available,limit=3))
        self.assertEqual(pins[550],"Existing flash")
        r["moments"] = [{"id":f"tick-{t}","tick":t,"label":label} for t,label in pins.items()]
        self.assertIsNone(bind_flash_followup(r,p,{}))
        prune_unbound_trade_pins(r,{500,550},None)
        self.assertEqual([m["tick"] for m in r["moments"]],[500,550])
