"""Run with python -m bobby or the installed bobby command."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

from . import __version__


def parser() -> argparse.ArgumentParser:
    db = argparse.ArgumentParser(add_help=False)
    # Suppress the second default so --db works on either side of the command.
    db.add_argument("--db", type=Path, default=argparse.SUPPRESS,
                    help="SQLite file (default: bobby.sqlite3)")
    cli = argparse.ArgumentParser(prog="bobby", parents=[db],
                                  description="Scout CS2 rounds from local evidence.")
    cli.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = cli.add_subparsers(dest="command", required=True)

    ingest = commands.add_parser("ingest", parents=[db], help="Import one demo or export")
    ingest.add_argument("input", type=Path, help="Reviewed JSON, CSDM export, CS2DF ZIP, or .dem")
    ingest.add_argument("--format", choices=("auto", "json", "csdm", "cs2df", "demoparser2", "awpy"),
                        default="auto", help="Override detection by filename")
    ingest.add_argument("--mirage-apartments", action="store_true",
                        help="Infer positive T-side B approaches from Mirage Apartments samples "
                             "(demoparser2 or CS2DF replay only)")

    scout = commands.add_parser("scout", parents=[db], help="Summarize routes and plants")
    scout.add_argument("--map", dest="map_name", help="Exact map name, e.g. de_mirage")
    scout.add_argument("--side", type=str.upper, choices=("T", "CT"), default="T")
    scout.add_argument("--site", type=str.upper, choices=("A", "B"), default="B")
    scout.add_argument("--round", dest="round_numbers", metavar="N", type=int, action="append",
                       help="Only this round number in each demo; repeat for multiple rounds")
    scout.add_argument("--json", action="store_true", help="Emit the full report as JSON")
    return cli


def _label(value: str) -> str:
    """Keep untrusted IDs and clock labels on one printable terminal line."""
    return ascii(value)[1:-1]


def _round_count(n: int, qualifier: str = "") -> str:
    return f"{n} {qualifier}round{'s' if n != 1 else ''}"


def render(report: dict) -> str:
    """Keep the eligible, classified and observed denominators visible."""
    site = report["site"]
    side = report["side"]
    map_name = _label(report["map_name"]) if report["map_name"] else "all maps"
    total = report["eligible_rounds"]
    classified = report["classified_rounds"]
    observed = report["observed_rounds"]
    unknown = report["unknown_rounds"]
    negatives = report["not_observed_rounds"]
    selected = report.get("round_numbers")
    scope = " | " + ", ".join(f"R{number}" for number in selected) if selected else ""
    eligible = _round_count(total, "eligible ")
    lines = [f"Bobby | {map_name}{scope} | {side} approaches to {site} | {eligible}"]
    if not total:
        return lines[0] + "\nNo matching rounds."
    if classified:
        lines.append(f"Observed in {observed} of {eligible}; {unknown} unknown.")
        if unknown and not negatives:
            lines.append("Only positive evidence: this is a lower bound, not a reliable rate.")
        elif unknown:
            lines.append(f"Classified rounds: {observed} of {classified} observed, "
                         f"{negatives} explicitly not observed.")
    else:
        lines.append(f"Approach unknown in {_round_count(total)}. No route evidence to score.")
    lines.append(f"Recorded T plants at {site}: {report['site_plants']} of {_round_count(total)}.")
    if observed:
        lines.append(f"Approach followed by a {site} plant: "
                     f"{report['observed_then_plant']} of {_round_count(observed, 'observed ')}.")
    previous_demo = None
    for row in report["evidence"]:
        if row["demo_id"] != previous_demo:
            previous_demo = row["demo_id"]
            lines.append(f"\n{_label(row['map_name'])} | demo {_label(previous_demo)}")
        plant = row["plant"]
        plant_text = f"{plant['site']} plant @ {plant['tick']}" if plant else "no recorded plant"
        visits = (r for r in row["routes"] if r["status"] == "observed")
        windows = ", ".join(
            f"{_label(r['player_id'])} @ {r['start_tick']}-{r['end_tick']}"
            for r in sorted(visits, key=lambda visit: visit["start_tick"])
        )
        route_text = row["status"].replace("_", " ") + (f" ({windows})" if windows else "")
        lines.append(f"  R{row['round_number']} "
                     f"[{_label(row['tick_clock'])} {row['start_tick']}-{row['end_tick']}] "
                     f"{route_text}; {plant_text}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    path = getattr(args, "db", Path("bobby.sqlite3"))
    from . import store

    try:
        if args.command == "ingest":
            from .adapters import load_input

            options = {"mirage_apartments": True} if args.mirage_apartments else {}
            data = load_input(args.input, format=args.format, **options)
            with closing(store.connect(str(path))) as conn:
                inserted = store.ingest(conn, data)
            action = "Imported" if inserted else "Already imported"
            print(f"{action} {ascii(data['demo']['id'])}: {_round_count(len(data['rounds']))}.")
        else:
            if not path.is_file():
                raise ValueError(f"Database not found: {path}. Run 'bobby ingest' first.")
            with closing(store.connect(str(path), read_only=True)) as conn:
                report = store.report(conn, map_name=args.map_name, side=args.side, site=args.site,
                                      round_numbers=args.round_numbers)
            print(json.dumps(report, indent=2) if args.json else render(report))
    except (OSError, ValueError, sqlite3.Error, OverflowError) as exc:
        print(f"bobby: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
