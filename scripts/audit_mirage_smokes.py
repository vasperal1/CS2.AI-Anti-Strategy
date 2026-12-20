#!/usr/bin/env python3
"""Read-only local Mirage smoke audit. Samples and clusters never assign a callout."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from math import hypot, isfinite
import json
from pathlib import Path
from statistics import median
import sys


MAP = "de_mirage"
SOURCE = "smokegrenade_detonate"
OPENING_SECONDS = 25
# Exploratory neighbor cutoffs, not map bounds or audited profile dimensions.
XY_DISTANCE, Z_DISTANCE = 128.0, 24.0
EVENT_FIELDS = (
    "round_number", "tick", "elapsed_sec", "user_steamid", "entityid",
    "x", "y", "z", "user_last_place_name", "side",
)
REQUIRED_FIELDS = {"tick", "user_steamid", "entityid", "x", "y", "z"}
CLOCK_FIELDS = ("tick", "user_team_num", "total_rounds_played", "entityid")


def _event_int(value):
    """Pandas may upcast native integer columns, but never Steam IDs."""
    return int(value) if type(value) is float and isfinite(value) and value.is_integer() else value


def _exact_build(value):
    return str(value) if type(value) in (int, str) and str(value).isascii() and str(value).isdecimal() else None


def _effect_ok(world):
    # Match the conservative Batch 3 coordinate cap; (0,0,0) is not an endpoint.
    return (all(type(value) in (float, int) and abs(value) <= 1_000_000 and isfinite(value)
                for value in world) and any(value != 0 for value in world))


def _plant_cutoff(report, freeze, end):
    proof = report.get("plantEvidenceCoverage") or {}
    plant = report.get("plant")
    if proof.get("source") != "bomb_planted":
        return "unknown", None
    if proof.get("status") == "none_observed" and plant is None:
        return "no_plant_observed", None
    if proof.get("status") == "observed" and not proof.get("reason") and isinstance(plant, dict):
        tick = plant.get("tick")
        if type(tick) is int and freeze <= tick <= end:
            # An observed event tied with score only bounds earlier ticks;
            # it does not establish which happened first or a real plant.
            return ("plant_at_score_boundary" if tick == end else "observed_plant"), tick
    return "unknown", None


def collect_landings(reports, raw_rows, *, packet_for, side="all", build=None):
    """Compare an explicit diagnostic read to Bobby's verified round/actor clocks."""
    rows = list(raw_rows) if raw_rows is not None else None
    if rows is not None:
        # Preserve source ordinals and invalid/conflicting rows for native
        # ambiguity checks. Do not change attached player or effect fields.
        rows = [{**row, **{field: _event_int(row[field]) for field in CLOCK_FIELDS if field in row}}
                if isinstance(row, dict) else row for row in rows]
    ordered, audits = [], []
    for report in reports:
        source = report.get("source") or {}
        if source.get("roundPhase") != "regulation_buy":
            continue
        number, freeze, end, rate = (source.get(field) for field in
                                    ("roundNumber", "freezeEndTick", "roundEndTick", "tickRate"))
        audit = {"round_number": number, "freezeEndTick": freeze, "roundEndTick": end, "tickRate": rate,
                 "windowEndTick": None, "plantTick": None, "plantBoundary": "unknown",
                 "streamCoverage": "unavailable", "streamReason": "unverified_round_scope", "eventCount": 0}
        audits.append(audit)
        if (source.get("mapName") != MAP or _exact_build(source.get("patchVersion")) != build
                or type(number) is not int or number != report.get("round") or number not in range(2, 25)
                or number == 13 or not all(type(tick) is int for tick in (freeze, end, rate))
                or rate not in (32, 64, 128) or not 0 <= freeze < end or source.get("scoreEndTick") != end):
            continue
        boundary, plant_tick = _plant_cutoff(report, freeze, end)
        audit.update(plantBoundary=boundary, plantTick=plant_tick)
        if boundary == "unknown":
            audit["streamReason"] = "unverified_preplant_boundary"
            continue
        upper = min(freeze + OPENING_SECONDS * rate, end - 1,
                    plant_tick - 1 if plant_tick is not None else end - 1)
        audit["windowEndTick"] = upper
        packet = packet_for(rows, report.get("roster") or (), source, MAP)
        coverage = packet["coverage"]
        audit.update(streamCoverage=coverage.get("status"), streamReason=coverage.get("reason"))
        if rows is None:
            continue
        for item in packet["landings"]:
            tick = item["tick"]
            if not freeze <= tick <= upper or (side != "all" and item["side"] != side):
                continue
            evidence = rows[item["sourceOrdinal"]]
            point = tuple(item["world"][key] for key in "xyz")
            if not _effect_ok(point):
                audit.update(streamCoverage="partial", streamReason="invalid_native_effect_xyz")
                continue
            place = evidence.get("user_last_place_name")
            # Engine attachment is the thrower's current native label, not
            # the coordinate's zone. Only display it as a diagnostic column.
            place = place if isinstance(place, str) and len(place) <= 128 and place.isprintable() else None
            ordered.append(dict(zip(EVENT_FIELDS, (
                number, tick, (tick - freeze) / rate, item["actorId"], evidence["entityid"],
                *point, place, item["side"],
            ), strict=True)))
            audit["eventCount"] += 1
    return sorted(ordered, key=lambda row: (row["round_number"], row["tick"], row["entityid"])), audits


def cluster_ranges(events, *, xy_distance=XY_DISTANCE, z_distance=Z_DISTANCE):
    """Complete-link diameter limits prevent chains from joining two floors.

    This deterministic greedy partition is for inspection, not a map model.
    Do not merge recordings/builds or discard singletons as noise.
    """
    points = sorted(events, key=lambda row: (
        row["x"], row["y"], row["z"], row["round_number"], row["tick"], row["entityid"],
    ))
    clusters = []
    for row in points:
        def gap(other):
            return hypot(row["x"] - other["x"], row["y"] - other["y"]), abs(row["z"] - other["z"])

        scores = []
        for index, members in enumerate(clusters):
            distances = [gap(member) for member in members]
            if all(xy <= xy_distance and z <= z_distance for xy, z in distances):
                scores.append((max(xy / xy_distance + z / z_distance for xy, z in distances), index))
        if scores:
            clusters[min(scores)[1]].append(row)
        else:
            clusters.append([row])
    clusters.sort(key=lambda group: (-len(group), group[0]["x"], group[0]["y"], group[0]["z"]))
    results = []
    for index, group in enumerate(clusters, 1):
        ranges = {}
        for axis in "xyz":
            values = [row[axis] for row in group]
            ranges[axis] = {"min": min(values), "median": median(values), "max": max(values)}
        example = min(group, key=lambda row: (row["round_number"], row["tick"], row["entityid"]))
        results.append({
            "cluster": index, "count": len(group), "distinctRounds": len({row["round_number"] for row in group}),
            "sideCounts": dict(sorted(Counter(row["side"] for row in group).items())),
            "ranges": ranges, "members": [{key: row[key] for key in ("round_number", "tick", "entityid")}
                                        for row in sorted(group, key=lambda row: (row["round_number"], row["tick"], row["entityid"]))],
            "example": {key: example[key] for key in ("round_number", "tick", "elapsed_sec", "entityid", "x", "y", "z")},
        })
    return results


def _stamp(path):
    status = path.stat()
    return (status.st_dev, status.st_ino, status.st_size, status.st_mtime_ns, status.st_ctime_ns)


def _audit(path, parser_type, extract, packet_for, *, side, xy_distance, z_distance):
    result = {
        "file": path.name, "mapName": None, "patchVersion": None, "parserVersion": None,
        "demoSha256": None, "roundLedgerCoverage": None, "openingWindowSeconds": OPENING_SECONDS,
        "side": side, "clusterLimit": {"xyDistance": xy_distance, "zDistance": z_distance},
        "events": [], "roundAudits": [], "clusters": [],
    }
    try:
        if path.suffix.lower() != ".dem" or not path.is_file():
            raise ValueError("Expected a local, uncompressed .dem file")
        before = _stamp(path)
        with path.open("rb") as replay:
            if replay.read(8) != b"PBDEMS2\x00":
                raise ValueError("Expected a CS2 PBDEMS2 demo")
        parser = parser_type(str(path))
        header = parser.parse_header()
        result.update(mapName=header.get("map_name"), patchVersion=_exact_build(header.get("patch_version")))
        if result["mapName"] != MAP:
            raise ValueError("This audit only supports de_mirage")
        if result["patchVersion"] is None:
            raise ValueError("Native demo header did not report an exact build")
        # Reuse native Bobby scoring, exact tick rate, plant and historical sides.
        reports = extract(path, mode="regulation")
        if not reports:
            raise ValueError("Bobby could not verify a scored regulation window")
        source = reports[0].get("source") or {}
        result.update(parserVersion=source.get("parserVersion"), demoSha256=source.get("demoSha256"),
                      roundLedgerCoverage=source.get("roundLedgerCoverage"))
        # This is an explicit standalone QA read, not a new parser pass in app
        # imports. No player X/Y/Z or trajectory is requested or substituted.
        tables = [frame for name, frame in parser.parse_events(
            [SOURCE], player=["team_num", "last_place_name"],
            other=["is_warmup_period", "total_rounds_played", "is_match_started"],
        ) if name == SOURCE]
        rows = (tables[0].to_dict("records") if len(tables) == 1
                and REQUIRED_FIELDS <= set(tables[0].columns) else None)
        if _stamp(path) != before:
            raise ValueError("This recording changed during the audit; retry with a stable local file")
        if rows is None:
            raise ValueError("No readable native smoke detonation stream or required effect fields")
        events, audits = collect_landings(reports, rows, packet_for=packet_for, side=side,
                                          build=result["patchVersion"])
        result.update(events=events, roundAudits=audits,
                      clusters=cluster_ranges(events, xy_distance=xy_distance, z_distance=z_distance))
    except BaseException as exc:
        if not isinstance(exc, (ValueError, OSError)) and type(exc).__name__ != "PanicException":
            raise
        # No absolute replay paths in output. Keep the verified header even
        # if the app's native ledger won't establish scoped rounds.
        result["error"] = "Native parser could not read this recording" if type(exc).__name__ == "PanicException" else (
            "Could not read this local recording" if isinstance(exc, OSError) else str(exc))
    return result


def _text(reports):
    writer = csv.DictWriter(sys.stdout, fieldnames=EVENT_FIELDS, lineterminator="\n")
    for report in reports:
        print(json.dumps({key: report[key] for key in ("file", "mapName", "patchVersion", "parserVersion",
                                                     "demoSha256", "roundLedgerCoverage", "side",
                                                     "openingWindowSeconds", "clusterLimit")}, allow_nan=False))
        if "error" in report:
            print("Not audited:", report["error"])
            continue
        writer.writeheader()
        # Neutralize leading spreadsheet formula markers only for diagnostic
        # text. In JSON, leave the exact value unchanged.
        for row in report["events"]:
            place = row["user_last_place_name"]
            writer.writerow({**row, "user_last_place_name": "'" + place
                             if place and place.lstrip().startswith(("=", "+", "-", "@")) else place})
        print(f"{len(report['events'])} audited native effects; {len(report['roundAudits'])} regulation-buy windows")
        for status in report["roundAudits"]:
            if status["streamCoverage"] != "complete" or status["plantBoundary"] == "plant_at_score_boundary":
                print("Coverage:", json.dumps(status, allow_nan=False))
        print("Exploratory spatial clusters only; not verified Window/Underpass names or geometry.")
        for cluster in report["clusters"]:
            print(json.dumps(cluster, allow_nan=False, ensure_ascii=True))


def _distance(value):
    try:
        size = float(value)
    except ValueError:
        size = None
    if size is None or not isfinite(size) or not 0 < size <= 4_096:
        raise argparse.ArgumentTypeError("Expected a finite distance between 0 and 4096 native units")
    return size


def main(argv=None):
    cli = argparse.ArgumentParser(
        description=__doc__,
        epilog="Output includes player IDs from the supplied replay. Keep output private unless authorized to share it.",
    )
    cli.add_argument("demo", type=Path, nargs="+", help="local .dem file(s), each audited separately")
    cli.add_argument("--side", choices=("all", "T", "CT"), default="all", help="historical side (default: both)")
    cli.add_argument("--xy-distance", type=_distance, default=XY_DISTANCE, metavar="UNITS",
                     help="maximum pairwise XY distance within one rough cluster (128)")
    cli.add_argument("--z-distance", type=_distance, default=Z_DISTANCE, metavar="UNITS",
                     help="maximum pairwise vertical distance within one rough cluster (24)")
    cli.add_argument("--json", action="store_true", help="print one JSON document")
    args = cli.parse_args(argv)
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
    try:
        from demoparser2 import DemoParser
        from bobby.scout_batch3_native import native_landing_packet
        from bobby.scout_extract import extract_scout_rounds
    except ImportError:
        cli.exit(2, "Install Bobby's local dependencies (requirements-beta.txt) before running the audit.\n")
    reports = [_audit(path, DemoParser, extract_scout_rounds, native_landing_packet,
                      side=args.side, xy_distance=args.xy_distance, z_distance=args.z_distance) for path in args.demo]
    if args.json:
        print(json.dumps({"reports": reports, "note": "Raw receipt clusters; no landing zone or map geometry inferred."},
                         ensure_ascii=True, allow_nan=False, indent=2))
    else:
        _text(reports)
    return int(any("error" in item for item in reports))


if __name__ == "__main__":
    raise SystemExit(main())
