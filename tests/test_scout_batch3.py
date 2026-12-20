"""Opening Utility coverage and geometry acceptance; all zone bounds synthetic."""
import unittest

from bobby.scout_batch3 import SOURCE, WindowLandingProfile, bind_batch3, derive_batch3

F=4096
RATE=64
PROFILE=WindowLandingProfile("synthetic-window-v1",("12345",),(-2,2,-2,2,90,104),(-5,5,-5,5,84,112))
OWN=[{"id":side+str(i),"label":side+str(i),"team":side+" team","side":side}
     for side in ("CT","T") for i in range(5)]


def world(x=0,y=0,z=96):
    return {"x":x,"y":y,"z":z}


def row(sec=4,i=1,*,side="T",xyz=None,**kw):
    return {"id":f"smokegrenade_detonate:{i}","source":SOURCE,"sourceOrdinal":i,"tick":F+int(sec*RATE),
            "actorId":side+"0","side":side,"kind":"smoke","world":xyz if xyz is not None else world(),
            "coordinateSource":"native_effect_xyz",**kw}


def trial(landings=(),*,side="T",phase="regulation_buy",rn=6,roster=None,rate=RATE,end=80,plant=None,
          patch="12345",profile=PROFILE,scope=None,coverage=None,plant_state="none_observed",score=True,secs=25,retained=None,
          tier="full"):
    win={"mapName":"de_mirage","patchVersion":patch,"roundPhase":phase,"roundNumber":rn,"tickRate":rate,
         "freezeEndTick":F,"roundEndTick":F+end*rate,"plantEvidenceCoverage":{"status":plant_state,"source":"bomb_planted"}}
    if score:
        win["scoreEndTick"]=win["roundEndTick"]
    if scope:
        win.update(scope)
    if coverage is None:
        coverage={"status":"complete","source":SOURCE,"windowStartTick":F,"windowEndTick":F+min(25*rate,end*rate-1)}
    return derive_batch3(side=side,roster=OWN if roster is None else roster,frames=[],landings=landings,coverage=coverage,
                         plant=plant,window=win,tactics={"loadoutTier":tier},profile=profile,window_seconds=secs,
                         retained_moments=retained)


class Batch3Tests(unittest.TestCase):
    def test_exact_native_coordinate_positive_and_actual_source_not_thrower(self):
        a=row(3,xyz=world(),throwerNativeCallout="TSpawn",throwerWorld={"x":100,"y":200,"z":300})
        r=trial([a])
        self.assertEqual((r["smokeCoverage"],r["landingProfile"],r["tokens"][0]["zone"]),("observed","synthetic-window-v1","WINDOW"))
        self.assertEqual(r["observedLandings"][0]["world"],world())
        self.assertNotIn("throwerWorld",r["observedLandings"][0])
        off=row(4,xyz=world(10,10,80),throwerNativeCallout="SnipersNest",throwerWorld=world())
        non=trial([off])
        self.assertEqual(non["tokens"],[])
        self.assertEqual(non["smokeCoverage"],"observed")

    def test_stacked_floor_boundary_and_guard_band_never_vote(self):
        for xyz in [world(2,0,96),world(0,0,90),world(0,0,104),world(0,0,112),world(4,0,96)]:
            with self.subTest(xyz=xyz):
                r=trial([row(xyz=xyz)])
                self.assertEqual((r["smokeCoverage"],r["tokens"]),("partial",[]))
        lower=trial([row(xyz=world(0,0,66))])
        self.assertEqual(lower["observedLandings"][0]["zoneStatus"],"outside_profile")
        self.assertEqual(lower["tokens"],[])

    def test_no_builtin_or_unmatched_build_preserves_raw_only(self):
        for params in ({"profile":None},{"patch":"12346"}):
            r=trial([row()],**params)
            self.assertEqual((r["smokeCoverage"],r["landingProfile"],r["tokens"]),("unknown",None,[]))
            self.assertEqual(r["observedLandings"][0]["zone"],None)

    def test_malformed_xyz_revision_or_alias_never_becomes_positive_or_negative(self):
        a=row()
        for bad in [{**a,"world":{"x":0,"y":0,"z":float("nan")}}, {**a,"world":{"x":0,"y":0}},
                    {**a,"coordinateSource":"thrower_xyz"},{"tick":a["tick"]}]:
            r=trial([bad])
            self.assertFalse(r["tokens"])
            self.assertEqual(r["smokeCoverage"],"partial")
        for twin in [{**a,"world":{"x":0,"y":0}}, {**a,"id":"forged-id"},{**a,"tick":None},
                     {**a,"tick":F+30*RATE}]:
            r=trial([a,twin])
            self.assertFalse(r["observedLandings"])
            self.assertEqual(r["smokeCoverage"],"partial")
        self.assertEqual(len(trial([a,a])["observedLandings"]),1)

    def test_one_earliest_window_token_per_round_and_no_ct_tokens(self):
        r=trial([row(8,1),row(2,3),row(5,4,side="CT"),row(2,2)])
        self.assertEqual(len(r["observedLandings"]),3)
        self.assertEqual(len(r["tokens"]),1)
        self.assertEqual(r["tokens"][0]["landingId"],"smokegrenade_detonate:2")
        self.assertTrue(r["tokens"][0]["inSpawnWindow"])

    def test_window_inclusivity_12_25_with_actual_non64_tick_rate(self):
        d=trial([row(12),row(25,2),row(25+1/RATE,3)])
        self.assertEqual(len(d["observedLandings"]),2)
        self.assertEqual(len(trial([row(12),row(12+1/RATE,2)],secs=12)["observedLandings"]),1)
        rate=128
        p=F+25*rate
        d=trial([{**row(),"tick":p}, {**row(5,2),"tick":p+1}],rate=rate)
        self.assertEqual([(e["tick"],e["zone"]) for e in d["observedLandings"]],[(p,"WINDOW")])
        self.assertFalse(d["tokens"][0]["inSpawnWindow"])

    def test_attested_empty_differs_from_unavailable_and_short_window(self):
        self.assertEqual((trial()["smokeCoverage"],trial()["tokens"]),("observed",[]))
        self.assertEqual(trial(coverage={})["smokeCoverage"],"unknown")
        self.assertEqual(trial(end=25)["smokeCoverage"],"partial")
        r=trial([row()],coverage={"status":"partial","source":SOURCE,"windowStartTick":F,"windowEndTick":F+25*RATE})
        self.assertTrue(r["tokens"])
        self.assertNotEqual(r["smokeCoverage"],"observed")

    def test_synthetic_unverified_pistol_partial_roster_or_unscored_rejected(self):
        for settings in [{"side":"CT"},{"phase":"regulation_pistol"},{"rn":13},{"phase":"overtime"},
                         {"score":False},{"roster":OWN[1:]},{"roster":OWN[:-1]},
                         {"scope":{"mapName":"de_dust2"}},{"scope":{"scoreEndTick":F+30*RATE}},
                         {"roster":[*OWN[:-1],{**OWN[-1],"team":"somebody else"}]}]:
            with self.subTest(settings=settings):
                r=trial([row()],**settings)
                self.assertFalse(r["eligible"])
                self.assertFalse(r["observedLandings"])
        self.assertFalse(trial([row()],tier="strict_eco")["eligible"])
        self.assertTrue(trial([row()],tier="mixed")["eligible"])

    def test_plant_outcome_independent_of_utility_and_postplant_smoke_excluded(self):
        p={"tick":F+20*RATE,"site":"B","nativeCallout":"BombsiteB","evidence":{"source":"bomb_planted"}}
        r=trial([row(5,1),row(20,2),row(21,3)],plant=p,plant_state="observed")
        self.assertEqual((r["plantOutcome"],r["smokeCoverage"]),("B","partial"))
        self.assertEqual([e["id"] for e in r["observedLandings"]],["smokegrenade_detonate:1"])
        self.assertEqual(trial(plant=p,plant_state="partial")["plantOutcome"],"unknown")
        self.assertEqual(trial(plant={**p,"nativeCallout":"BombsiteA"},plant_state="observed")["plantOutcome"],"unknown")
        self.assertEqual(trial()["plantOutcome"],"no_plant")
        self.assertEqual(trial(plant=p)["plantOutcome"],"unknown")
        tired={**p,"tick":F+80*RATE}
        self.assertEqual(trial(plant=tired,plant_state="observed")["plantOutcome"],"unknown")

    def test_profile_requires_build_and_reviewed_nested_bounds(self):
        for invalid in [("bad profile",("12345",),(-2,2,-2,2,90,104),(-5,5,-5,5,84,112)),
                        ("test",("latest",),(-2,2,-2,2,90,104),(-5,5,-5,5,84,112)),
                        ("test",("12345",),(-50,2,-2,2,90,104),(-5,5,-5,5,84,112)),
                        ("test",("12345",),(-2,2,-2,2,float("nan"),104),(-5,5,-5,5,84,112))]:
            with self.assertRaises(ValueError):
                WindowLandingProfile(*invalid)

    def test_only_same_native_tick_binds_and_original_unmodified(self):
        raw=trial([row(4)])
        tick=raw["tokens"][0]["tick"]
        wrong=bind_batch3(raw,{tick:f"tick-{tick+1}",tick-1:f"tick-{tick-1}"})
        self.assertIsNone(wrong["tokens"][0]["moment"])
        direct=bind_batch3(raw,{tick:f"tick-{tick}"})
        self.assertEqual(direct["tokens"][0]["moment"],f"tick-{tick}")
        self.assertEqual(direct["observedLandings"][0]["moment"],f"tick-{tick}")
        self.assertIsNone(raw["observedLandings"][0]["moment"])

    def test_compact_cap_keeps_positive_native_receipt_and_no_fake_absence(self):
        r=trial([row(i,i,xyz=world(50,20,70)) for i in range(1,16)]+[row(16,17)])
        self.assertEqual((r["observedLandingCount"],len(r["observedLandings"])),(16,12))
        self.assertEqual(r["observedLandings"][-1]["id"],r["tokens"][0]["landingId"])
        r=trial([row(4,i,xyz=world(50,20,70)) for i in range(85)])
        self.assertEqual(r["smokeCoverage"],"partial")

if __name__ == "__main__":
    unittest.main()
