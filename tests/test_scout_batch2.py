"""Batch 2 evidence/negative-coverage regression fixtures (no demos required)."""
import unittest

from bobby.scout_batch2 import RULESET, batch2_anchor_ticks, bind_batch2, derive_batch2

F, RATE = 6400, 64
MAP = "de_dust2"


def tick(sec):
    return F + int(sec*RATE)


CT = ("BombsiteA","ShortStairs","Middle","LongA","BombsiteB")
TT = ("BombsiteA","Catwalk","LongA","TSpawn","TopofMid")


def row(s, ct=CT, t=TT, *, xy=None):
    players=[]
    for side,places in (("CT",ct),("T",t)):
        for i,native in enumerate(places):
            if native is None:
                continue
            pid=side+str(i)
            player={"id":pid,"side":side,"isAlive":native!="dead","nativeCallout":None if native=="dead" else native}
            if xy and pid in xy:
                player["world"]={"x":xy[pid][0],"y":xy[pid][1]}
            players.append(player)
    return {"tick":tick(s),"players":players}


def grid(end, *, ct=CT,t=TT,change=None,omits=(),xy=None):
    return [row(s,ct=(change(s) if change else ct),t=t,xy=(xy(s) if xy else None))
            for s in range(end+1) if s not in omits]


def site_plant(s=20, site="A"):
    return {"tick":tick(s),"site":site,"nativeCallout":"Bombsite"+site,"planterId":"T0",
            "evidence":{"source":"bomb_planted"}}


def formation(s=8, counts=None):
    return {"side":"CT","confidence":"observed","anchorTick":tick(s),
            "formationSnapshot":{"tick":tick(s),"method":"single-exact-ct-lanes-v2",
                "laneCounts":counts or {"A":3,"MID":1,"B":1}}}


def combat(sec,a="T0",v="CT0",where="BombsiteA", *, victim=None,alive=True):
    return {"tick":tick(sec),"attackerId":a,"attackerSide":a.rstrip("01234"),
            "victimId":v,"victimSide":v.rstrip("01234"),"attackerNativeCallout":where,
            "victimNativeCallout":victim or where,"attackerAliveAtEvent":alive}


def run(*,side="CT",end=50,frames=None,planted=None,tactics=None,damage=(),kills=(),utility=(),
        coverage=None,uncertain=None,plant_coverage=None,retained=None,trade=None,bomb_terminal=None):
    # IDs and actors are synthetic. Full native coverage is explicit in tests.
    roster=[{"id":side+str(i),"side":side,"label":side+" player "+str(i)} for side in ("CT","T") for i in range(5)]
    return derive_batch2(side=side,roster=roster,frames=frames if frames is not None else grid(end),routes=[],
        contacts={},plant=planted,utility=utility,trade_evidence=trade,tactics=tactics,
        window={"mapName":MAP,"freezeEndTick":F,"roundEndTick":tick(end),"scoreEndTick":tick(end),"tickRate":RATE,
                "positionSampleStepTicks":RATE,"plantEvidenceCoverage":{"status":plant_coverage or ("observed" if planted else "none_observed")}},
        combat={"damage":damage,"kill":kills,"coverage":coverage or {"damage":"complete","kill":"complete"},
                "uncertainTicks":uncertain or {}},bomb_terminal=bomb_terminal,retained_moments=retained)


def detonate(s,site,id):
    return {"id":id,"tick":tick(s),"side":"T","nativeCallout":"Bombsite"+site,"locationSource":"native_effect_callout"}


class Batch2Tests(unittest.TestCase):
    def test_solo_anchor_both_sites_and_checked_empty(self):
        r=run(tactics=formation())
        self.assertEqual((r["ruleset"],r["soloCoverage"],r["soloAnchors"][0]["playerId"]),(RULESET,"observed","CT4"))
        c=("BombsiteA","Middle","BDoors","UpperTunnel","BombsiteB")
        r=run(frames=grid(50,ct=c),tactics=formation(counts={"A":1,"MID":1,"B":3}))
        self.assertEqual((r["soloAnchors"][0]["site"],r["soloAnchors"][0]["playerId"]),("A","CT0"))
        c=("BombsiteA","LongA","Middle","UpperTunnel","BombsiteB")
        r=run(frames=grid(50,ct=c),tactics=formation(counts={"A":2,"MID":1,"B":2}))
        self.assertEqual((r["soloCoverage"],r["soloAnchors"]),("observed",[]))
        self.assertEqual(run(tactics=formation(),frames=grid(50,omits=[8]))["soloCoverage"],"unknown")

    def test_solo_death_before_support_and_distinct_trade_denominator(self):
        def dead(s): return CT if s<14 else (*CT[:4],"dead")
        death=combat(14,"T4","CT4","TopofMid",victim="BombsiteB")
        a=run(tactics=formation(),frames=grid(50,change=dead),kills=[death])["soloAnchors"][0]
        self.assertTrue(a["diedBeforeSupport"])
        self.assertTrue(a["untraded"])
        def supported(s):
            return CT if s<12 else (CT[0],"BDoors",*CT[2:4],CT[4] if s<14 else "dead")
        a=run(tactics=formation(),frames=grid(50,change=supported),kills=[death])["soloAnchors"][0]
        self.assertFalse(a["diedBeforeSupport"])
        self.assertTrue(a["untraded"])
        self.assertEqual(a["supportTick"],tick(12))

    def test_solo_same_tick_support_missing_route_are_not_negative_proof(self):
        death=combat(14,"T4","CT4","TopofMid",victim="BombsiteB")
        def change(s): return CT if s<14 else ("BDoors",*CT[1:4],"dead")
        a=run(tactics=formation(),frames=grid(50,change=change),kills=[death])["soloAnchors"][0]
        self.assertIsNone(a["diedBeforeSupport"])
        b=run(tactics=formation(),frames=grid(50,change=lambda s:CT if s<14 else (*CT[:4],"dead"),omits=[9]),
              kills=[death])["soloAnchors"][0]
        self.assertIsNone(b["diedBeforeSupport"])

    def test_trade_strict_later_same_killer_and_inclusive_score(self):
        death=combat(14,"T4","CT4","TopofMid",victim="BombsiteB")
        for reply,expected in [(combat(19,"CT2","T4","BombsiteB"),False),
            (combat(19+1/RATE,"CT2","T4","BombsiteB"),True),
            (combat(14,"CT2","T4","BombsiteB"),None),
            (combat(17,"CT2","T3","BombsiteB"),True)]:
            a=run(tactics=formation(),kills=[death,reply])["soloAnchors"][0]
            self.assertIs(a["untraded"],expected)
        a=run(end=19,tactics=formation(),kills=[death,combat(19,"CT2","T4","BombsiteB")])["soloAnchors"][0]
        self.assertFalse(a["untraded"])
        self.assertIsNone(run(end=18,tactics=formation(),kills=[death])["soloAnchors"][0]["untraded"])
        a=run(tactics=formation(),kills=[death],coverage={"kill":"partial","damage":"complete"})["soloAnchors"][0]
        self.assertIsNone(a["untraded"])

    def test_rotation_fast_standard_and_held_without_fault(self):
        for delay,classification in [(3,"fast"),(8,"standard"),(12,"standard"),(13,"held")]:
            def change(s): return CT if s<10+delay else (*CT[:4],"MidDoors")
            r=run(frames=grid(50,change=change),damage=[combat(10)])["rotationResponse"]
            self.assertEqual((r["classification"],r["fastestLeaveSeconds"]),(classification,float(delay)))
            self.assertEqual((r["rotators"][0]["playerId"],r["rotators"][0]["leaveTick"]),("CT4",tick(10+delay)))
        r=run(damage=[combat(10)])["rotationResponse"]
        self.assertEqual((r["classification"],r["rotators"][0]["leftSite"]),("held",False))

    def test_held_and_fastest_require_coverage(self):
        r=run(frames=grid(50,omits=[17]),damage=[combat(10)])["rotationResponse"]
        self.assertEqual(r["classification"],"unknown")
        self.assertIsNone(r["rotators"][0]["leftSite"])
        b=("LongA","Catwalk","Middle","BDoors","BombsiteB")
        def missing(s): return b if s<11 else (*b[:3],None,"MidDoors" if s>=13 else "BombsiteB")
        r=run(frames=grid(50,change=missing),damage=[combat(10)])["rotationResponse"]
        self.assertEqual((r["classification"],r["fastestLeaveSeconds"],r["fastestObservedLeaveSeconds"]),("unknown",None,3.0))
        r=run(damage=[combat(10)],planted=site_plant(21))["rotationResponse"]
        self.assertEqual(r["classification"],"unknown")

    def test_preplant_pressure_bounds_and_same_tick_site_conflict(self):
        self.assertIsNone(run(planted=site_plant(20),damage=[combat(20)])["rotationResponse"])
        self.assertIsNone(run(damage=[combat(7)])["rotationResponse"])
        self.assertIsNone(run(damage=[combat(10),combat(10,"T4","CT4","TopofMid",victim="BombsiteB")])["rotationResponse"])
        r=run(damage=[combat(11),combat(10,"T4","CT4","TopofMid",victim="BombsiteB")])["rotationResponse"]
        self.assertEqual((r["triggerSite"],r["triggerTick"]),("B",tick(10)))
        self.assertIsNone(run(plant_coverage="partial",damage=[combat(10)])["rotationResponse"])

    def test_utility_counts_only_two_identified_effects_within_six_seconds(self):
        r=run(utility=[detonate(6,"A","f"),detonate(12,"A","g")])["rotationResponse"]
        self.assertEqual((r["triggerKind"],r["triggerTick"]),("utility",tick(12)))
        self.assertIsNone(run(utility=[detonate(6,"A","f"),detonate(12,"A","f")])["rotationResponse"])
        self.assertIsNone(run(utility=[detonate(6,"A","f"),detonate(12+1/RATE,"A","g")])["rotationResponse"])
        u={"locationSource":"thrower_callout",**{k:v for k,v in detonate(12,"A","g").items() if k!="locationSource"}}
        self.assertIsNone(run(utility=[detonate(6,"A","f"),u])["rotationResponse"])

    def test_posture_plant_plus_eight_by_site_never_uses_outside_window(self):
        for site,n,on,t_posture in [("A","BombsiteA",1,"off_site"),("B","BombsiteB",3,"on_site"),
                                    ("A","BombsiteA",2,"split")]:
            planted=site_plant(20,site)
            sample_t=[n]*on+["Middle"]*(4-on)+["dead"]
            f=grid(50)
            f[20]=row(20,t=(n,*TT[1:]))
            f[28]=row(28,t=sample_t)
            post=run(side="T",planted=planted,frames=f)["postPlant"]
            self.assertEqual((post["tPosture"],post["postureTick"],post["onSiteCount"],post["offSiteCount"]),
                             (t_posture,tick(28),on,4-on))
            self.assertEqual(run(side="T",planted=planted,frames=[x for x in f if x["tick"] not in {tick(28),tick(29)}])["postPlant"]["tPosture"],"unknown")

    def test_posture_first_valid_native_frame_in_inclusive_eight_to_nine_band(self):
        base=grid(50,omits=(28,29))
        for second in (28,28.40625,29):
            native=base+[row(second,t=("BombsiteA",)*3+("LongA",)*2)]
            r=run(side="T",frames=native,planted=site_plant())["postPlant"]
            self.assertEqual((r["tPosture"],r["postureTick"],r["postureSeconds"]),("on_site",tick(second),second-20))
            self.assertEqual(r["postureTime"],f"+{second-20:.2f}".rstrip("0").rstrip(".")+" s")
        for second in (27.984375,29.015625):
            r=run(side="T",frames=base+[row(second)],planted=site_plant())["postPlant"]
            self.assertIsNone(r["postureTick"])
            self.assertEqual(r["tPosture"],"unknown")
        r=run(side="T",frames=base+[row(28.25,t=("BombsiteA",None,"Catwalk","Middle","Middle")),row(29)],planted=site_plant())["postPlant"]
        self.assertEqual((r["postureTick"],r["tPosture"]),(tick(29),"off_site"))
        # Prefer a usable exact +8.0 frame over the more populated later
        # frame, regardless of input order or a change in the posture bucket.
        r=run(side="T",frames=base+[row(29,t=("BombsiteA",)*5),row(28)],planted=site_plant())["postPlant"]
        self.assertEqual((r["postureTick"],r["tPosture"]),(tick(28),"off_site"))
        incomplete=[row(28,t=("BombsiteA",None,"Catwalk","Middle","Middle")),row(29.25)]
        r=run(side="T",frames=base+incomplete,planted=site_plant())["postPlant"]
        self.assertEqual((r["postureTick"],r["tPosture"]),(None,"unknown"))
        for ended in (27,28,29):
            f=grid(ended,omits=(28,)) if ended==29 else grid(ended)
            r=run(side="T",end=ended,frames=f,planted=site_plant())["postPlant"]
            self.assertIsNone(r["postureTick"])

    def test_posture_stops_strictly_before_a_verified_bomb_terminal(self):
        for kind in ("bomb_defused", "bomb_exploded"):
            for before in (27,28,28.25):
                with self.subTest(kind=kind, terminal=before):
                    base=grid(50,omits=(28,29))
                    f=base+[row(28.25),row(29)]
                    terminal={"status":"observed", "tick":tick(before), "kind":kind}
                    post=run(side="T",frames=f,planted=site_plant(),bomb_terminal=terminal)["postPlant"]
                    self.assertEqual((post["postureTick"],post["tPosture"]),(None,"unknown"))
            terminal={"status":"observed","tick":tick(29),"kind":kind}
            post=run(side="T",frames=f,planted=site_plant(),bomb_terminal=terminal)["postPlant"]
            self.assertEqual((post["postureTick"],post["postureSeconds"]),(tick(28.25),8.25))
        # A native packet needs verified provenance, not just a suspicious time.
        for status in ("unknown","none_observed"):
            post=run(side="T",planted=site_plant(),bomb_terminal={
                "status":status,"tick":tick(27),"kind":"bomb_defused"})["postPlant"]
            self.assertEqual(post["postureTick"],tick(28))

    def test_plant_census_cannot_admit_a_returning_dead_actor(self):
        f=grid(50)
        f[20]=row(20,t=(*TT[:4],"dead"))
        r=run(side="T",planted=site_plant(),frames=f)["postPlant"]
        self.assertEqual(r["tPosture"],"unknown")
        f[20]=row(20,t=("dead",*TT[1:]))
        r=run(side="T",planted=site_plant(),frames=f)["postPlant"]
        self.assertIsNone(r["tAliveAtPlant"])
        self.assertIsNone(r["ctDownPlayers"])

    def test_postplant_remote_contact_is_not_retake_or_save(self):
        r=run(planted=site_plant(),damage=[combat(30,"T4","CT4","BombsiteB")])["postPlant"]
        self.assertEqual((r["postPlantCombat"],r["ctDecision"]),("observed","unknown"))
        r=run(planted=site_plant(),damage=[combat(50)])["postPlant"]
        self.assertEqual((r["ctDecision"],r["ctDecisionBasis"],r["decisionTick"]),("retake","site_contact",tick(50)))

    def test_retakes_need_majority_entries_or_exact_distance_approach(self):
        bases=("BDoors","BDoors","BombsiteB","dead","dead")
        def reach(s): return bases if s<30 else ("BombsiteA","BombsiteA",*bases[2:])
        r=run(planted=site_plant(),frames=grid(50,change=reach))["postPlant"]
        self.assertEqual((r["ctDecision"],r["ctDecisionBasis"],r["ctDownPlayers"]),("retake","site_entry",True))
        def distance(x):
            return lambda s: {"T0":(0,0),"CT0":(1800 if s<25 else x,0),"CT1":(1800 if s<25 else x,0),"CT2":(1800,0)}
        r=run(planted=site_plant(),frames=grid(50,ct=bases,xy=distance(1450)))["postPlant"]
        self.assertEqual((r["ctDecision"],r["ctDecisionBasis"]),("retake","distance_approach"))
        r=run(planted=site_plant(),frames=grid(50,ct=bases,xy=distance(1451)))["postPlant"]
        self.assertNotEqual(r["ctDecision"],"retake")

    def test_save_requires_complete_combat_routes_and_survivors_far_at_score(self):
        bases=("BDoors","BDoors","BombsiteB","dead","dead")
        spatial=lambda s:{"T0":(0,0),"CT0":(1700+s,0),"CT1":(1800,0),"CT2":(1900,0)}
        f=grid(50,ct=bases,xy=spatial)
        r=run(planted=site_plant(),frames=f)["postPlant"]
        self.assertEqual((r["ctDecision"],r["ctDecisionBasis"],r["postPlantCombat"]),("save","disengagement","none_observed"))
        for missing in [grid(50,ct=bases),grid(50,ct=bases,xy=spatial,omits=[32]),f[:-1]]:
            self.assertEqual(run(planted=site_plant(),frames=missing)["postPlant"]["ctDecision"],"unknown")
        self.assertEqual(run(planted=site_plant(),frames=f,coverage={"kill":"complete","damage":"partial"})["postPlant"]["ctDecision"],"unknown")

    def test_ambiguous_plant_or_score_tick_has_no_postplant_window(self):
        for planted,coverage in [(site_plant(50),"observed"),(site_plant(),"partial"),
                                 ({**site_plant(),"site":"B"},"observed")]:
            self.assertIsNone(run(planted=planted,plant_coverage=coverage)["postPlant"])

    def test_retained_moments_exact_only_and_do_not_substitute_settle_for_death(self):
        hit=combat(10)
        died=combat(14,"T4","CT4","BombsiteB")
        raw=run(planted=site_plant(),damage=[hit],kills=[died],tactics=formation())
        self.assertIn(tick(20),batch2_anchor_ticks(raw))
        bound=bind_batch2(raw,{tick(8):f"tick-{tick(8)}",tick(20):f"tick-{tick(20)}",tick(10):f"tick-{tick(11)}"})
        self.assertEqual(bound["postPlant"]["plantMoment"],f"tick-{tick(20)}")
        self.assertIsNone(bound["rotationResponse"]["triggerMoment"])
        self.assertIsNone(bound["soloAnchors"][0]["moment"])
        self.assertEqual(bound["soloAnchors"][0]["settleMoment"],f"tick-{tick(8)}")
        self.assertIsNone(raw["postPlant"]["plantMoment"])

if __name__ == "__main__":
    unittest.main()
