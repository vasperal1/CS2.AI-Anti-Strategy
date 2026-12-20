"""Synthetic classifier acceptance: all positions are fixture callouts."""
import unittest

from bobby.scout_tactics import bind_tactics, classify_round, ct_settle_tick

FREEZE, RATE, END = 3200, 64, 3200 + 42*64


def tick(sec):
    return FREEZE + round(sec * RATE)


def actor(side, index):
    return {"id":f"{side}{index}", "side":side, "label":f"Player {index}", "team":"Test"}


def rows(paths, side="T", *, step=RATE, omit=(), duplicate=()):
    spawn = side + "Spawn"
    result = []
    for t in range(FREEZE,END,step):
        elapsed = (t - FREEZE) / RATE
        if elapsed in omit:
            continue
        people = []
        for i,path in enumerate(paths):
            places = [p for at,p in path if at <= elapsed]
            place = places[-1] if places else spawn
            if not place:
                continue
            player = {**actor(side,i),"isAlive":place != "dead","nativeCallout":place}
            people.append(player)
            if (elapsed,i) in duplicate:
                people.append({**player,"nativeCallout":"BombsiteB"})
        result.append({"tick":t, "players":people})
    return result


def plant(site="A", sec=24):
    t = tick(sec)
    return {"tick":t,"site":site,"time":f"+{sec} s", "moment":f"tick-{t}", "nativeCallout":"Bombsite"+site,
            "evidence":{"source":"bomb_planted", "sitePrecision":"exact_native_callout"}}


def contact(sec=22):
    return {"coverage":{"damage":"observed","kill":"observed"},
            "firstDamage":[{"tick":tick(sec)}],"firstKill":[{"tick":tick(sec+1)}]}


def classify(paths, *, side="T", map_name="de_dust2", event=None, planted=None, omit=(), duplicate=(),
             roster=None, step=RATE, anchors=None, plant_coverage=None, extras=()):
    return classify_round(side=side, roster=roster if roster is not None else [actor(side,i) for i in range(5)],
        frames=[*rows(paths, side, step=step, omit=omit, duplicate=duplicate), *extras], routes=[],
        contacts=event or {}, plant=planted, window={"mapName":map_name,"freezeEndTick":FREEZE,
          "roundEndTick":END,"tickRate":RATE,"positionSampleStepTicks":step,
          "plantEvidenceCoverage":{"status":plant_coverage or ("observed" if planted else "none_observed")}},
        retained_moments=anchors)


def short(arrival=18):
    return [(9,"Catwalk"),(11,"ShortStairs"),(arrival,"BombsiteA")]


def long(arrival=20):
    return [(9,"LongA"),(arrival-1,"ARamp"),(arrival,"BombsiteA")]


def tunnel(arrival=18):
    return [(9,"UpperTunnel"),(arrival,"BombsiteB")]


def bmid(entry=20, door="BDoors"):
    return [(9,"Middle"),(12,"CTMid"),(entry-1,door),(entry,"BombsiteB")]


def ct_routes():
    return [[(5,"LongA")], [(5,"ShortStairs")], [(5,"CTMid")], [(5,"BombsiteB"),(9,"UpperTunnel")],
            [(5,"BombsiteB")]]


class ClassifierTests(unittest.TestCase):
    def test_a_split_exact_continuous_branches_and_arrival(self):
        r=classify([short()]*3+[long()]*2,planted=plant())
        self.assertEqual(r["primaryLabel"],"A Split")
        self.assertEqual(r["confidence"],"observed")
        self.assertEqual(r["laneCounts"],{"A_SHORT":3,"A_LONG":2})
        self.assertEqual(r["anchorTick"],tick(20))
        self.assertEqual(len(r["evidence"][0]["playerIds"]),5)
        self.assertIsNone(r["anchorMoment"])
        self.assertTrue(any(x["kind"]=="plant" for x in r["evidence"]))

    def test_a_split_does_not_require_plant(self):
        r=classify([short()]*3+[long()]*2)
        self.assertEqual(r["primaryLabel"],"A Split")

    def test_short_players_do_not_reach_and_plant_is_not_a_split(self):
        r=classify([[(9,"Catwalk"),(11,"APlatform")]]*3+[long()]*2,planted=plant())
        self.assertEqual(r["confidence"],"partial")
        self.assertNotEqual(r["primaryLabel"],"A Split")

    def test_aplatform_is_not_a_short_ingress(self):
        r=classify([[(9,"APlatform"),(18,"BombsiteA")]]*3+[long()]*2)
        self.assertNotEqual(r["primaryLabel"],"A Split")

    def test_site_alone_and_previous_lane_evidence_are_not_a_split(self):
        r=classify([[(9,"Catwalk"),(12,"Middle"),(19,"BombsiteA")]]*3+[long()]*2)
        self.assertNotEqual(r["primaryLabel"],"A Split")

    def test_nonoverlapping_or_delayed_arrivals_are_not_a_split(self):
        for left in [short()+[(19,"dead")], short()+[(19,"Catwalk")], short()]:
            with self.subTest(left=left):
                # Last case all alive on site but arrival groups were 9 seconds apart.
                r=classify([left]*3+[long(27)]*2)
                self.assertNotEqual(r["primaryLabel"],"A Split")

    def test_missing_last_approach_frame_removes_split_proof(self):
        r=classify([short()]*3+[long()]*2,omit=[17,19])
        self.assertNotEqual(r["primaryLabel"],"A Split")
        self.assertEqual(r["routeCoverage"]["state"],"partial")
        self.assertEqual(r["dwellCoverage"]["state"],"observed")

    def test_split_b_requires_mid_via_verified_b_door_or_window(self):
        r=classify([tunnel()]*3+[bmid()]*2,planted=plant("B"))
        self.assertEqual(r["primaryLabel"],"B Split")
        self.assertEqual(r["laneCounts"],{"TUNS":3,"MID":2})
        for substitute in ["CTMid","MidDoors","Middle","CTSpawn"]:
            q=classify([tunnel()]*3+[bmid(door=substitute)]*2,planted=plant("B"))
            self.assertNotEqual(q["primaryLabel"],"B Split")

    def test_mirage_a_supported_natively_ancient_generic_ingress_not_claimed(self):
        paths=[[(10,"TRamp"),(18,"BombsiteA")]]*3+[[(10,"PalaceInterior"),(20,"BombsiteA")]]*2
        self.assertEqual(classify(paths,map_name="de_mirage")["primaryLabel"],"A Split")
        self.assertEqual(classify(paths,map_name="de_ancient")["confidence"],"partial")

    def test_mid_needs_five_at_the_same_tick_and_more_than_four_ids(self):
        together=[[(10,"Middle"),(11,"CTMid")]]*5
        r=classify(together)
        self.assertEqual(r["primaryLabel"],"5 up Mid")
        self.assertEqual(r["laneCounts"],{"MID":5})
        sequential=together[:4]+[[(10,"LongA"),(11,"LongA"),(12,"Middle")]]
        sequential[0]=[(10,"Middle"),(11,"LongA")]
        self.assertEqual(classify(sequential)["primaryLabel"],"Heavy Mid")
        self.assertEqual(classify(together[:4]+[[]])["confidence"],"observed")  # fifth is in spawn, not mid
        self.assertEqual(classify(together[:4],roster=[actor("T",i) for i in range(4)])["confidence"],"partial")
        self.assertNotEqual(classify(together,duplicate=[(10,0),(11,0)],omit=list(range(12,26)))["primaryLabel"],"5 up Mid")

    def test_fast_b_hit_requires_four_actual_arrivals_not_rush_intent(self):
        r=classify([tunnel()]*4+[[(13,"LongA")]],planted=plant("B"))
        self.assertEqual(r["primaryLabel"],"Fast B hit")
        self.assertEqual(r["laneCounts"],{"TUNS":4})
        r=classify([[(9,"UpperTunnel")]]*4+[tunnel()],planted=plant("B"))
        self.assertNotEqual(r["primaryLabel"],"Fast B hit")

    def test_contradictory_plant_and_lane_do_not_become_same_play(self):
        r=classify([short()]*3+[long()]*2,planted=plant("B"))
        self.assertEqual(r["primaryLabel"],"Plant at B")
        self.assertEqual(r["confidence"],"partial")
        self.assertEqual(r["laneCounts"],{})

    def test_ct_five_nonspawn_settle_plus_a_separately_observed_push(self):
        r=classify(ct_routes(),side="CT",event=contact())
        self.assertEqual(r["primaryLabel"],"2A - 1Mid - 2B")
        self.assertEqual(r["laneCounts"],{"A":2,"MID":1,"B":2})
        self.assertEqual(r["anchorTick"],tick(15))
        self.assertEqual(r["earlyAggression"][0]["label"],"Upper Tunnel Push")
        self.assertEqual(r["earlyAggression"][0]["startTick"],tick(9))
        self.assertEqual(r["earlyAggression"][0]["playerIds"],["CT3"])

    def test_unknown_contact_timing_does_not_hide_valid_ct_snapshot(self):
        r=classify(ct_routes()[:3]+[[(5,"BombsiteB")]]*2,side="CT")
        self.assertEqual(r["primaryLabel"],"2A - 1Mid - 2B")
        self.assertEqual(r["confidence"],"observed")
        self.assertFalse(r["formationSnapshot"]["preContactVerified"])
        self.assertEqual(r["formationSnapshot"]["contactRelation"],"unknown")
        self.assertIn("timing unverified",r["detail"])

    def test_ct_early_contact_clamps_at_eight_but_never_claims_precontact(self):
        r=classify(ct_routes(),side="CT",event=contact(7))
        self.assertEqual(r["primaryLabel"],"2A - 1Mid - 2B")
        self.assertEqual(r["anchorTick"],tick(8))
        self.assertEqual(r["formationSnapshot"]["contactRelation"],"at_or_after_recorded_contact")
        self.assertFalse(r["formationSnapshot"]["preContactVerified"])
        self.assertIn("at or after recorded contact",r["detail"])

    def test_ct_spawn_dead_or_missing_exact_sample_are_not_a_snapshot(self):
        for paths, omit in [([[]]*5,()), (ct_routes(),(15,)),
                            (ct_routes()[:4]+[[(14,"dead")]],())]:
            r=classify(paths,side="CT",event=contact(),omit=omit)
            self.assertIsNone(r["formationSnapshot"])
            self.assertNotEqual(r["primaryLabel"],"2A - 1Mid - 2B")

    def test_ct_classification_uses_single_sample_not_two_seconds_stationary(self):
        shape=["LongA","ShortStairs","MidDoors","BDoors","BombsiteB"]
        paths=[[(13,native),(14,"BombsiteA"),(15,native)] for native in shape]
        r=classify(paths,side="CT",event=contact(),omit=(13,))
        self.assertEqual((r["primaryLabel"],r["confidence"]),("2A - 1Mid - 2B","observed"))
        self.assertEqual(r["formationSnapshot"]["method"],"single-exact-ct-lanes-v2")
        self.assertEqual([x["kind"] for x in r["evidence"]],["formed"])
        self.assertNotIn("held",r["detail"])

    def test_ct_arbitrary_exact_settle_tick_has_no_nearby_substitute(self):
        proof = contact(13.25)
        paths = [[(5,p)] for p in ("LongA","ShortStairs","MidDoors","BDoors","BombsiteB")]
        # Contact at 13.25 demands 11.25, not the regular 11 or 12 second sample.
        none = classify(paths,side="CT",event=proof)
        self.assertIsNone(none["formationSnapshot"])
        expected = [*rows(paths,side="CT",step=RATE//4)]
        exact = next(sample for sample in expected if sample["tick"] == tick(11.25))
        r=classify(paths,side="CT",event=proof,extras=(exact,),anchors={tick(11.25):f"tick-{tick(11.25)}"})
        self.assertEqual(r["anchorTick"],tick(11.25))
        self.assertEqual(r["anchorMoment"],f"tick-{tick(11.25)}")
        self.assertEqual(r["confidence"],"observed")

    def test_ct_target_formula_never_clamps_beyond_live_round(self):
        window={"mapName":"de_mirage","freezeEndTick":FREEZE,"roundEndTick":tick(15),"tickRate":RATE}
        self.assertIsNone(ct_settle_tick(window, {}))
        self.assertEqual(ct_settle_tick(window,contact(13.25)),tick(11.25))
        self.assertEqual(ct_settle_tick(window,contact(4)),tick(8))
        self.assertIsNone(ct_settle_tick({**window,"roundEndTick":tick(8)},contact(4)))

    def test_mirage_ct_mid_b_and_a_are_independent_of_t_approach_lanes(self):
        mids="Middle TopofMid Mid Catwalk Short SnipersNest Window Ladder Connector Underpass".split()
        b_lanes="BombsiteB Apartments BApps Market Kitchen BackAlley Shop Van Truck".split()
        a_lanes="BombsiteA Palace PalaceInterior Ramp TRamp Tetris Stairs Jungle Ticket Sandwich".split()
        for names, other in [(mids,("Ticket","Shop","Mid","Window")), (b_lanes,("Ticket","Short","Window","Mid")),
                             (a_lanes,("Short","Window","Mid","Shop"))]:
            for name in names:
                with self.subTest(native=name):
                    paths=[[(12,label)] for label in (*other,name)]
                    r=classify(paths,side="CT",map_name="de_mirage",event=contact())
                    self.assertEqual(tuple(r["laneCounts"].get(k) for k in ("A","MID","B")),(1,3,1))
        for unaudited in ("House","SideAlley","Barracks","MirageUnmapped"):
            r=classify([[(12,p)] for p in ("Ticket","Short","Window","Shop",unaudited)],
                       side="CT",map_name="de_mirage")
            self.assertIsNone(r["formationSnapshot"])
        # CT Short belongs to MID only for this snapshot; Mirage T never treats
        # plain Short as one of its versioned B-route chains.
        t_paths=[[(10,"Apartments"),(19,"BombsiteB")]]*3+[[(10,"Short"),(19,"BombsiteB")]]*2
        self.assertNotEqual(classify(t_paths,map_name="de_mirage")["primaryLabel"],"B Split")

    def test_ancient_audited_lanes_verify_only_a_complete_ordinary_snapshot(self):
        # Same audited map-native names as the two build-14189 pistols.
        for positions, expected in [
            (("SideEntrance","House","BombsiteA","Alley","SideEntrance"),"1A - 1Mid - 3B"),
            (("House","Alley","BombsiteB","BombsiteA","SideHall"),"2A - 1Mid - 2B"),
            (("TopofMid","Ramp","MainHall","SideHall","BombsiteB"),"2A - 1Mid - 2B")]:
            with self.subTest(positions=positions):
                r=classify([[(9,p)] for p in positions],side="CT",map_name="de_ancient",
                           event=contact(),anchors={tick(15):f"tick-{tick(15)}"})
                self.assertEqual((r["primaryLabel"],r["confidence"],r["anchorMoment"]),
                                 (expected,"observed",f"tick-{tick(15)}"))
        for unknown in ("Outside","Tunnel","Ruins","Water","CTSpawn","RampFake","Barracks"):
            paths=[[(9,p)] for p in ("BombsiteA","SideHall","Alley","SideEntrance",unknown)]
            r=classify(paths,side="CT",map_name="de_ancient",event=contact())
            self.assertIsNone(r["formationSnapshot"])
            self.assertEqual(r["confidence"],"unknown")

    def test_mirage_ct_spawn_requires_same_player_contiguous_a_departure(self):
        anchors=[[(10,c)] for c in ("Window","Ladder","Underpass","Kitchen")]
        r=classify([[(16,"Ticket"),(17,"BombsiteA")],*anchors],side="CT",map_name="de_mirage",event=contact())
        self.assertEqual(r["primaryLabel"],"1A - 3Mid - 1B")
        self.assertEqual(r["formationSnapshot"]["spawnRotationsToA"],
                         [{"playerId":"CT0","entryTick":tick(16),"confirmTick":tick(17)}])
        self.assertIn("CTSpawn → A",r["detail"])
        for route, omit in [([],()), ([(16,"Market")],()), ([(19,"Ticket")],()),
                            ([(16,"Ticket")],(16,)), ([(16,"Window"),(17,"Ticket")],())]:
            q=classify([route,*anchors],side="CT",map_name="de_mirage",event=contact(),omit=omit)
            self.assertIsNone(q["formationSnapshot"])
        q=classify([[(16,"Ticket")]]*5,side="CT",map_name="de_mirage",event=contact())
        self.assertIsNone(q["formationSnapshot"]) # never promote all five waiting in spawn
        q=classify([[(15,"Ticket")],*anchors],side="CT",map_name="de_mirage",event=contact(16))
        self.assertIsNone(q["formationSnapshot"]) # not corroborated before contact

    def test_ct_zone_starts_unknown_not_a_push_without_transition(self):
        r=classify([[ (0,"UpperTunnel") ]]+[[]]*4,side="CT",event=contact())
        self.assertEqual(r["earlyAggression"],[])
        r=classify([[(5,"BombsiteB"),(8,"UpperTunnel")]]+[[]]*4,side="CT",event=contact(),omit=(7,))
        self.assertEqual(r["earlyAggression"],[])

    def test_missing_plant_stream_and_postplant_mid_are_not_opening_tactics(self):
        play=[short()]*3+[long()]*2
        self.assertEqual(classify(play,plant_coverage="unavailable")["confidence"],"partial")
        after=[[(21,"Middle")]]*5
        self.assertNotEqual(classify(after,planted=plant(sec=19))["primaryLabel"],"5 up Mid")
        self.assertEqual(classify(after,plant_coverage="unavailable")["primaryLabel"],"5 Ts observed in Mid")

    def test_ct_unverified_kill_coverage_is_not_precontact(self):
        r=classify(ct_routes(),side="CT",event={"coverage":{"damage":"observed","kill":"unknown"},
                                               "firstDamage":[{"tick":tick(16)}]})
        self.assertEqual(r["primaryLabel"],"2A - 1Mid - 2B")
        self.assertFalse(r["formationSnapshot"]["preContactVerified"])
        self.assertEqual(r["formationSnapshot"]["contactRelation"],"unknown")

    def test_ct_early_entry_proofs_survive_settled_formation_primary(self):
        r=classify(ct_routes(),side="CT",event=contact(),anchors={tick(9):f"tick-{tick(9)}"})
        self.assertEqual(r["primaryLabel"],"2A - 1Mid - 2B")
        self.assertEqual(r["earlyAggression"][0]["moment"],f"tick-{tick(9)}")
        self.assertEqual([x["moment"] for x in r["evidence"] if x["kind"]=="ct-entry"],[f"tick-{tick(9)}"])

    def test_late_convergence_is_a_factual_spread_not_an_intended_default(self):
        late_site=[(37,"UpperTunnel"),(40,"BombsiteB")]
        paths=[[(3,"LongA")]+late_site]*3+[[(3,"Middle")]+late_site]+[[(3,"LowerTunnel")]+late_site]
        r=classify(paths,planted=plant("B",41))
        self.assertEqual(r["primaryLabel"],"Spread → late B")
        self.assertEqual(r["confidence"],"observed")
        for gap in [(15,),(38,)]:
            rejected=classify(paths,planted=plant("B",41),omit=gap)
            self.assertNotEqual(rejected["primaryLabel"],"Spread → late B")

    def test_lane_fallback_never_calls_an_unseen_commit(self):
        r=classify([[(4,"LongA")]]*2+[[(8,"TopofMid")]]+[[]]*2)
        self.assertEqual(r["primaryLabel"],"Lane presence observed")
        self.assertEqual(r["laneCounts"],{"A_LONG":2,"MID":1})
        self.assertIsNone(r["targetSite"])
        self.assertEqual(r["confidence"],"partial")

    def test_no_route_data_preserves_unknown_and_exact_anchor_binding(self):
        r=classify([[(0,None)]]*5)
        self.assertEqual((r["confidence"],r["anchorTick"],r["routeCoverage"]["state"]),("unknown",None,"unknown"))
        r=classify([short()]*3+[long()]*2)
        self.assertIsNone(bind_tactics(r,{tick(19):f"tick-{tick(19)}"})["anchorMoment"])
        self.assertIsNone(bind_tactics(r,{tick(20):f"tick-{tick(19)}"})["anchorMoment"])
        self.assertEqual(bind_tactics(r,{tick(20):f"tick-{tick(20)}"})["anchorMoment"],f"tick-{tick(20)}")
        self.assertIsNone(r["anchorMoment"])

if __name__=="__main__":
    unittest.main()
