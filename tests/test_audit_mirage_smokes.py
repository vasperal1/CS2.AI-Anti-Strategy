"""Fixture-only audit controls; no private demos or decoder calls."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from bobby.scout_batch3_native import native_landing_packet

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "audit_mirage_smokes.py"
spec = importlib.util.spec_from_file_location("audit_mirage_smokes", SCRIPT)
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)
ROSTER = [{"id": str(n), "side": "T" if n <= 5 else "CT"} for n in range(1, 11)]
BUILD = "14166"


def report(*, number=2, plant=None, state="none_observed", phase="regulation_buy", rate=64, end=3100, build=BUILD):
    return {
        "round": number, "roster": ROSTER, "plant": plant,
        "source": {"mapName": "de_mirage", "patchVersion": build, "roundPhase": phase, "roundNumber": number,
                   "freezeEndTick": 1000, "scoreEndTick": end, "roundEndTick": end, "tickRate": rate},
        "plantEvidenceCoverage": {"source": "bomb_planted", "status": state},
    }


def row(*, tick=1128, entity=1, actor=1, xyz=(22.125, 44.25, -165.5), **kwargs):
    return {"tick": tick, "entityid": entity, "user_steamid": str(actor), "user_team_num": 2 if actor <= 5 else 3,
            "total_rounds_played": 1, "is_match_started": True, "is_warmup_period": False,
            **dict(zip("xyz", xyz, strict=True)), "user_last_place_name": "TopofMid",
            "user_X": 900, "user_Y": 901, "user_Z": 902, **kwargs}


def run(reports, rows, **kwargs):
    return cli.collect_landings(reports, rows, packet_for=native_landing_packet, build=BUILD, **kwargs)


class Audit(unittest.TestCase):
    def test_report_distinguishes_world_from_thrower_and_uses_exact_tick_rate(self):
        for rate, tick, seconds in ((32, 1189, 5.90625), (64, 1189, 2.953125), (128, 1189, 1.4765625)):
            with self.subTest(rate=rate):
                expected = row(tick=tick)
                events, rounds = run([report(rate=rate)], [expected])
                self.assertEqual(rounds[0]["streamCoverage"], "complete")
                self.assertEqual({key: events[0][key] for key in ("x", "y", "z", "user_last_place_name")},
                                 {key: expected[key] for key in ("x", "y", "z", "user_last_place_name")})
                self.assertNotIn("user_X", events[0])
                self.assertEqual(events[0]["elapsed_sec"], seconds)

    def test_both_historical_sides_and_no_place_required(self):
        samples = [row(), {**row(tick=1129, actor=6), "user_last_place_name": None}]
        events, _ = run([report()], samples)
        self.assertEqual([(event["side"], event["user_last_place_name"]) for event in events],
                         [("T", "TopofMid"), ("CT", None)])
        events, _ = run([report()], samples, side="T")
        self.assertEqual([event["side"] for event in events], ["T"])

    def test_timing_bounds_and_no_synthetic_samples(self):
        ticks = (999, 1000, 2599, 2600, 2601, 2800)
        samples = [row(tick=t) for t in ticks]
        made, coverage = run([report()], samples)
        self.assertEqual([event["tick"] for event in made], [1000, 2599, 2600])
        self.assertEqual(coverage[0]["windowEndTick"], 2600)
        made, coverage = run([report(end=2600)], samples)
        self.assertEqual([event["tick"] for event in made], [1000, 2599])
        self.assertEqual(coverage[0]["windowEndTick"], 2599)

    def test_plant_with_unknown_site_bounds_time_and_exact_ties_excluded(self):
        samples = [row(tick=t) for t in (1000, 1100, 1101)]
        made, coverage = run([report(plant={"tick": 1100, "site": None}, state="observed")], samples)
        self.assertEqual([event["tick"] for event in made], [1000])
        self.assertEqual(coverage[0]["plantTick"], 1100)
        self.assertEqual(coverage[0]["windowEndTick"], 1099)
        scored, coverage = run([report(plant={"tick": 1100}, end=1100, state="observed")], samples)
        self.assertEqual(scored, made)
        self.assertEqual(coverage[0]["plantBoundary"], "plant_at_score_boundary")

    def test_unknown_plant_phase_and_build_never_get_preplant_coordinates(self):
        samples = [row()]
        summaries = (
            report(state="partial"), report(state="unavailable"), report(state="observed"),
            report(state="observed", plant={"tick": 9_999}), report(build="15123"), report(number=13),
        )
        for summary in summaries:
            with self.subTest(summary=summary):
                events, covers = run([summary], samples)
                self.assertEqual(events, [])
                self.assertEqual(covers[0]["streamCoverage"], "unavailable")
        for phase in ("regulation_pistol", "overtime", None):
            self.assertEqual(run([report(phase=phase)], samples), ([], []))

    def test_optional_stream_not_same_as_zero_smokes(self):
        events, covers = run([report()], None)
        self.assertEqual(events, [])
        self.assertEqual(covers[0]["streamCoverage"], "unavailable")
        self.assertEqual(covers[0]["streamReason"], "native_smoke_stream_unavailable")
        events, covers = run([report()], [])
        self.assertEqual(events, [])
        self.assertEqual(covers[0]["streamCoverage"], "complete")

    def test_pandas_integer_columns_normalized_no_invented_steam_id(self):
        blob = {**row(), "tick": 1128.0, "entityid": 1.0, "total_rounds_played": 1.0, "user_team_num": 2.0}
        events, covers = run([report()], [blob, row(tick=1128.125, entity=2), row(tick=float("nan"), entity=3),
                                          {**row(entity=4), "user_steamid": 1.0}])
        self.assertEqual([event["entityid"] for event in events], [1])
        self.assertIs(type(events[0]["entityid"]), int)
        self.assertEqual(covers[0]["streamCoverage"], "partial")
        self.assertIs(type(blob["entityid"]), float)  # no mutation

    def test_zero_origin_infinite_duplicate_and_same_tick_distinct_entities(self):
        samples = [row(entity=1), row(entity=2), row(entity=2, xyz=(99.0, 2.0, 3.0)),
                   row(entity=3, xyz=(0.0, 0.0, 0.0)), row(entity=4, xyz=(0.0, 0.0, 1.0)),
                   row(entity=5, xyz=(float("inf"), 2.0, 3.0))]
        events, covers = run([report()], samples)
        self.assertEqual([event["entityid"] for event in events], [1, 4])
        self.assertEqual(covers[0]["streamCoverage"], "partial")

    def test_clusters_keep_floors_separate_and_do_not_chain(self):
        layouts = (row(entity=1, xyz=(55.0, 61.0, -166.0)), row(entity=2, xyz=(60.0, 61.0, -169.0)),
                   row(entity=3, xyz=(54.0, 60.0, -262.0)), row(entity=4, xyz=(90.0, 61.0, -167.0)),
                   row(entity=5, xyz=(120.0, 61.0, -167.0)))
        events, _ = run([report()], layouts)
        result = cli.cluster_ranges(events, xy_distance=40, z_distance=24)
        self.assertEqual(result, cli.cluster_ranges(events[::-1], xy_distance=40, z_distance=24))
        self.assertEqual(sum(group["count"] for group in result), len(events))
        self.assertEqual(result[0]["ranges"]["x"], {"min": 55.0, "median": 60.0, "max": 90.0})
        self.assertEqual(result[0]["ranges"]["z"], {"min": -169.0, "median": -167.0, "max": -166.0})
        self.assertEqual(result[0]["distinctRounds"], 1)
        self.assertEqual({item["ranges"]["z"]["min"] for item in result}, {-169.0, -262.0, -167.0})
        self.assertNotIn("zone", result[0])

    def test_failed_demo_keeps_verified_header_no_phase_guess(self):
        class Native:
            def __init__(self, name):
                self.name = name

            def parse_header(self):
                return {"map_name": "de_mirage", "patch_version": BUILD}

        def rejected(*args, **kwargs):
            raise ValueError("No live match start")

        with TemporaryDirectory() as trial:
            demo = Path(trial, "unverified.dem")
            demo.write_bytes(b"PBDEMS2\x00")
            data = cli._audit(demo, Native, rejected, native_landing_packet, side="all", xy_distance=128, z_distance=24)
            self.assertEqual(data["error"], "No live match start")
            self.assertEqual(data["patchVersion"], BUILD)
            self.assertEqual(data["mapName"], "de_mirage")
            self.assertFalse(data["events"])

    def test_help_user_entry_and_invalid_cluster_distance(self):
        help_run = subprocess.run([sys.executable, "-B", str(SCRIPT), "--help"], capture_output=True, text=True)
        self.assertEqual(help_run.returncode, 0)
        self.assertIn("local .dem file", help_run.stdout)
        fail_run = subprocess.run([sys.executable, "-B", str(SCRIPT), "--z-distance", "nan", "a.dem"],
                                  capture_output=True, text=True)
        self.assertEqual(fail_run.returncode, 2)
        self.assertIn("finite distance", fail_run.stderr)

    def test_default_text_keeps_xyz_and_neutralizes_formula_like_diagnostic(self):
        events, audits = run([report()], [{**row(), "user_last_place_name": "=1+1"}])
        output = io.StringIO()
        fixture = {"file": "test.dem", "mapName": "de_mirage", "patchVersion": BUILD,
                   "parserVersion": None, "demoSha256": None, "side": "all", "openingWindowSeconds": 25,
                   "roundLedgerCoverage": None, "clusterLimit": {"xyDistance": 128, "zDistance": 24},
                   "events": events, "roundAudits": audits, "clusters": cli.cluster_ranges(events)}
        with contextlib.redirect_stdout(output):
            cli._text([fixture])
        lines = output.getvalue().splitlines()
        self.assertEqual(json.loads(lines[0])["patchVersion"], BUILD)
        self.assertEqual(lines[1], ",".join(cli.EVENT_FIELDS))
        self.assertIn("22.125,44.25,-165.5,'=1+1,T", lines[2])
        self.assertEqual(events[0]["user_last_place_name"], "=1+1")


if __name__ == "__main__":
    unittest.main()
