"""Synthetic local-outlines contract tests; no user-created geometry."""

from hashlib import sha256
import json
import tempfile
from pathlib import Path
import unittest

from bobby.scout_callouts import load_overlay


def location(name, vertices=None, low=None, high=None):
    if vertices is None:
        vertices = [(0, 0), (10, 0), (10, 10), (0, 10)]
    return {"kind": "location", "name": name,
            "vertices": [{"x": x, "y": y} for x, y in vertices],
            "minZ": low, "maxZ": high}


class TestScoutCallouts(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "fixture.json"

    def load(self, *outlines, map_name="de_dust2", **override):
        doc = {"schemaVersion": 2, "game": "cs2", "map": map_name,
               "coordinateSpace": "cs2-world", "outlines": list(outlines)}
        doc.update(override)
        self.path.write_text(json.dumps(doc), encoding="utf-8")
        return load_overlay(self.path)

    def test_native_disagreement_is_preserved_and_xy_only_is_not_volume(self):
        overlay = self.load(location("My local label"))
        result = overlay.classify(5, 5, 200, native="EnginePlace")
        self.assertEqual(result["native"], "EnginePlace")
        self.assertEqual(result["local_status"], "interior")
        self.assertEqual(result["local_candidates"], [
            {"name": "My local label", "outline_index": 0, "xy": "inside", "height": "unbounded"}
        ])
        self.assertFalse(result["vertical_verified"])
        self.assertEqual(overlay.metadata["height_coverage"], "none")
        self.assertEqual(overlay.metadata["schemaVersion"], 2)
        self.assertEqual(overlay.metadata["sha256"], sha256(self.path.read_bytes()).hexdigest())
        self.assertNotIn("My local label", repr(overlay))
        self.assertNotIn("vertices", overlay.metadata)

    def test_concave_inside_boundary_and_cutout_with_closed_ring(self):
        points = [(0, 0), (8, 0), (8, 2), (2, 2), (2, 8), (0, 8), (0, 0)]
        overlay = self.load(location("L", points))
        self.assertEqual(overlay.classify(1, 7)["local_status"], "interior")
        self.assertEqual(overlay.classify(7, 1)["local_status"], "interior")
        self.assertEqual(overlay.classify(5, 5)["local_status"], "outside")
        self.assertEqual(overlay.classify(2, 4)["local_status"], "boundary")
        self.assertEqual(overlay.classify(0, 8)["local_status"], "boundary")

    def test_overlapping_labeled_floor_volumes_remain_distinct(self):
        overlay = self.load(location("Lower", low=0, high=10),
                            location("Upper", low=20, high=30))
        unknown = overlay.classify(5, 5)
        self.assertEqual(unknown["local_status"], "overlap")
        self.assertEqual([c["height"] for c in unknown["local_candidates"]], ["unknown", "unknown"])
        self.assertFalse(unknown["vertical_verified"])
        upper = overlay.classify(5, 5, 25)
        self.assertTrue(upper["vertical_verified"])
        self.assertEqual(upper["local_candidates"][0]["name"], "Upper")
        self.assertEqual(overlay.classify(5, 5, 15)["local_status"], "outside")
        self.assertEqual(overlay.classify(5, 5, 10)["local_status"], "boundary")
        self.assertEqual(overlay.metadata["height_coverage"], "complete")

    def test_identical_names_no_dedup_and_no_tiebreak_from_native(self):
        overlay = self.load(location("Same"), location("Same"))
        result = overlay.classify(5, 5, native="Same")
        self.assertEqual(result["local_status"], "overlap")
        self.assertEqual([c["outline_index"] for c in result["local_candidates"]], [0, 1])
        self.assertFalse(result["vertical_verified"])

    def test_one_sided_height_and_invalid_query(self):
        overlay = self.load(location("Top", low=20))
        self.assertEqual(overlay.metadata["height_coverage"], "partial")
        self.assertEqual(overlay.classify(5, 5)["local_status"], "height_unknown")
        found = overlay.classify(5, 5, 200)
        self.assertEqual(found["local_candidates"][0]["height"], "one_sided")
        self.assertFalse(found["vertical_verified"])
        self.assertEqual(overlay.classify(5, 5, 0)["local_status"], "outside")
        invalid = overlay.classify(5, 5, float("inf"), native="Trusted?")
        self.assertEqual(invalid["native"], "Trusted?")
        self.assertEqual(invalid["local_status"], "invalid")
        self.assertEqual(overlay.classify(True, 5)["local_status"], "invalid")

    def test_exact_byte_fingerprint_and_wrong_map(self):
        first = self.load(location("One")).metadata["sha256"]
        self.path.write_bytes(self.path.read_bytes() + b"\n")
        self.assertNotEqual(first, load_overlay(self.path).metadata["sha256"])
        with self.assertRaisesRegex(ValueError, "does not match"):
            self.load(location("One"), map_name="de_nuke")
        self.assertEqual(load_overlay(self.path, expected_map="de_nuke").map_name, "de_nuke")

    def test_refuses_bad_schema_repeated_keys_nan_and_malformed_outline(self):
        with self.assertRaisesRegex(ValueError, "schemaVersion"):
            self.load(location("One"), schemaVersion=1)
        with self.assertRaisesRegex(ValueError, "intersects itself"):
            self.load(location("Bow tie", [(0, 0), (10, 10), (0, 10), (10, 0)]))
        with self.assertRaisesRegex(ValueError, "height bounds"):
            self.load(location("Inverted", low=100, high=10))
        with self.assertRaisesRegex(ValueError, "finite"):
            self.load(location("Not a number", [(0, 0), (1, 0), (float("nan"), 1)]))
        self.path.write_text('{"schemaVersion":2,"schemaVersion":2}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "unique keys"):
            load_overlay(self.path)

    def test_oversized_file_refused_without_parsing(self):
        self.path.write_bytes(b" " * (2 * 1024 * 1024 + 1))
        with self.assertRaisesRegex(ValueError, "limit"):
            load_overlay(self.path)


if __name__ == "__main__":
    unittest.main()
