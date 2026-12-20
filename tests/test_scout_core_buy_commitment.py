"""Milestone 2 deterministic equipment and native site-commitment primitives."""
from copy import deepcopy
from pathlib import Path
import unittest

from bobby.scout_core import classify_buy, find_commitment_tick, get_zone, round_evidence_v2


MAP="de_ancient"
FREEZE,END=100,1000

def kit(value,items,armor=0):
    return {"equipmentValue":value,"inventoryItemIds":items,"armorValue":armor}


def frame(tick,*places):
    return [tick,[[str(i),True,True,2,True,place,0.0,1.0,2.0,None]
                  for i,place in enumerate(places,1)]]


def moment(tick):
    return {"id":f"tick-{tick}","tick":tick}


def fight(tick,site,*,warmup=False):
    return {"tick":tick,"sourceOrdinal":0,"isWarmup":warmup,"damageHealth":18,
            "attacker":{"steamId":"1","side":"T","lastPlaceName":"TopofMid"},
            "victim":{"steamId":"8","side":"CT","lastPlaceName":site}}


def dto(*frames,hits=(),deaths=(),plant=None,plant_observed=True,moments=()):
    return {"map_name":MAP,"frames":frames,"moments":moments,
            "native":{"schemaVersion":2,"tickClock":"demo","window":{"freezeEndTick":FREEZE,"roundEndTick":END},
                      "bomb":{"plant":plant,"plantCoverage":{"status":"observed" if plant_observed else "unknown"}},
                      "combat":{"player_hurt":{"status":"observed","rows":hits},
                                "player_death":{"status":"observed","rows":deaths}}}}


class BuyCore(unittest.TestCase):
    def test_pistol_round_identity_beats_missing_or_extreme_loadouts(self):
        for n in (1,13):
            self.assertEqual(classify_buy([],n,"CT"),
                {"tier":"pistol","team_value":None,"avg_value":None,"coverage":"unknown","rule_version":"buy-v1"})
            self.assertEqual(classify_buy([4000]*5,n,"T")["tier"],"pistol")
        result=classify_buy([850,None,900],13,"T")
        self.assertEqual((result["tier"],result["coverage"],result["team_value"]),("pistol","partial",None))

    def test_high_average_armored_rifles_and_reasonable_unknown_gap(self):
        self.assertEqual(classify_buy([3800]*5,2,"T")["tier"],"full_buy")
        self.assertEqual(classify_buy([4200]*5,2,"CT")["tier"],"full_buy")
        self.assertEqual(classify_buy([4100]*5,2,"CT")["tier"],"unknown")
        self.assertEqual(classify_buy([kit(1,[16,32],100)]*4+[kit(0,[32])],2,"CT")["tier"],"full_buy")
        self.assertEqual(classify_buy([3400]*5,2,"T")["tier"],"unknown")

    def test_half_buy_precedence_and_eco_force_distinctions(self):
        low_mixed=[kit(3200,[7,4],100)]*2+[kit(200,[4])]*3
        self.assertEqual(classify_buy(low_mixed,3,"T")["tier"],"half_buy")
        self.assertEqual(classify_buy([1499]*5,2,"CT")["tier"],"eco")
        self.assertEqual(classify_buy([kit(2000,[17,4],100)]*5,3,"T")["tier"],"force")
        self.assertEqual(classify_buy([2000]*5,3,"T")["tier"],"unknown")
        self.assertEqual(classify_buy([kit(2000,[4])]*5,3,"T")["tier"],"eco")

    def test_missing_or_conflicting_evidence_never_fills_totals(self):
        for invalid in ([True,1000,1000,1000,1000],[1000]*4,[1000]*6,[float("nan")]*5):
            result=classify_buy(invalid,3,"T")
            self.assertEqual((result["tier"],result["team_value"]),("unknown",None))
        self.assertEqual(classify_buy([4000]*5,2,"T",coverage="partial")["coverage"],"partial")
        self.assertIsNone(classify_buy([4000]*5,2,"T",coverage="unknown")["team_value"])

    def test_saved_economy_is_side_scoped_and_exact_freeze(self):
        players=[{**kit(4200,[16,32],100),"steamId":str(n),"side":"CT","tick":100} for n in range(1,6)]
        players.append({**kit(200,[4]),"steamId":"8","side":"T","tick":100})
        budget={"status":"partial","sampleTick":100,"players":players}
        self.assertEqual(classify_buy(budget,2,"CT")["tier"],"full_buy")
        self.assertEqual(classify_buy(budget,2,"T")["coverage"],"partial")
        budget["players"][0]["tick"]=101
        self.assertEqual(classify_buy(budget,2,"CT")["tier"],"unknown")


class CommitmentCore(unittest.TestCase):
    def test_earliest_verified_trigger_pack_wins_same_site_tie(self):
        same=dto(frame(200,"SideHall","BombsiteA","BombsiteA"),frame(350,"BombsiteB","BombsiteB","BombsiteB"),
                 hits=[fight(200,"BombsiteA")],moments=[moment(200)])
        self.assertEqual(find_commitment_tick(same,MAP),
                         {"tick":200,"moment_id":"tick-200","site":"A","basis":"pack_entry","confidence":"observed"})
        contact=dto(frame(150,"SideHall","BombsiteA"),frame(300,"BombsiteB","BombsiteB","BombsiteB"),
                    hits=[fight(150,"BombsiteA")])
        self.assertEqual(find_commitment_tick(contact,MAP)["basis"],"site_contact")
        self.assertEqual(find_commitment_tick(contact,MAP)["moment_id"],None)

    def test_exact_site_and_same_frame_without_time_extrapolation(self):
        for hit in (fight(201,"BombsiteA"),fight(200,"SideHall"),fight(200,"BombsiteA",warmup=True)):
            mixed=dto(frame(200,"SideHall","BombsiteA"),hits=[hit])
            self.assertIsNone(find_commitment_tick(mixed,MAP)["tick"])
        partial=dto(frame(200,"SideHall","BombsiteA"),hits=[fight(200,"BombsiteA")])
        partial["native"]["combat"]["player_hurt"]["status"]="partial"
        self.assertEqual(find_commitment_tick(partial,MAP)["basis"],"site_contact")
        missing=deepcopy(partial)
        missing["native"]["combat"]["player_hurt"]["status"]="unavailable"
        self.assertIsNone(find_commitment_tick(missing,MAP)["tick"])

    def test_conflicting_same_tick_sites_abstain_then_use_next_verified(self):
        conflicting=frame(200,"BombsiteA","SideHall","BombsiteA","BombsiteB","BombsiteB")
        hit=fight(200,"BombsiteB")
        out=find_commitment_tick(dto(conflicting,hits=[hit]),MAP)
        self.assertEqual((out["basis"],out["tick"]),("none",None))
        res=find_commitment_tick(dto(conflicting,frame(320,"BombsiteA","BombsiteA","SideHall"),hits=[hit]),MAP)
        self.assertEqual((res["site"],res["tick"]),("A",320))

    def test_verified_plant_fallback_and_strict_freeze_round_end(self):
        src=dto(frame(FREEZE,"BombsiteA","SideHall","BombsiteA"),
                frame(END,"BombsiteB","BombsiteB","BombsiteB"),
                frame(850,"BombsiteA","SideHall","BombsiteA"),
                plant={"tick":300,"site":"B"},moments=[moment(300)])
        result=find_commitment_tick(src,MAP)
        self.assertEqual((result["basis"],result["tick"],result["moment_id"]),("plant",300,"tick-300"))
        src["native"]["bomb"]["plantCoverage"]={"status":"unknown"}
        self.assertEqual(find_commitment_tick(src,MAP)["tick"],850)
        for endpoint in (FREEZE,END):
            r=dto(plant={"tick":endpoint,"site":"A"})
            self.assertIsNone(find_commitment_tick(r,MAP)["tick"])

    def test_no_fake_marker_no_unaudited_coverage_and_no_mutation(self):
        r=dto(frame(300,"BombsiteA","SideHall","BombsiteA"),moments=[moment(300),moment(300)])
        before=deepcopy(r)
        self.assertIsNone(find_commitment_tick(r,MAP)["moment_id"])
        self.assertEqual(r,before)
        self.assertIsNone(find_commitment_tick(r,"de_cache")["tick"])
        self.assertIsNone(find_commitment_tick(dto(frame(300,"Unofficial","Unofficial","Unofficial")),MAP)["tick"])
        self.assertEqual(get_zone(MAP,"SideHall")["macro_lane"],"A")

    def test_v2_adapter_exposes_only_supplied_recorded_timeline(self):
        sha="d"*64
        native={"schemaVersion":2,"tickClock":"demo",
                "window":{"roundStartTick":70,"freezeEndTick":100,"roundEndTick":1000,"tickRate":64}}
        row={"id":f"{sha}:r13","round":13,"moments":[moment(200)],"roster":[],
             "source":{**native["window"],"mapName":MAP,"tickClock":"demo","demoSha256":sha}}
        bundle={"evidenceVersion":2,"report":{"demoSha256":sha,"recording":{"sha256":sha},"mapKey":MAP,"rounds":[row]},
                "inputs":{"rounds":{row["id"]:{"native":native,"frames":[frame(200,"BombsiteA")]}}}}
        native_round=round_evidence_v2(bundle,13)
        self.assertEqual(native_round["frames"],[frame(200,"BombsiteA")])
        self.assertEqual(native_round["moments"],[moment(200)])
        self.assertIsNone(round_evidence_v2(bundle,1))
        bundle["evidenceVersion"]=1
        self.assertIsNone(round_evidence_v2(bundle,13))
