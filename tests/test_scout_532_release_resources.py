"""Guard the exact shared zone resources in source, desktop and Python releases."""
from importlib.resources import files
from pathlib import Path
import json
import os
import re
import runpy
import unittest
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
ZONE_FILES = {
    "de_ancient.json", "de_anubis.json", "de_cache.json",
    "de_dust2.json", "de_mirage.json",
}
EXPECTED_TERMS = (
    "fast_execute dry_contact split default fake_conditioning lurk late_rotate "
    "eco_rush post_plant_onsite post_plant_offsite settled_formation early_aggression "
    "info_push over_rotation standard_rotation retake save"
).split()


def zone_payloads():
    zone_dir = files("bobby").joinpath("zones")
    return {name: zone_dir.joinpath(name).read_bytes() for name in ZONE_FILES}


class SharedCoreReleaseResources(unittest.TestCase):
    def test_source_packager_allows_only_the_five_zone_json_assets(self):
        script = runpy.run_path(str(ROOT / "scripts" / "build-release.py"))
        names = {p.relative_to(ROOT).as_posix() for p in script["collect"](include_candidate_maps=True)}
        expected = {"src/bobby/zones/" + name for name in ZONE_FILES}
        self.assertEqual(set(script["ZONE_CONFIGS"]), expected)
        self.assertEqual({name for name in names if name.endswith(".json")}, expected | {
            "fixtures/synthetic.csdm.json", "fixtures/synthetic_mirage.json", "icons-manifest.json",
            "launcher/icon-resource.json", "rubrics/training_pack_v2_codebook.json",
            "src/bobby/rubrics/training_pack_v2_codebook.json",
        })
        for payload in zone_payloads().values():
            self.assertIsInstance(json.loads(payload), dict)

    def test_canonical_training_rubric_matches_runtime_and_archive(self):
        from bobby.training_pack_revision import rubric_provenance
        from hashlib import sha256
        name = "rubrics/training_pack_v2_codebook.json"
        runt = "src/bobby/" + name
        canonical = (ROOT / name).read_bytes()
        self.assertEqual((ROOT / runt).read_bytes(), canonical)
        self.assertEqual(rubric_provenance(), {"rubric": name, "rubric_sha256": sha256(canonical).hexdigest()})
        if path := os.environ.get("BOBBY_TEST_BATCH_RELEASE_ZIP"):
            with ZipFile(path) as archive:
                self.assertEqual(archive.read("CS2.AI/" + name), canonical)
                self.assertEqual(archive.read("CS2.AI/" + runt), canonical)

    def test_version_copy_is_current_in_both_renderers_without_masking_offline_mode(self):
        live = (ROOT / "web" / "app.js").read_bytes()
        offline = (ROOT / "CS2.AI-Preview.html").read_bytes()
        tag = (
            b'result.code === "edition-confirmed" ? "5.5.8 Desktop Preview" :\n'
            b'      result.code === "offline-html" ? "Offline preview" :'
        )
        for content in (live, offline):
            self.assertEqual(content.count(tag), 1)

    def test_codebook_has_the_exact_future_vocabulary(self):
        codebook = (ROOT / "docs" / "tactical-codebook.md").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"^\| `([a-z_]+)` \|", codebook, re.M), EXPECTED_TERMS)
        self.assertIn("tactical-codebook-v1", codebook)
        self.assertIn("not a list of new", codebook)

    @unittest.skipUnless(os.environ.get("BOBBY_TEST_BATCH_RELEASE_ZIP"), "set exact desktop candidate ZIP")
    def test_desktop_archive_has_only_exact_zone_data(self):
        with ZipFile(os.environ["BOBBY_TEST_BATCH_RELEASE_ZIP"]) as archive:
            prefix = "CS2.AI/src/bobby/zones/"
            self.assertEqual({name for name in archive.namelist() if name.startswith(prefix)},
                             {prefix + name for name in ZONE_FILES})
            for name, payload in zone_payloads().items():
                self.assertEqual(archive.read(prefix + name), payload)
            self.assertIn("CS2.AI/docs/tactical-codebook.md", archive.namelist())

    @unittest.skipUnless(os.environ.get("BOBBY_TEST_ZONE_WHEEL"), "set exact Python test wheel")
    def test_python_wheel_has_only_exact_zone_data(self):
        with ZipFile(os.environ["BOBBY_TEST_ZONE_WHEEL"]) as archive:
            prefix = "bobby/zones/"
            self.assertEqual({name for name in archive.namelist() if name.startswith(prefix)},
                             {prefix + name for name in ZONE_FILES})
            for name, payload in zone_payloads().items():
                self.assertEqual(archive.read(prefix + name), payload)
