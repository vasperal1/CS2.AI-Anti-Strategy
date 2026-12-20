"""Actual local HTTP contract for opt-in all-regulation scope on fake demo bytes."""

from contextlib import closing
import http.client
import json
from pathlib import Path
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch

from bobby.scout_server import DEMO_MAGIC, MAX_DEMO_BYTES, create_server, _write_worker_response
from test_scout_batch_http import ROOT, fixture_round


def regulation_rounds(count, *, complete=False, key="a"):
    """Compact synthetic continuous wins/ticks, never a real recording."""
    wins = {"CT": 0, "T": 0}
    rows = []
    for number in range(1, count + 1):
        half = 1 if number <= 12 else 2
        round_row = fixture_round(half, "CT" if half == 1 else "T", key=key)
        start = 4000 + 2000 * number
        freeze, end = start + 300, start + 1600
        initial = "CT" if number > 6 else "T"
        if count == 24:  # 12–12 terminal regulation tie.
            initial = "CT" if number % 2 else "T"
        wins[initial] += 1
        side = initial if half == 1 else {"CT": "T", "T": "CT"}[initial]
        first = {**round_row["moments"][0], "id": f"r{number}-freeze", "tick": freeze}
        last = {**round_row["moments"][-1], "id": f"r{number}-score", "tick": end}
        round_row.update(id=f"synthetic-regulation-{key}-{number}", round=number, moments=[first, last],
                         openingMoment=first["id"])
        round_row["source"].update(
            mapName="de_dust2", roundNumber=number, regulationHalf=half, reportMode="regulation",
            roundPhase="regulation_pistol" if number in (1, 13) else "regulation_buy",
            tickClock="demo", tickRate=64, roundStartTick=start, freezeEndTick=freeze,
            scoreEndTick=end, roundEndTick=end, winnerSide=side,
            projection="dust2-world-northup-v1",
        )
        rows.append(round_row)
    for r in rows:
        r["source"]["roundLedgerCoverage"] = {
            "state": "complete" if complete else "partial",
            "verifiedRounds": count, "nextRoundNumber": None if complete else count + 1,
            "stopReason": ("regulation_round_cap" if count == 24 else "regulation_decided")
                          if complete else "recording_coverage_ended",
            "detail": None, "initialSideWins": wins,
        }
    return rows


class RegulationHttpTests(unittest.TestCase):
    def serve(self, analyzer):
        server = create_server(web_dir=ROOT / "web", analyzer=analyzer)
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.03}, daemon=True)
        worker.start()
        def stop():
            server.shutdown()
            worker.join(5)
            server.server_close()
        self.addCleanup(stop)

        def request(mode=None, *, length=None, route="/api/scout"):
            headers = {"Origin": f"http://{server.authority}",
                       "Content-Type": "application/octet-stream",
                       "X-Bobby-Demo-Name": "fictional-regulation.dem"}
            if mode is not None:
                headers["X-Bobby-Scout-Mode"] = mode
            if length is not None:
                headers["Content-Length"] = str(length)
            with closing(http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)) as conn:
                if route == "/api/health":
                    conn.request("GET", route)
                else:
                    conn.request("POST", route, body=DEMO_MAGIC + b"fictional source", headers=headers)
                with conn.getresponse() as response:
                    return response.status, json.load(response)
        return request

    def test_default_pistols_and_explicit_regulation_end_at_first_to_thirteen(self):
        processed = []
        staged = []
        def decode(path, team, *, mode="pistols"):
            self.assertTrue(path.is_file(), "Native staging file was not present during explicit parse")
            processed.append(mode)
            staged.append(path)
            return (regulation_rounds(19, complete=True) if mode == "regulation"
                    else [fixture_round(1), fixture_round(2, "T")])
        request = self.serve(decode)
        status, health = request(route="/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(health["scoutModes"], ["pistols", "regulation"])
        self.assertEqual(processed, [])
        for explicit in (None, "pistols"):
            status, legacy = request(explicit)
            self.assertEqual(status, 200)
            self.assertEqual([r["round"] for r in legacy["rounds"]], [1, 13])
        status, report = request("regulation")
        self.assertEqual(status, 200)
        self.assertEqual(report["mode"], "regulation")
        self.assertEqual([r["round"] for r in report["rounds"]], list(range(1, 20)))
        coverage = report["recording"]["roundCoverage"]
        self.assertTrue(coverage["complete"])
        self.assertEqual(coverage["returnedRoundNumbers"], list(range(1, 20)))
        self.assertEqual(coverage["unverifiedRoundNumbers"], [], "Unplayed R20–24 are not missing data")
        self.assertEqual(processed, ["pistols", "pistols", "regulation"])
        self.assertTrue(all(not p.exists() and not p.parent.exists() for p in staged),
                        "Private demo staging survived the request")

    def test_partial_scope_marks_suffix_unknown_and_invalid_scope_never_falls_back(self):
        calls = []
        def decode(path, team, *, mode="pistols"):
            calls.append(mode)
            return regulation_rounds(4)
        request = self.serve(decode)
        invalid, error = request("overtime")
        self.assertEqual(invalid, 400)
        self.assertNotIn("rounds", error)
        self.assertEqual(calls, [])
        status, report = request("regulation")
        self.assertEqual(status, 200)
        self.assertEqual(calls, ["regulation"])
        self.assertEqual([r["round"] for r in report["rounds"]], [1, 2, 3, 4])
        coverage = report["recording"]["roundCoverage"]
        self.assertFalse(coverage["complete"])
        self.assertEqual(coverage["returnedRoundNumbers"], [1, 2, 3, 4])
        self.assertEqual(coverage["unverifiedRoundNumbers"], list(range(5, 25)))
        self.assertTrue(coverage["reason"])

    def test_24_round_tie_never_includes_overtime_and_duplicate_or_gapped_rejected(self):
        data = [regulation_rounds(24, complete=True)]
        request = self.serve(lambda path, team, *, mode="pistols": data[0])
        status, report = request("regulation")
        self.assertEqual(status, 200)
        self.assertEqual(len(report["rounds"]), 24)
        self.assertEqual(report["rounds"][-1]["round"], 24)
        self.assertTrue(report["recording"]["roundCoverage"]["complete"])
        good = data[0]
        for note, broken in (
            ("duplicate vote", good[:1] + good[:2]),
            ("gap", good[:1] + good[2:3]),
            ("overtime", good + [{**good[-1], "round": 25, "id": "fictional-overtime"}]),
            ("empty", []),
        ):
            with self.subTest(case=note):
                data[0] = broken
                status, report = request("regulation")
                self.assertEqual(status, 422)
                self.assertNotIn("rounds", report)

    def test_upload_cap_and_worker_response_cap_stay_bounded(self):
        calls = []
        request = self.serve(lambda path, team, *, mode="pistols": calls.append(path))
        status, report = request("regulation", length=MAX_DEMO_BYTES + 1)
        self.assertEqual(status, 413)
        self.assertNotIn("rounds", report)
        self.assertEqual(calls, [])
        with tempfile.TemporaryDirectory() as scratch:
            target = Path(scratch) / "worker-report.json"
            with patch("bobby.scout_server.MAX_REGULATION_RESPONSE_BYTES", 256):
                _write_worker_response(target, {"rounds": [{"summary": "x"*2048}]}, "regulation")
            result = json.loads(target.read_bytes())
            self.assertNotIn("rounds", result, "Truncated oversized payload escaped as replay evidence")
            self.assertIn("response limit", result["error"])

    def test_remembered_scope_only_uses_authorized_opaque_id_and_explicit_mode(self):
        from pathlib import Path
        import sys
        from bobby.scout_library import ScoutLibrary
        with tempfile.TemporaryDirectory(prefix="bobby-regulation-scope-test-") as scratch:
            root = Path(scratch)
            folder = root / "fictional-folder"
            folder.mkdir()
            original = folder / "fixture.dem"
            contents = DEMO_MAGIC + b"fictional remembered source"
            original.write_bytes(contents)
            library = ScoutLibrary(root / "settings" / "folder.json", cap_bytes=1024)
            tag = library.configure(folder)["entries"][0]["id"]
            token = "b" * 64  # Synthetic authentication token, not a real launcher session.
            staged = []
            def decode(path, team, *, mode="pistols"):
                staged.append((path, mode, path.read_bytes()))
                return (regulation_rounds(19, complete=True) if mode == "regulation"
                        else [fixture_round(1), fixture_round(2, "T")])
            with create_server(web_dir=ROOT / "web", analyzer=decode,
                               library=(library, token, Path(sys.executable))) as app:
                thread = Thread(target=app.serve_forever, kwargs={"poll_interval": 0.03}, daemon=True)
                thread.start()
                try:
                    def post(data):
                        with closing(http.client.HTTPConnection("127.0.0.1", app.server_port, timeout=10)) as conn:
                            conn.request("POST", "/api/library/scout", body=json.dumps(data), headers={
                                "Origin": f"http://{app.authority}", "X-Bobby-Library-Token": token,
                                "Content-Type": "application/json",
                            })
                            with conn.getresponse() as response:
                                body = json.load(response)
                                self.assertNotIn(str(folder), json.dumps(body))
                                return response.status, body
                    self.assertEqual(post({"id": tag, "mode": "overtime"})[0], 400)
                    self.assertEqual(post({"path": str(original), "mode": "regulation"})[0], 400)
                    self.assertEqual(staged, [])
                    status, default = post({"id": tag})
                    self.assertEqual(status, 200)
                    self.assertEqual([r["round"] for r in default["rounds"]], [1, 13])
                    status, explicit = post({"id": tag, "mode": "regulation"})
                    self.assertEqual(status, 200)
                    self.assertEqual(explicit["mode"], "regulation")
                    self.assertEqual(len(explicit["rounds"]), 19)
                    self.assertEqual([m for _, m, _ in staged], ["pistols", "regulation"])
                    self.assertTrue(all(not p.exists() and not p.parent.exists() and b == contents
                                        for p, _, b in staged))
                    self.assertEqual(original.read_bytes(), contents, "Explicit read touched original bytes")
                finally:
                    app.shutdown()
                    thread.join(5)
