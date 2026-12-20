"""Batch decoder contract and private real-recording regression.

For the optional native test set BOBBY_TEST_BATCH_DEMO to a local Dust II
recording with both independently reviewed regulation pistols. Do not add any
recording, private identifiers, responses, or screenshots to a release.
BOBBY_TEST_BATCH_FREEZES optionally pins two comma-delimited native ticks.
BOBBY_TEST_SERVER_PYTHON points to the Python with native decoder dependencies.
"""

from contextlib import closing
import hashlib
import http.client
import json
import os
from pathlib import Path
from threading import Thread
import unittest
from urllib.parse import quote

from bobby.scout_server import DEMO_MAGIC, create_server
import test_scout_beta_http as previous


ROOT = Path(__file__).resolve().parents[1]
DEMO = os.environ.get("BOBBY_TEST_BATCH_DEMO")


def fixture_round(half, target_side="CT", *, known=True, key="a"):
    """Distinct fictional rosters, positions and ticks; never real identities."""
    ct_name, t_name = (("Sample Team", "Sample Opponent") if target_side == "CT"
                       else ("Sample Opponent", "Sample Team"))
    tick = (100000 + 5000 * (ord(key) - ord("a")) + 10000 * half)
    people = [
        {"id": f"synthetic-{team}-{i}", "label": f"{team} {i}",
         "side": side, "team": team, "teamName": team}
        for side, team in (("CT", ct_name), ("T", t_name)) for i in range(5)
    ]
    moments = [
        {"id": f"{key}-{half}-opening", "label": "Opening sample", "tick": tick,
         "time": "0:05",
         "players": [
             {**player, "x": 10 + i * 7, "y": 25 + i * 4, "nativeCallout": "MidDoors"}
             for i, player in enumerate(people) if known or i in (0, 5)
         ]},
        {"id": f"{key}-{half}-end", "label": "Round decision", "tick": tick + 1000,
         "time": "0:21", "players": []},
    ]
    return {
        "id": f"synthetic-{key}-{half}", "map": "Dust II", "match": "Synthetic fixture",
        "round": 1 if half == 1 else 13, "team": ct_name, "side": "CT", "opponent": t_name,
        "ctTeam": ct_name, "tTeam": t_name,
        "teamOptions": [
            {"team": ct_name, "side": "CT", "setup": "2 A / 1 Mid / 2 B" if known else "Unknown",
             "known": known, "summary": "Fictional CT opening"},
            {"team": t_name, "side": "T", "setup": "Unknown", "known": False},
        ],
        "setup": "2 A / 1 Mid / 2 B" if known else "Unknown",
        "known": known, "summary": "Synthetic opening evidence" if known else "Partial opening sample",
        "openingMoment": moments[0]["id"], "moments": moments, "roster": people,
        "routes": [], "utility": [], "source": {
            "regulationHalf": half, "projection": "dust2-world-northup-v1", "tickClock": "demo",
            "freezeEndTick": tick - 320, "snapshotTick": tick,
            "roundStartTick": tick - 640, "roundEndTick": tick + 1000,
        },
    }


class InjectedServer:
    """Fake native decoder, real private HTTP/Simple UI contract."""
    def __init__(self, analyzer):
        self.server = create_server(web_dir=ROOT / "web", analyzer=analyzer)
        self.origin = f"http://{self.server.authority}"
        self.thread = Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.03}, daemon=True)
        self.thread.start()

    def stop(self):
        self.server.shutdown()
        self.thread.join(5)
        self.server.server_close()

    def submit(self, body, name="synthetic.dem"):
        with closing(http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)) as conn:
            conn.request("POST", "/api/scout", body=body, headers={
                "Origin": self.origin, "X-Bobby-Demo-Name": quote(name),
                "Content-Type": "application/octet-stream",
            })
            with conn.getresponse() as resp:
                return resp.status, json.loads(resp.read())


class BatchTransportTests(unittest.TestCase):
    def analyze(self, round_payload):
        app = InjectedServer(lambda path, team: round_payload)
        self.addCleanup(app.stop)
        decoded = DEMO_MAGIC + b"fictional recording bytes"
        status, payload = app.submit(decoded)
        if status == 200:
            self.assertEqual(payload["demoSha256"], hashlib.sha256(decoded).hexdigest())
        return status, payload

    def test_two_verified_halves_one_recording_identity(self):
        status, payload = self.analyze([fixture_round(1), fixture_round(2, "T")])
        self.assertEqual(status, 200)
        self.assertEqual(payload["recording"]["availableHalves"], [1, 2])
        self.assertEqual(payload["recording"]["missingHalves"], [])
        self.assertEqual(payload["recording"]["sha256"], payload["demoSha256"])
        self.assertEqual([rnd["round"] for rnd in payload["rounds"]], [1, 13])
        self.assertNotEqual(payload["rounds"][0]["ctTeam"], payload["rounds"][1]["ctTeam"])

    def test_absent_second_half_stays_unknown(self):
        only = fixture_round(1)
        only["source"]["phaseCoverage"] = "No verified halftime side swap"
        status, payload = self.analyze([only])
        self.assertEqual(status, 200)
        self.assertEqual(payload["recording"]["availableHalves"], [1])
        self.assertEqual(len(payload["rounds"]), 1)
        self.assertEqual(payload["recording"]["missingHalves"][0]["half"], 2)
        self.assertTrue(payload["recording"]["missingHalves"][0]["reason"])

    def test_duplicate_or_inconsistent_rounds_are_not_success(self):
        for case, result in (
            ("only second half", [fixture_round(2)]),
            ("duplicate first half", [fixture_round(1), fixture_round(1)]),
            ("duplicate id", [fixture_round(1), {**fixture_round(2), "id": "synthetic-a-1"}]),
            ("wrong half", [fixture_round(1), {**fixture_round(2), "round": 3}]),
        ):
            with self.subTest(case=case):
                status, payload = self.analyze(result)
                self.assertEqual(status, 422)
                self.assertTrue(payload.get("error"))
                self.assertNotIn("rounds", payload)


@unittest.skipUnless(DEMO, "set BOBBY_TEST_BATCH_DEMO to opt in to private dual-pistol validation")
class RealBatchHttpTests(previous.BetaServerFixture, unittest.TestCase):
    def test_both_real_regulation_pistols_keep_exact_native_evidence(self):
        path = Path(DEMO)
        self.assertTrue(path.is_file())
        name = "local-batch-test.dem.zst" if str(path).endswith(".zst") else "local-batch-test.dem"
        with path.open("rb") as body:
            with closing(http.client.HTTPConnection("127.0.0.1", self.port, timeout=180)) as conn:
                conn.request("POST", "/api/scout", body=body, headers={
                    "Origin": self.origin, "Content-Type": "application/octet-stream",
                    "X-Bobby-Demo-Name": name, "Content-Length": str(path.stat().st_size),
                })
                with conn.getresponse() as resp:
                    self.assertEqual(resp.status, 200)
                    result = json.load(resp)
        self.assertEqual(result["recording"]["availableHalves"], [1, 2])
        self.assertEqual(result["recording"]["missingHalves"], [])
        first, second = result["rounds"]
        self.assertEqual((first["round"], second["round"]), (1, 13))
        sources = [first["source"], second["source"]]
        self.assertLess(sources[0]["roundEndTick"], sources[1]["roundStartTick"])
        for half, rnd in enumerate((first, second), 1):
            source = rnd["source"]
            self.assertEqual(source["regulationHalf"], half)
            self.assertEqual(source["demoSha256"], result["demoSha256"])
            self.assertEqual(source["tickClock"], "demo")
            self.assertIn(source["tickRate"], (64, 128))
            self.assertLessEqual(source["liveMatchStartTick"], source["freezeEndTick"])
            self.assertLessEqual(source["freezeEndTick"], source["firstPistolFireTick"])
            self.assertLessEqual(source["firstPistolFireTick"], source["roundEndTick"])
            ticks = {m["id"]: m["tick"] for m in rnd["moments"]}
            self.assertEqual(len(ticks), len(rnd["moments"]))
            self.assertEqual(min(ticks.values()), source["freezeEndTick"])
            self.assertEqual(max(ticks.values()), source["roundEndTick"])
            for item in rnd["utility"]:
                if item["thrown"] is True:
                    self.assertEqual(ticks[item["moment"]], item["throwTick"])
        self.assertTrue(all(k["roundEndTick"] < sources[0]["liveMatchStartTick"]
                            for k in sources[0]["preMatchKnifeWindows"]))
        self.assertTrue(any(sources[0]["preMatchKnifeWindows"]),
                        "Opt-in knife-start fixture should carry knife exclusion proof")
        if expected := os.environ.get("BOBBY_TEST_BATCH_FREEZES"):
            self.assertEqual(tuple(s["freezeEndTick"] for s in sources),
                             tuple(map(int, expected.split(","))))
        first_ct = {p["id"] for p in first["roster"] if p["side"] == "CT"}
        second_t = {p["id"] for p in second["roster"] if p["side"] == "T"}
        first_t = {p["id"] for p in first["roster"] if p["side"] == "T"}
        second_ct = {p["id"] for p in second["roster"] if p["side"] == "CT"}
        self.assertEqual(len(first_ct), 5)
        self.assertEqual(len(first_t), 5)
        self.assertTrue(first_ct == second_t and first_t == second_ct,
                        "Historical pistols do not show a complete 5v5 side swap")
