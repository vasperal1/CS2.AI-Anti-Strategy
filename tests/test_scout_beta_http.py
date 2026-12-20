"""Contract tests for the loopback Scout beta.

Normal suite: transport and rejected-input tests, no parser installation.
Opt-in: BOBBY_TEST_DEMO points at an uncompressed CS2 demo kept outside the repo.
Use the local beta's parser environment for that run. Do not commit the input,
HTTP response or browser screenshots from a private recording. Optional
BOBBY_TEST_FREEZE_TICK is an independently checked native tick for that demo.
Set BOBBY_TEST_DEMO_ZST to a compressed copy of the same recording to verify
both input formats yield identical recording identity and evidence.
Optional browser run: BOBBY_TEST_CHROMIUM points to Chromium and requires
Playwright in this Python. Set BOBBY_TEST_SERVER_PYTHON if the local native
parser is installed in a different Python environment.
"""

from contextlib import closing
import hashlib
import http.client
import json
import os
from pathlib import Path
from queue import Empty, Queue
import re
import subprocess
import sys
from threading import Thread
import unittest
from urllib.parse import quote

from bobby.scout_server import DEMO_MAGIC, create_server
from radar_browser_checks import radar_blob


ROOT = Path(__file__).resolve().parents[1]
REAL_DEMO = os.environ.get("BOBBY_TEST_DEMO")
CHROMIUM = os.environ.get("BOBBY_TEST_CHROMIUM")


class BetaServerFixture:
    @classmethod
    def setUpClass(cls):
        output = Queue()
        cls.server = subprocess.Popen(
            [os.environ.get("BOBBY_TEST_SERVER_PYTHON") or sys.executable,
             "-u", "-m", "bobby.scout_server", "--port", "0", "--web-dir", "web"],
            cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
        )
        cls.addClassCleanup(cls._stop_server)

        def read_output():
            for line in cls.server.stdout:
                if re.search(r"http://127\.0\.0\.1:[1-9]\d*", line):
                    output.put(line)
                    break
            else:
                output.put("")

        reader = Thread(target=read_output, daemon=True)
        reader.start()
        try:
            line = output.get(timeout=15)
        except Empty as exc:
            raise AssertionError("Scout did not announce a loopback address within 15s") from exc
        reader.join(timeout=1)
        found = re.search(r"http://127\.0\.0\.1:([1-9]\d*)", line)
        if not found:
            raise AssertionError("Scout exited before announcing a loopback address")
        cls.port = int(found.group(1))
        cls.origin = f"http://127.0.0.1:{cls.port}"

        # Drain request logs to avoid filling the child's pipe. Private labels
        # and parsed responses are deliberately not printed by this test.
        def drain():
            for _ in cls.server.stdout:
                pass
        Thread(target=drain, daemon=True).start()

    @classmethod
    def _stop_server(cls):
        if cls.server.poll() is None:
            cls.server.terminate()
            try:
                cls.server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                cls.server.kill()
                cls.server.wait(timeout=5)
        cls.server.stdout.close()


class BetaHttpTests(BetaServerFixture, unittest.TestCase):
    def request(self, method, route, body=None, headers=None):
        with closing(http.client.HTTPConnection("127.0.0.1", self.port, timeout=180)) as conn:
            conn.request(method, route, body=body, headers=headers or {})
            with conn.getresponse() as resp:
                return resp.status, resp.getheader("Content-Type", ""), resp.read()

    def submit(self, body, *, source="synthetic.dem", team=None, extra=None, omit_origin=False):
        headers = {
            "Content-Type": "application/octet-stream",
            "X-Bobby-Demo-Name": quote(source, safe=""),
        }
        if not omit_origin:
            headers["Origin"] = self.origin
        if team is not None:
            headers["X-Bobby-Team"] = quote(team, safe="")
        headers.update(extra or {})
        return self.request("POST", "/api/scout", body, headers)

    def assertRejected(self, response):
        status, media, body = response
        self.assertIn(status, range(400, 500), f"Expected client error; got HTTP {status}")
        self.assertIn("application/json", media)
        data = json.loads(body)
        self.assertTrue(isinstance(data.get("error"), str) and data["error"].strip())
        self.assertNotIn("rounds", data)
        self.assertNotIn("Traceback", data["error"])

    def test_loopback_health_and_static_preview(self):
        status, media, body = self.request("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertIn("application/json", media)
        self.assertIsInstance(json.loads(body), dict)
        status, media, body = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", media)
        self.assertIn(b'id="scout-button"', body)

    def test_rejects_cross_origin_requests(self):
        for origin in ("https://outside.invalid", "null", self.origin.replace("127.0.0.1", "localhost")):
            with self.subTest(origin=origin):
                response = self.submit(b"not demo bytes", extra={"Origin": origin})
                self.assertRejected(response)
                self.assertEqual(response[0], 403)
        response = self.submit(b"not demo bytes", omit_origin=True)
        self.assertRejected(response)
        self.assertEqual(response[0], 403)

    def test_invalid_input_never_returned_as_scout_result(self):
        for body, name in [
            (b"", "empty.dem"),
            (b"not a demo\n", "invalid.dem"),
            (b"not a demo\n", "extension.txt"),
            (b"not a compressed demo\n", "bad.dem.zst"),
        ]:
            with self.subTest(case=name):
                self.assertRejected(self.submit(body, source=name))
        response = self.submit(b"multipart is not .dem data", extra={"Content-Type": "multipart/form-data"})
        self.assertRejected(response)
        self.assertEqual(self.request("GET", "/api/health")[0], 200)

    def test_injected_analyzer_receives_only_temporary_bytes(self):
        # Deliberately not a real demo. A synthetic callback verifies the server
        # contract independently of the optional native parser or recordings.
        streams = Queue()
        sample = DEMO_MAGIC + b"fictional fixture"

        def analyzer(path, team):
            streams.put((path, path.read_bytes(), team))
            return {"map": "Synthetic", "round": 1, "moments": []}

        with create_server(web_dir=ROOT / "web", analyzer=analyzer) as server:
            thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.03}, daemon=True)
            thread.start()
            try:
                with closing(http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)) as conn:
                    conn.request("POST", "/api/scout", body=sample, headers={
                        "Origin": f"http://{server.authority}",
                        "Content-Type": "application/octet-stream",
                        "X-Bobby-Demo-Name": quote("Replay #1.dem", safe=""),
                        "X-Bobby-Team": quote("Team β", safe=""),
                    })
                    with conn.getresponse() as resp:
                        self.assertEqual(resp.status, 200)
                        result = json.loads(resp.read())
            finally:
                server.shutdown()
                thread.join(timeout=5)
        temp_path, received, team = streams.get_nowait()
        self.assertEqual(received, sample)
        self.assertEqual(team, "Team β")
        self.assertFalse(temp_path.exists(), "Staged demo bytes were not removed")
        self.assertEqual(result["sourceName"], "Replay #1.dem")
        self.assertEqual(result["demoSha256"], hashlib.sha256(sample).hexdigest())
        self.assertEqual(len(result["rounds"]), 1)
        self.assertNotIn(str(temp_path), json.dumps(result))

    @unittest.skipUnless(REAL_DEMO, "set BOBBY_TEST_DEMO to opt in to a private local recording")
    def test_actual_demo_returns_real_evidence_not_the_sample(self):
        path = Path(REAL_DEMO)
        self.assertTrue(path.is_file(), "The opted-in recording cannot be read")
        digest = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1024*1024), b""):
                digest.update(chunk)
        with path.open("rb") as f:
            real = self.submit(f, source="local-test.dem", team=os.environ.get("BOBBY_TEST_TEAM"),
                               extra={"Content-Length": str(path.stat().st_size)})
        status, media, body = real
        self.assertEqual(status, 200, f"Private demo submission did not succeed (HTTP {status})")
        self.assertIn("application/json", media)
        result = json.loads(body)
        self.assertEqual(result["demoSha256"], digest.hexdigest())
        self.assertEqual(result["sourceName"], "local-test.dem")
        self.assertTrue(isinstance(result.get("map"), str) and result["map"])
        self.assertIn(len(result["rounds"]), (1, 2))
        self.assertEqual([item["round"] for item in result["rounds"]],
                         [1, 13][:len(result["rounds"])])
        rnd = result["rounds"][0]
        self.assertEqual(rnd["round"], 1)
        source = rnd["source"]
        self.assertEqual(source["demoSha256"], digest.hexdigest())
        self.assertEqual(source["tickClock"], "demo")
        self.assertIn(source["tickRate"], (64, 128))
        self.assertLessEqual(source["liveMatchStartTick"], source["freezeEndTick"])
        self.assertLessEqual(source["freezeEndTick"], source["firstPistolFireTick"])
        self.assertLessEqual(source["firstPistolFireTick"], source["roundEndTick"])
        self.assertTrue(all(k["roundEndTick"] < source["liveMatchStartTick"]
                            for k in source["preMatchKnifeWindows"]))
        self.assertTrue(rnd["moments"], "No real evidence moments were delivered")
        self.assertTrue(all(type(m.get("tick")) is int for m in rnd["moments"]))
        self.assertTrue(all(not str(m["id"]).startswith("m1-") for m in rnd["moments"]),
                        "The response accidentally reused the bundled sample")
        self.assertEqual(len({m["id"] for m in rnd["moments"]}), len(rnd["moments"]))
        moments_by_id = {m["id"]: m["tick"] for m in rnd["moments"]}
        self.assertEqual(min(moments_by_id.values()), source["freezeEndTick"])
        self.assertEqual(max(moments_by_id.values()), source["roundEndTick"])
        if expected := os.environ.get("BOBBY_TEST_FREEZE_TICK"):
            self.assertEqual(min(m["tick"] for m in rnd["moments"]), int(expected),
                             "The earliest evidence isn't the independently checked pistol freeze")
        for item in rnd["utility"]:
            self.assertIn(item.get("moment"), set(moments_by_id) | {None})
            for stage in ("bought", "carried", "thrown"):
                self.assertIn(stage, item)
                self.assertTrue(item[stage] is None or type(item[stage]) is bool)
            if item["thrown"] is True:
                self.assertEqual(moments_by_id[item["moment"]], item["throwTick"])

        if compressed := os.environ.get("BOBBY_TEST_DEMO_ZST"):
            compressed_path = Path(compressed)
            with compressed_path.open("rb") as f:
                status, media, body = self.submit(
                    f, source="local-test.dem.zst", team=os.environ.get("BOBBY_TEST_TEAM"),
                    extra={"Content-Length": str(compressed_path.stat().st_size)},
                )
            self.assertEqual(status, 200, f"Compressed demo did not succeed (HTTP {status})")
            self.assertIn("application/json", media)
            packed = json.loads(body)
            self.assertEqual(packed.pop("sourceName"), "local-test.dem.zst")
            result.pop("sourceName")
            # The dual-pistol API also preserves the source filename in the
            # recording envelope; keep it out of decoded-evidence parity.
            self.assertEqual(packed["recording"].pop("sourceName"), "local-test.dem.zst")
            self.assertEqual(result["recording"].pop("sourceName"), "local-test.dem")
            self.assertTrue(packed == result, "Compressed input changed decoded evidence")


class AppBlobOriginTests(unittest.TestCase):
    def test_only_get_of_uuid_scoped_to_the_exact_app_origin_counts_as_local(self):
        origin = "http://127.0.0.1:17402/"
        uuid = "8a020154-54a0-4f77-90cb-f64711e455b6"
        self.assertTrue(radar_blob("GET", "blob:" + origin + uuid, origin))
        self.assertFalse(radar_blob("POST", "blob:" + origin + uuid, origin))
        self.assertFalse(radar_blob("GET", "blob:" + origin + "not-a-uuid", origin))
        for inner in ("http://127.0.0.1:17403/", "http://localhost:17402/",
                      "http://other.invalid:17402/", "https://127.0.0.1:17402/"):
            with self.subTest(inner=inner):
                self.assertFalse(radar_blob("GET", "blob:" + inner + uuid, origin))


@unittest.skipUnless(CHROMIUM, "set BOBBY_TEST_CHROMIUM to opt in to browser integration")
class BetaBrowserTests(BetaServerFixture, unittest.TestCase):
    def setUp(self):
        from playwright.sync_api import expect, sync_playwright

        self.expect = expect
        driver = sync_playwright().start()
        self.addCleanup(driver.stop)
        browser = driver.chromium.launch(executable_path=CHROMIUM,
                                         args=["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
        self.addCleanup(browser.close)
        self.page = browser.new_page()
        self.external = []
        self.posted = []
        self.errors = []
        self.page.on("pageerror", lambda exc: self.errors.append(type(exc).__name__))

        def observe(request):
            url = request.url
            if not (url.startswith(self.origin + "/") or radar_blob(request.method, url, self.origin + "/")):
                self.external.append(url.split("://", 1)[0])
            elif url == self.origin + "/api/scout" and request.method == "POST":
                self.posted.append(url)

        # Observe but do not intercept browser uploads: routing can rebuffer a
        # large File or alter its native Content-Length behavior.
        self.page.on("request", observe)
        self.page.add_init_script("window.__BOBBY_TEST_FIXTURES__ = true")
        self.page.goto(self.origin + "/")
        self.expect(self.page.locator("#parser-status")).to_have_text("Local parser ready")

    def tearDown(self):
        self.assertEqual(self.errors, [])
        self.assertEqual(self.external, [], "Beta attempted a request outside loopback")

    def test_browser_requires_confirmation_and_reports_recoverable_import_error(self):
        page, expect = self.page, self.expect
        page.locator("#sample-button").click()
        page.locator("#scout-button").click()
        expect(page.locator("#source-pill")).to_have_text("Synthetic")
        page.locator("#demo-files").set_input_files(
            {"name": "invalid.dem", "mimeType": "application/octet-stream", "buffer": b"not a demo"}
        )
        expect(page.locator("#result-panel")).to_be_hidden()
        expect(page.locator("#scout-button")).to_be_enabled()
        self.assertEqual(self.posted, [], "File selection bypassed explicit confirmation")
        page.locator("#scout-button").click()
        expect(page.locator("#library-alert")).to_be_visible()
        expect(page.locator("#library-alert")).to_contain_text("not a CS2")
        expect(page.locator("#result-panel")).to_be_hidden()
        self.assertEqual(len(self.posted), 1)
        page.locator("#sample-button").click()
        expect(page.locator("#library-alert")).to_be_hidden()
        page.locator("#scout-button").click()
        expect(page.locator("#source-pill")).to_have_text("Synthetic")

    @unittest.skipUnless(REAL_DEMO, "set BOBBY_TEST_DEMO for private real-browser integration")
    def test_browser_shows_recorded_evidence_and_changes_focus_at_same_tick(self):
        page, expect = self.page, self.expect
        page.locator("#demo-files").set_input_files(REAL_DEMO)
        expect(page.locator("#scout-button")).to_be_enabled(timeout=30000)
        self.assertEqual(self.posted, [])
        page.locator("#scout-button").click()
        expect(page.locator("#source-pill")).to_have_text("Real demo", timeout=30000)
        self.assertIn(page.locator("#round-list button").count(), (1, 2))
        expect(page.locator("#route-details")).to_have_js_property("open", False)
        page.locator("#route-details > summary").click()
        expect(page.locator("#route-controls")).to_be_visible()
        expect(page.locator("#viewer svg.bobby-viewer__schematic[role=img]")).to_have_attribute("aria-label", re.compile("north-up"))
        tick = page.locator("#viewer [data-bobby-tick]")
        tick_at_open = tick.inner_text()
        self.assertRegex(tick_at_open, r"Tick \d+")
        picker = page.locator("#route-team")
        expect(picker).to_have_value("CT")
        picker.select_option("T")
        expect(tick).to_have_text(tick_at_open)
        player = page.locator("#route-player")
        self.assertGreater(player.locator("option").count(), 1)
        player.select_option(index=1)
        expect(tick).to_have_text(tick_at_open)
        expect(page.locator("#route-note")).not_to_be_empty()
        self.assertEqual(page.url, self.origin + "/")
        self.assertEqual(len(self.posted), 1)


if __name__ == "__main__":
    unittest.main()
