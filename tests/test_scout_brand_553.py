"""Pinned brand assets work from the loopback server and the portable preview."""
from base64 import b64encode
from pathlib import Path
import runpy
import os
from zipfile import ZipFile
import urllib.error
import urllib.request
import unittest

from bobby.scout_server import BRAND_ASSETS
from test_scout_batch_http import InjectedServer

ROOT = Path(__file__).resolve().parents[1]


class Brand553(unittest.TestCase):
    def test_all_official_assets_serve_as_images_and_respect_allowlist(self):
        app = InjectedServer(lambda *_: self.fail("Fetching icons must never invoke the analyzer"))
        self.addCleanup(app.stop)
        for route, (rel, size, _, mime) in BRAND_ASSETS.items():
            with self.subTest(route=route), urllib.request.urlopen(app.origin + route, timeout=3) as response:
                payload = (ROOT / "web" / rel).read_bytes()
                self.assertEqual(response.headers.get_content_type(), mime)
                self.assertEqual(len(payload), size)
                self.assertEqual(response.read(), payload)
        with urllib.request.urlopen(app.origin + "/favicon.ico", timeout=3) as response:
            self.assertEqual(response.read(), (ROOT / "web/assets/brand/favicon.ico").read_bytes())
        with self.assertRaises(urllib.error.HTTPError) as rejected:
            urllib.request.urlopen(app.origin + "/assets/brand/not-bundled.png", timeout=3)
        self.assertEqual(rejected.exception.code, 404)

    def test_standalone_inlines_every_brand_asset_without_external_requests(self):
        served = (ROOT / "web/index.html").read_text(encoding="utf-8")
        offline = (ROOT / "CS2.AI-Preview.html").read_text(encoding="utf-8")
        for _, (rel, _, _, mime) in BRAND_ASSETS.items():
            with self.subTest(rel=rel):
                data = b64encode((ROOT / "web" / rel).read_bytes()).decode("ascii")
                self.assertIn(rel, served)
                self.assertNotIn(rel, offline)
                self.assertIn(f"data:{mime};base64,{data}", offline)
        for html in served, offline:
            self.assertIn('class="brand-mark"', html)
            self.assertIn('rel="apple-touch-icon"', html)


    @unittest.skipUnless(os.environ.get("BOBBY_TEST_BATCH_RELEASE_ZIP"), "set exact desktop candidate ZIP")
    def test_windows_pe_contains_original_icon_frames(self):
        script = runpy.run_path(str(ROOT / "scripts" / "build-release.py"))
        with ZipFile(os.environ["BOBBY_TEST_BATCH_RELEASE_ZIP"]) as archive:
            prefix = "CS2.AI/"
            exe = archive.read(prefix + "Start CS2.AI.exe")
            ico = archive.read(prefix + "launcher/cs2ai-dark-badge.ico")
            script["verify_windows_brand"](exe, ico)
            altered = ico[:-1] + bytes([ico[-1] ^ 0xFF])
            with self.assertRaisesRegex(ValueError, "original icon frames"):
                script["verify_windows_brand"](exe, altered)
            for path in script["BRAND_PINS"]:
                self.assertEqual(archive.read(prefix + path), (ROOT / path).read_bytes())
