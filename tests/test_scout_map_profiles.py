"""Synthetic checks for disabled overview candidates; never stores real demo data."""

from dataclasses import FrozenInstanceError
from decimal import localcontext
from math import nextafter
import unittest

from bobby.scout_map_profiles import WorldXYZ, candidate_profile, project_candidate


class ScoutMapProfileTests(unittest.TestCase):
    def test_profiles_are_pinned_candidates_not_map_geometry(self):
        expected = {
            "de_cache": (-2000, 3250, "5.5",
                         "ae6244833d3db66173b22b5f479ab4e21f593e673275514ad1fce601765feb50"),
            "de_anubis": (-2796, 3328, "5.22",
                          "efc7d90f751c69ed0f7c2bca97dda1ae0ce645bec4a2449108a31e60876d7ace"),
        }
        for map_name, verified_numeric_metadata in expected.items():
            with self.subTest(map=map_name):
                p = candidate_profile(map_name, "1.41.9.1")
                self.assertIs(p, candidate_profile(map_name, 14191))
                self.assertIs(p, candidate_profile(map_name, "14191"))
                self.assertEqual((p.origin_x, p.origin_y, p.world_units_per_pixel, p.overview_sha256),
                                 verified_numeric_metadata)
                self.assertTrue(p.candidate_only)
                self.assertEqual(p.reference_pixels, 1024)
                self.assertIn("/resource/overviews/" + map_name + ".txt", p.overview_url)
                self.assertIn("game/csgo/steam.inf", p.patch_url)
                self.assertIn("manifest_2347770.txt", p.reference_depot_url)
                self.assertIn("not verified", p.scope)
                with self.assertRaises(FrozenInstanceError):
                    p.origin_x = 0

    def test_unknown_or_legacy_patch_uses_same_xy_and_keeps_xyz(self):
        source = WorldXYZ(-152.25, 123.125, -911.5)
        checked = project_candidate("de_cache", "14191", *source)
        for patch in (None, 14192, "1.42.0.2", "2000931", "not known", 14191.0, True, "14191 "):
            with self.subTest(patch=patch):
                result = project_candidate("de_cache", patch, *source)
                self.assertEqual(result, checked)
                self.assertIsNone(candidate_profile("de_cache", patch))
        for map_name in ("de_nuke", "de_dust2", "de_cache_csgo", "Cache", ""):
            with self.subTest(map=map_name):
                result = project_candidate(map_name, "14191", *source)
                self.assertEqual(result.status, "no_profile")
                self.assertEqual(result.world, source)
                self.assertIsNone(result.normalized_xy)

    def test_corners_orientation_and_native_z(self):
        cases = [
            ("de_cache", [(-2000, 3250, (0.0, 0.0)),
                          (3632, -2382, (1.0, 1.0)),
                          (-592, -974, (0.25, 0.75))]),
            ("de_anubis", [(-2796, 3328, (0.0, 0.0)),
                           (2549.28, -2017.28, (1.0, 1.0)),
                           (-1459.68, -680.96, (0.25, 0.75))]),
        ]
        for map_name, points in cases:
            for x, y, expected in points:
                with self.subTest(map=map_name, x=x, y=y):
                    result = project_candidate(map_name, 14191, x, y, -552.09375)
                    self.assertEqual(result.status, "candidate_projected")
                    self.assertEqual(result.normalized_xy, expected)
                    self.assertEqual(result.world, WorldXYZ(x, y, -552.09375))

    def test_just_outside_is_never_clamped(self):
        cases = [
            ("de_cache", nextafter(-2000.0, float("-inf")), 3250),
            ("de_cache", 3632, nextafter(-2382.0, float("-inf"))),
            ("de_anubis", nextafter(2549.28, float("inf")), 3328),
            ("de_anubis", -2796, nextafter(3328.0, float("inf"))),
        ]
        for map_name, x, y in cases:
            with self.subTest(map=map_name, x=x, y=y):
                result = project_candidate(map_name, "14191", x, y, 12.875)
                self.assertEqual(result.status, "outside_overview")
                self.assertEqual(result.world, WorldXYZ(x, y, 12.875))
                self.assertIsNone(result.normalized_xy)
                self.assertTrue(result.profile.candidate_only)

    def test_unusable_xy_fails_closed_and_decimal_context_is_local(self):
        for xyz in ((float("nan"), 0, 0), (0, float("inf"), 0),
                    (True, 0, 0), (0, "1", 0), (None, 0, 0), (10**3000, 0, 0)):
            result = project_candidate("de_anubis", "14191", *xyz)
            self.assertEqual(result.status, "invalid_world")
            self.assertIsNone(result.world)
            self.assertIsNone(result.normalized_xy)
        for height in (float("-inf"), None):
            position = project_candidate("de_anubis", None, 0, 0, height)
            self.assertEqual(position.status, "candidate_projected")
            self.assertEqual(position.world, WorldXYZ(0, 0, None))
        with localcontext() as stale_context:
            stale_context.prec = 3
            self.assertEqual(project_candidate("de_anubis", 14191, -1459.68, -680.96, 0).normalized_xy,
                             (0.25, 0.75))


if __name__ == "__main__":
    unittest.main()
