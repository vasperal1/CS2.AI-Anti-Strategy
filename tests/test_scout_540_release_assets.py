"""Verify the Studio bundle as served, standalone, and archived."""
from contextlib import closing
from http.client import HTTPConnection
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Thread
import unittest
from zipfile import ZipFile

from bobby.scout_server import create_server


ROOT=Path(__file__).resolve().parents[1]


class StudioReleaseAssets(unittest.TestCase):
    def test_served_assets_use_exact_local_web_root(self):
        with create_server(web_dir=ROOT/"web") as server:
            thread=Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                for name,mime in (("studio.js","text/javascript"),("studio.css","text/css")):
                    with self.subTest(asset=name), closing(HTTPConnection(server.authority,timeout=5)) as conn:
                        conn.request("GET","/"+name)
                        response=conn.getresponse()
                        self.assertEqual(response.status,200)
                        self.assertEqual(response.getheader("Content-Type").split(";")[0],mime)
                        self.assertEqual(response.read(),(ROOT/"web"/name).read_bytes())
            finally:
                server.shutdown()
                thread.join(timeout=5)

    def test_standalone_inlines_studio_assets_in_order(self):
        with tempfile.TemporaryDirectory() as temp:
            result=Path(temp)/"preview.html"
            subprocess.run([sys.executable,str(ROOT/"web"/"build_preview.py"),str(result)],
                           check=True,capture_output=True)
            data=result.read_bytes()
        for name in ("studio.js","studio.css"):
            source=(ROOT/"web"/name).read_bytes()
            self.assertEqual(data.count(source.strip()),1)
            self.assertNotIn(('src="'+name+'"').encode(),data)
            self.assertNotIn(('href="'+name+'"').encode(),data)
        for first,second in (("tools.js","studio.js"),("studio.js","app.js")):
            self.assertLess(data.index((ROOT/"web"/first).read_bytes().strip()),
                            data.index((ROOT/"web"/second).read_bytes().strip()))
        self.assertEqual(data,(ROOT/"CS2.AI-Preview.html").read_bytes(),
                         "the release preview must match the current source")

    @unittest.skipUnless(os.environ.get("BOBBY_TEST_BATCH_RELEASE_ZIP"),"set exact Studio candidate ZIP")
    def test_archive_contains_only_release_assets_not_training_packs(self):
        with ZipFile(os.environ["BOBBY_TEST_BATCH_RELEASE_ZIP"]) as archive:
            names=set(archive.namelist())
            for name in ("web/studio.js","web/studio.css","src/bobby/scout_export_file.py"):
                self.assertEqual(archive.read("CS2.AI/"+name),(ROOT/name).read_bytes())
            self.assertEqual({name for name in names if name.endswith(".json")}, {
                "CS2.AI/fixtures/synthetic.csdm.json","CS2.AI/fixtures/synthetic_mirage.json",
                "CS2.AI/icons-manifest.json",
                *("CS2.AI/src/bobby/zones/"+name+".json"
                  for name in ("de_ancient","de_anubis","de_cache","de_dust2","de_mirage")),
            })
            self.assertFalse(any(".bobby-pack-" in name for name in names))
