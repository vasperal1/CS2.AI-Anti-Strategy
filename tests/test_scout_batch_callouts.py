"""Independent named callout/overlay evidence at one synthetic native sample."""

import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from bobby.scout_callouts import load_overlay
from bobby.scout_extract import _positions


def outline(name, lo, hi):
    return {"kind": "location", "name": name, "minZ": lo, "maxZ": hi,
            "vertices": [{"x": x, "y": y} for x, y in ((0, 0), (10, 0), (10, 10), (0, 10))]}


class BatchCalloutTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "synthetic.callouts.json"
        self.data = {
            "schemaVersion": 2, "game": "cs2", "map": "de_dust2", "coordinateSpace": "cs2-world",
            "outlines": [outline("Custom lower", -5, 3), outline("Custom overlap", 1, 6)],
        }
        self.path.write_text(json.dumps(self.data), encoding="utf-8")

    def test_contradiction_does_not_rename_native_or_discard_world_position(self):
        overlay = load_overlay(self.path)
        actor = {"id": "synthetic-actor", "side": "CT", "label": "Fictional CT"}
        sample = {"is_alive": True, "team_num": 3, "X": 5, "Y": 5, "Z": 2, "last_place_name": "MidDoors"}
        result, = _positions([actor], {actor["id"]: sample}, overlay)
        self.assertEqual(result["world"], {"x": 5, "y": 5, "z": 2})
        self.assertEqual(result["nativeCallout"], "MidDoors")
        self.assertEqual(result["callout"], "Mid Doors")
        evidence = result["calloutEvidence"]
        self.assertEqual(evidence["native"], "MidDoors")
        self.assertEqual(evidence["local_status"], "overlap")
        self.assertFalse(evidence["vertical_verified"])
        self.assertEqual([item["name"] for item in evidence["local_candidates"]],
                         ["Custom lower", "Custom overlap"])
        self.assertEqual(overlay.metadata["sha256"], hashlib.sha256(self.path.read_bytes()).hexdigest())
        self.assertNotIn(str(self.path), json.dumps(overlay.metadata))

    def test_missing_z_boundary_and_outside_are_not_matches(self):
        overlay = load_overlay(self.path)
        self.assertEqual(overlay.classify(0, 0, -2)["local_status"], "boundary")
        self.assertEqual(overlay.classify(12, 12, 2, native="Native label")["local_status"], "outside")
        self.assertFalse(overlay.classify(5, 5)["vertical_verified"])
        self.assertTrue(overlay.classify(5, 5, -2)["vertical_verified"])
        self.assertEqual(overlay.classify(5, 5, 9)["local_candidates"], [])
