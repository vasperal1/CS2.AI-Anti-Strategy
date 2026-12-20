"""Audit the lookup contexts without changing legacy 5.3.1 tactical semantics."""
import unittest

from bobby.scout_core import find_commitment_tick
from bobby.scout_zones import approach_site, get_zone, has_zone_timings, lane_table, settled_bucket


class ScoutZoneTests(unittest.TestCase):
    def test_t_approach_is_not_ct_settled_allocation(self):
        t=get_zone("de_mirage","Connector")
        ct=get_zone("de_mirage","Connector",context="ct_settled")
        self.assertEqual(t,{"macro_lane":"MID","sub_zone":"MID","is_site":False,
                            "source":"native_callout","zone_version":"mirage-v1"})
        self.assertEqual(t,ct)
        # An existing deterministic route may approach A from Connector
        # after crossing into the site. Connector alone is not such proof.
        self.assertIsNone(approach_site("de_mirage","Connector"))
        self.assertIsNone(approach_site("de_mirage","Catwalk"))
        self.assertEqual(get_zone("de_mirage","Catwalk",context="ct_settled")["macro_lane"],"MID")
        self.assertEqual(get_zone("de_mirage","Ticket")["source"],"unknown")
        self.assertEqual(settled_bucket("de_mirage","Ticket"),"A")
        self.assertEqual(settled_bucket("de_mirage","Truck"),"B")

    def test_verified_zone_availability_excludes_empty_starter_tables(self):
        for map_name in ("de_ancient","de_dust2","de_mirage"):
            with self.subTest(map_name=map_name):
                self.assertTrue(has_zone_timings(map_name))
        for map_name in ("de_cache","de_anubis","de_unreviewed",None,[]):
            with self.subTest(map_name=map_name):
                self.assertFalse(has_zone_timings(map_name))

    def test_mirage_connector_lip_staging_is_not_a_site_entry(self):
        # Both points are rounded positions from the audited R1 +10s sample.
        # CS2 reports different native labels here. Without reviewed geometry
        # the mapping must preserve, not interpolate between, those labels.
        connector_xyz=(-738.2,-1172.3,-168.0)
        site_label_xyz=(-729.1,-1316.1,-168.0)
        for scope in ("t_approach","ct_settled"):
            with self.subTest(scope=scope):
                connector=get_zone("de_mirage","Connector",connector_xyz,context=scope)
                site_label=get_zone("de_mirage","BombsiteA",site_label_xyz,context=scope)
                self.assertEqual((connector["macro_lane"],connector["is_site"]),("MID",False))
                self.assertEqual((site_label["macro_lane"],site_label["is_site"]),("A",True))
        # Model a three-player T pack staged in Connector beside one A player.
        # It cannot satisfy pack entry until the pack has real A labels.
        def actor(player,label,xyz):
            return [player,True,True,2,True,label,*xyz]
        round_evidence={"map_name":"de_mirage","native":{
            "schemaVersion":2,"tickClock":"demo",
            "window":{"freezeEndTick":4280,"roundEndTick":6906}},
            "frames":[[4920,[actor(player,"Connector",connector_xyz)
                              for player in ("p1","p2","p3")]
                       +[actor("p4","BombsiteA",site_label_xyz)]]]}
        self.assertIsNone(find_commitment_tick(round_evidence,"de_mirage")["tick"])
        round_evidence["frames"].append([4936,[actor(player,"BombsiteA",site_label_xyz)
                                               for player in ("p1","p2","p3")]])
        entry=find_commitment_tick(round_evidence,"de_mirage")
        self.assertEqual((entry["tick"],entry["site"],entry["basis"]),(4936,"A","pack_entry"))

    def test_candidate_site_distinct_from_label_subzone_and_true_occupancy(self):
        for native, site, sub in [("SideHall","A","A_DONUT"),("MainHall","A","A_MAIN"),
                                   ("Ramp","B","B_RAMP"),("SideEntrance","B","B_CAVE"),
                                   ("Alley","B","B_ALLEY")]:
            with self.subTest(native=native):
                zone=get_zone("de_ancient",native)
                self.assertEqual((zone["macro_lane"],zone["sub_zone"],zone["is_site"]),(site,sub,False))
                self.assertEqual(approach_site("de_ancient",native),site)
        for map_name in ("de_dust2","de_mirage","de_ancient"):
            for site in ("A","B"):
                label="Bombsite"+site
                self.assertTrue(get_zone(map_name,label)["is_site"])
                self.assertEqual(approach_site(map_name,label),site)
        self.assertEqual(get_zone("de_dust2","Goose")["sub_zone"],"A_SITE")
        self.assertFalse(get_zone("de_dust2","Goose")["is_site"])
        self.assertEqual(approach_site("de_dust2","UpperTunnel"),"B")
        self.assertIsNone(approach_site("de_dust2","OutsideTunnel"))

    def test_cross_map_and_unknown_lookups_fail_closed(self):
        self.assertEqual(settled_bucket("de_ancient","House"),"MID")
        self.assertIsNone(settled_bucket("de_mirage","House"))
        self.assertEqual(lane_table("de_dust2")["Catwalk"],"A_SHORT")
        self.assertEqual(lane_table("de_mirage")["Catwalk"],"MID")
        for native in ("RampFake","ramp","Tunnel","Barracks","Outer","Outside",None,{}):
            with self.subTest(native=native):
                q=get_zone("de_ancient",native,xyz=(-1400,800,100))
                self.assertEqual(q,{"macro_lane":None,"sub_zone":None,"is_site":False,
                                    "source":"unknown","zone_version":"ancient-v1"})
        for m in ("de_anubis","de_cache"):
            self.assertEqual(lane_table(m),{})
            self.assertTrue(get_zone(m,"BombsiteA")["zone_version"])
            self.assertFalse(get_zone(m,"BombsiteA")["is_site"])
            self.assertIsNone(approach_site(m,"BombsiteA"))
        self.assertIsNone(get_zone("de_unreviewed","BombsiteA")["zone_version"])
        self.assertEqual(get_zone("de_mirage","BombsiteA",context="unknown")["source"],"unknown")

    def test_no_map_spawn_or_arbitrary_position_prevents_guess(self):
        spawn=get_zone("de_mirage","CTSpawn",xyz=(12,3,4),context="ct_settled")
        self.assertEqual(spawn["macro_lane"],"CT_SPAWN")
        self.assertIsNone(settled_bucket("de_mirage","CTSpawn"))
        self.assertIsNone(approach_site("de_mirage","CTSpawn"))
        a=get_zone("de_mirage","TSpawn")
        a["sub_zone"]="modified copy"
        self.assertEqual(get_zone("de_mirage","TSpawn")["sub_zone"],"T_SPAWN")
        with self.assertRaises(TypeError):
            lane_table("de_mirage")["CTSpawn"]="A"
