"""Map overview evidence does not depend on build or an available floor value."""
import unittest

from bobby.scout_extract import _point_evidence, _projection_source, _reserve_ct_settle_tick


MAPS = {
    "de_dust2": "14199", "de_mirage": "14201", "de_ancient": "14189",
    "de_anubis": "14191", "de_cache": "14191",
}


class OverviewAndCtPinTests(unittest.TestCase):
    def test_all_five_maps_have_two_distinct_provenance_levels_same_affine(self):
        for name, build in MAPS.items():
            with self.subTest(map=name):
                source = _projection_source(name, build)
                self.assertEqual(source["projectionAlignment"], "reviewed")
                cfg = source["projectionConfig"]
                span = cfg["scale"] * cfg["referencePixels"]
                props = {"X": cfg["originX"] + span * .25, "Y": cfg["originY"] - span * .75}
                for patch in (build, "14192", "14196", None):
                    pos = _point_evidence(props, name, patch)
                    self.assertEqual((pos["x"], pos["y"]), (25, 75))
                    self.assertIsNone(pos["world"]["z"])
                    candidate = _projection_source(name, patch)
                    self.assertEqual(candidate["projectionConfig"], cfg)
                    self.assertEqual(candidate["projectionAlignment"], "reviewed" if patch == build else "unverified")
                for invalid in (float("nan"), float("inf"), 10**1000, "0", None, True):
                    self.assertIsNone(_point_evidence({**props, "X": invalid}, name, None))
                outside = _point_evidence({**props, "Y": cfg["originY"] + 1}, name, build, keep_native=True)
                self.assertIsNone(outside["x"])
                self.assertIsNone(outside["y"])
        self.assertIsNone(_projection_source("de_nuke", "14199")["projection"])
        self.assertIsNone(_point_evidence({"X": 0, "Y": 0, "Z": 0}, "de_nuke", None))

    def test_optional_ct_tick_never_evicts_or_overflows_existing_evidence(self):
        old = {100, 115, 130}
        self.assertFalse(_reserve_ct_settle_tick(111, old, 3))
        self.assertFalse(_reserve_ct_settle_tick(115, old, 4))
        self.assertFalse(_reserve_ct_settle_tick(True, old, 4))
        self.assertFalse(_reserve_ct_settle_tick(None, old, 4))
        self.assertEqual(old, {100, 115, 130})
        self.assertTrue(_reserve_ct_settle_tick(111, old, 4))
        self.assertEqual(old, {100, 111, 115, 130})
        self.assertFalse(_reserve_ct_settle_tick(112, old, 4))


if __name__ == "__main__":
    unittest.main()
