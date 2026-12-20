"""Exact source and participation boundaries for Batch 1 scouting signals."""
import unittest

from bobby.scout_batch1 import BATCH1_FIELDS, batch1_anchor_ticks, bind_batch1, derive_batch1

F, RATE = 6400,64


def t(seconds):
    return F + round(RATE * seconds)


def roster():
    return [{"id":side+str(i), "side":side,"label":side+" player "+str(i)}
            for side in ("T","CT") for i in range(5)]


def sample(side,i, native, *, alive=True, x=None,y=0):
    return {"id":side+str(i),"side":side,"isAlive":alive,"nativeCallout":native,
            "world":{"x":x,"y":y} if x is not None else None}


def row(s,players):
    return {"tick":t(s),"players":players}


def kits(side,grade, phase="regulation_buy", coverage="complete", *, raw_awps=None, tick=F):
    own={"classification":grade,"side":side,"coverage":coverage}
    if raw_awps is not None:
        own["players"]=[{"playerId":side+str(i),"sampleTick":tick,"side":side,"complete":True,
                         "inventoryItemIds":[9,42] if i in raw_awps else [7,42]} for i in range(5)]
    return {"ruleset":"freeze-loadout-v1","tickClock":"demo","sampleTick":tick,
            "snapshotStatus":"read","phase":phase,"sides":{side:own}}


def plant(s=25, site="A"):
    return {"tick":t(s),"site":site,"nativeCallout":"Bombsite"+site if site else "Unknown",
            "evidence":{"source":"bomb_planted"}}


def contact(stream,s,a="T0",v="CT0",native="Catwalk"):
    field="player_hurt" if stream=="damage" else "player_death"
    return {"id":field+":1","kind":stream,"source":field,"tickClock":"demo","tick":t(s),
            "attackerId":a,"attackerSide":a.rstrip("0123456789"),"victimId":v,"victimSide":v.rstrip("0123456789"),
            "attackerEventNativeCallout":native,"victimEventNativeCallout":"BombsiteA","moment":f"tick-{t(s)}"}


def derive(*, side="T", phase="regulation_buy", frames=None, planted=None, coverage=None,
           map_name="de_dust2", end=95, awps=None, economy=None, contacts=None, retained=None, tactical=None, actors=None):
    return derive_batch1(side=side,roster=roster() if actors is None else actors,frames=frames or [],
        routes=[],window={"freezeEndTick":F,"roundEndTick":t(end),"tickRate":RATE,"positionSampleStepTicks":RATE,
                          "roundPhase":phase,"mapName":map_name,"plantEvidenceCoverage":{"status":coverage or ("observed" if planted else "unavailable")}},
        plant=planted,tactics=tactical or {},economy=economy,awp_player_ids_by_side=awps,
        contacts=contacts or {},retained_moments=retained)


class Batch1Tests(unittest.TestCase):
    def test_pistol_and_exact_existing_loadout_tiers(self):
        self.assertEqual(derive(phase="regulation_pistol")["loadoutTier"],"pistol")
        for grade in ("full","mixed","strict_eco"):
            self.assertEqual(derive(economy=kits("T",grade))["loadoutTier"],grade)
        for econ in [kits("T","full",coverage="incomplete"),kits("T","full", tick=F+1),kits("CT","full"),{"sides":{"T":{"classification":"full"}}}]:
            self.assertEqual(derive(economy=econ)["loadoutTier"],"unknown")
        self.assertEqual(derive(phase="overtime",economy=kits("T","full",phase="overtime"))["loadoutTier"],"unknown")
        self.assertEqual(set(derive()),BATCH1_FIELDS)

    def test_awp_inventory_checked_empty_missing_and_raw_item_ids(self):
        missing = derive(awps={"T":None})
        empty = derive(awps={"T":[]})
        self.assertEqual((missing["awpCoverage"],missing["awpPositions"]),("unknown",[]))
        self.assertEqual((empty["awpCoverage"],empty["awpPositions"]),("observed",[]))
        self.assertEqual(derive(awps={"T":["T0"]},economy=kits("T","full",coverage="incomplete"))["awpCoverage"],"partial")
        actual = derive(economy=kits("T","full",raw_awps={1}))
        self.assertEqual([p["playerId"] for p in actual["awpPositions"]],["T1"])
        self.assertNotIn("inventoryItemIds",str(actual))
        duplicate = derive(awps={"T":["T0","T0"]})
        self.assertEqual((duplicate["awpCoverage"],duplicate["awpPositions"]),("partial",[]))

    def test_awp_exact_12_and_20_no_nearest(self):
        frames=[row(11,[sample("T",0,"LongA")]),row(12,[sample("T",0,"CTMid")]),row(20,[sample("T",0,"BombsiteA")])]
        r=derive(awps={"T":["T0"]},frames=frames)
        position=r["awpPositions"][0]
        self.assertEqual((position["earlyLane"],position["settleLane"]),("MID","A_SITE"))
        self.assertEqual(batch1_anchor_ticks(r),(t(12),t(20)))
        self.assertEqual(position["earlyBasis"],"exact")
        self.assertIsNone(position["earlyMoment"])
        self.assertIsNone(derive(awps={"T":["T0"]},frames=frames[::2])["awpPositions"][0]["earlyLane"])

    def test_awp_predated_death_contiguous_read_and_no_later_settle(self):
        alive=row(10,[sample("T",0,"UpperTunnel")]); dead=row(11,[sample("T",0,"BombsiteA",alive=False)])
        p=derive(awps={"T":["T0"]},frames=[alive,dead])["awpPositions"][0]
        self.assertEqual((p["earlyLane"],p["earlyTick"],p["earlyBasis"],p["settleLane"]),("TUNS",t(10),"pre_death",None))
        old=row(8,[sample("T",0,"UpperTunnel")])
        self.assertIsNone(derive(awps={"T":["T0"]},frames=[old,dead])["awpPositions"][0]["earlyLane"])
        stale=row(20,[sample("T",0,"Middle")])
        self.assertIsNone(derive(awps={"T":["T0"]},frames=[alive,dead,stale])["awpPositions"][0]["settleLane"])

    def test_verified_early_death_is_usable_even_when_round_ends_before_twelve(self):
        frames=[row(8,[sample("T",0,"UpperTunnel")]),row(9,[sample("T",0,"UpperTunnel",alive=False)])]
        result=derive(awps={"T":["T0"]},frames=frames,end=11)["awpPositions"][0]
        self.assertEqual((result["earlyLane"],result["earlyTick"]),("TUNS",t(8)))
        at_score=derive(awps={"T":["T0"]},frames=frames,end=9)["awpPositions"][0]
        self.assertIsNone(at_score["earlyLane"])

    def test_awp_wrong_side_cannot_supply_exact_lane(self):
        player={**sample("T",0,"Middle"),"side":"CT"}
        r=derive(awps={"T":["T0"]},frames=[row(12,[player])])
        self.assertIsNone(r["awpPositions"][0]["earlyLane"])

    def test_tempo_exact_phase_boundaries_and_plant_without_site(self):
        for n,expected in [(34.98,"fast"),(35,"mid"),(75,"mid"),(75.02,"late")]:
            r=derive(planted=plant(n))
            self.assertEqual((r["tempoBucket"],r["commitBasis"],r["commitTick"]),(expected,"plant",t(n)))
        unknown_site=derive(planted=plant(40,None))
        self.assertEqual(unknown_site["tempoBucket"],"mid")
        self.assertIsNone(unknown_site["lurk"])
        self.assertIsNone(derive(side="CT",planted=plant(40))["tempoBucket"])

    def test_missing_or_contradictory_plant_is_not_uncommitted(self):
        for state in ["partial","unavailable","none_observed"]:
            self.assertIsNone(derive(planted=plant(20),coverage=state)["tempoBucket"])
        self.assertIsNone(derive(coverage="none_observed")["tempoBucket"])

    def test_site_commit_needs_first_contiguous_fully_covered_samples(self):
        early=[row(i,[sample("T", p,"LongA") for p in range(5)]) for i in range(6)]
        site=[sample("T",p,"BombsiteA" if p<3 else "LongA") for p in range(5)]
        inspected=derive(frames=early+[row(6,site),row(7,site)],coverage="none_observed")
        self.assertEqual((inspected["commitBasis"],inspected["commitTick"]),("site",t(6)))
        for frames in [early+[row(6,site)],early[:-1]+[row(6,site),row(7,site)],
                       early+[row(6,site),row(8,site)],early+[row(6,site),row(7,site)]]:
            kwargs={"end":7} if len(frames)==8 and frames[-1]["tick"]==t(7) else {}
            if kwargs or [r["tick"] for r in frames]!=[t(n) for n in range(8)]:
                self.assertIsNone(derive(frames=frames,coverage="none_observed",**kwargs)["tempoBucket"])

    def test_confirmation_does_not_shift_first_site_arrival_across_tempo_boundary(self):
        frames=[row(i,[sample("T",p,"LongA" if i<34 else "BombsiteA") for p in range(5)]) for i in range(36)]
        r=derive(frames=frames,coverage="none_observed",end=40)
        self.assertEqual((r["commitTick"],r["tempoBucket"]),(t(34),"fast"))

    def test_only_complete_no_site_window_is_uncommitted(self):
        frames=[row(i,[sample("T",p,"LongA") for p in range(5)]) for i in range(10)]
        self.assertEqual(derive(frames=frames,end=9,coverage="none_observed")["tempoBucket"],"uncommitted")
        self.assertIsNone(derive(frames=frames[:-1],end=9,coverage="none_observed")["tempoBucket"])
        self.assertIsNone(derive(frames=frames[:-1]+[row(9,[sample("T",0,"BombsiteB")])],end=9,
                                 coverage="none_observed")["tempoBucket"])

    def test_off_grid_site_observation_prevents_verified_no_commit(self):
        frames=[row(i,[sample("T",p,"LongA") for p in range(5)]) for i in range(10)]
        frames.append(row(5.5,[sample("T",p,"BombsiteA") for p in range(3)]))
        self.assertIsNone(derive(frames=frames,end=9,coverage="none_observed")["tempoBucket"])

    def test_conflicting_live_after_dead_row_does_not_prove_lurk(self):
        pack=[sample("T",p,"BombsiteA",x=0) for p in range(4)]
        r=derive(planted=plant(),frames=[row(20,[sample("T",4,"UpperTunnel",alive=False)]),
                    row(25,pack+[sample("T",4,"UpperTunnel",x=1800)])])
        self.assertEqual((r["lurkCoverage"],r["lurk"]),("partial",None))

    def test_world_verified_lurk_only_at_exact_commit_and_never_intent(self):
        pack = [sample("T",p,"BombsiteA",x=(p-1.5)*50) for p in range(4)]
        solo = sample("T",4,"UpperTunnel",x=1500)
        r=derive(planted=plant(25.25),frames=[row(25.25,pack+[solo])])
        self.assertEqual((r["lurkCoverage"],r["lurk"]["playerId"],r["lurk"]["distanceVerified"]),("observed","T4",True))
        self.assertEqual(r["lurk"]["distanceUnits"],1500.0)
        self.assertEqual(r["lurk"]["tick"],t(25.25))
        r=derive(planted=plant(25.25),frames=[row(25,pack+[solo])])
        self.assertEqual((r["lurkCoverage"],r["lurk"]),("unknown",None))

    def test_lurk_nearby_absence_complete_pack_and_partial_position(self):
        pack = [sample("T",p,"BombsiteA",x=0) for p in range(4)]
        for candidate in [sample("T",4,"UpperTunnel",x=1499.9),sample("T",4,"BombsiteA")]:
            r=derive(planted=plant(),frames=[row(25,pack+[candidate])])
            self.assertEqual((r["lurkCoverage"],r["lurk"]),("observed",None))
        r=derive(planted=plant(),frames=[row(25,pack+[sample("T",4,"UpperTunnel")])])
        self.assertEqual((r["lurkCoverage"],r["lurk"]["distanceVerified"]),("partial",False))
        missing=derive(planted=plant(),frames=[row(25,pack)])
        self.assertEqual((missing["lurkCoverage"],missing["lurk"]),("partial",None))

    def test_two_isolated_candidates_not_an_arbitrary_lurk_or_negative(self):
        pack=[sample("T",p,"BombsiteA",x=0) for p in range(3)]
        solo=[sample("T",p,"UpperTunnel",x=1700+p) for p in (3,4)]
        r=derive(planted=plant(),frames=[row(25,pack+solo)])
        self.assertEqual((r["lurkCoverage"],r["lurk"]),("partial",None))
        self.assertEqual([p["playerId"] for p in r["lurkCandidates"]],["T3","T4"])

    def test_opening_contact_and_kill_select_actual_side_involved(self):
        hit=contact("damage",9); kill=contact("kill",10,a="CT2",v="T1")
        contacts={"coverage":{"damage":"observed","kill":"observed"},"firstDamage":[hit],"firstKill":[kill]}
        r=derive(contacts=contacts)["openingDuel"]
        self.assertEqual((r["firstContactPlayerId"],r["firstContactRole"],r["firstContactLane"]),("T0","attacker","A_SHORT"))
        self.assertEqual((r["firstKillAttackerId"],r["firstKillVictimId"],r["teamGotFirstKill"]),("CT2","T1",False))
        ct=derive(contacts=contacts,side="CT")["openingDuel"]
        self.assertEqual((ct["firstContactPlayerId"],ct["firstContactRole"],ct["teamGotFirstKill"]),("CT0","victim",True))

    def test_opening_ties_no_contact_and_wrong_identity_are_distinct(self):
        hit=contact("damage",9)
        kill=contact("kill",10,a="CT2",v="T1")
        kwargs={"coverage":{"damage":"observed","kill":"observed"},"firstDamage":[hit,{**hit,"id":"other","victimId":"CT2"}],
                "firstKill":[kill,{**kill,"id":"other","attackerId":"CT3"}]}
        r=derive(contacts=kwargs)["openingDuel"]
        self.assertEqual((r["contactCoverage"],r["killCoverage"],r["teamGotFirstKill"]),("tied","tied",None))
        kwargs["firstDamage"]=[{**hit,"victimSide":"T"}]
        kwargs["coverage"]["kill"]="none_observed";kwargs["firstKill"]=[]
        r=derive(contacts=kwargs)["openingDuel"]
        self.assertEqual((r["contactCoverage"],r["killCoverage"]),("unknown","none_observed"))

    def test_contradictory_stream_reason_ignores_observed_tag(self):
        r=derive(contacts={"coverage":{"damage":"observed"},"coverageReason":{"damage":"ambiguous"},
                           "firstDamage":[contact("damage",9)]})["openingDuel"]
        self.assertEqual((r["contactCoverage"],r["firstContactPlayerId"]),("unknown",None))

    def test_opening_position_callout_conflict_omits_lane_only(self):
        hit={**contact("damage",9),
             "attackerPosition":{"id":"T0","side":"T","positionSampleTick":t(9),"positionSource":"parse_ticks_exact","nativeCallout":"LongA"}}
        r=derive(contacts={"coverage":{"damage":"observed"},"firstDamage":[hit]})["openingDuel"]
        self.assertEqual(r["firstContactPlayerId"],"T0")
        self.assertIsNone(r["firstContactLane"])

    def test_all_replay_anchors_bind_only_identical_retained_pins(self):
        hit=contact("damage",9); kill=contact("kill",10)
        frames=[row(12,[sample("T",0,"Middle")]),row(20,[sample("T",0,"LongA")])]
        raw=derive(awps={"T":["T0"]},frames=frames,contacts={"coverage":{"damage":"observed","kill":"observed"},
                   "firstDamage":[hit],"firstKill":[kill]},planted=plant(25))
        good=bind_batch1(raw,{t(n): f"tick-{t(n)}" for n in (9,10,12,20,25)})
        self.assertEqual(good["openingDuel"]["moment"],f"tick-{t(9)}")
        self.assertEqual(good["openingDuel"]["killMoment"],f"tick-{t(10)}")
        self.assertEqual(good["commitMoment"],f"tick-{t(25)}")
        self.assertEqual(good["awpPositions"][0]["earlyMoment"],f"tick-{t(12)}")
        wrong=bind_batch1(raw,{t(n):f"tick-{t(n-1)}" for n in (9,10,12,20,25)})
        self.assertIsNone(wrong["openingDuel"]["moment"])
        self.assertIsNone(wrong["commitMoment"])
        self.assertIsNone(wrong["awpPositions"][0]["earlyMoment"])
        self.assertIsNone(raw["openingDuel"]["moment"])
        self.assertEqual(batch1_anchor_ticks(raw),(t(25),t(12),t(20)))

if __name__ == "__main__":
    unittest.main()
