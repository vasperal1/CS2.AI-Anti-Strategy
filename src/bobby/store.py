"""Store canonical CS2 observations and report round-level, replayable evidence."""

from collections import Counter
from collections.abc import Iterable
from itertools import groupby
from pathlib import Path
import sqlite3


# Only these trusted identifiers are interpolated into SQL; values are always bound.
_COLUMNS = {
    "demo": "id, map_name",
    "round": "demo_id, number, start_tick, end_tick, tick_clock",
    "appearance": "demo_id, round_number, player_id, side",
    "route_observation": "demo_id, round_number, player_id, site, status, start_tick, end_tick",
    "plant": "demo_id, round_number, player_id, site, tick",
}


def connect(path: str | Path, *, read_only: bool = False) -> sqlite3.Connection:
    """Open a Bobby database. Read-only mode never creates or initializes a file."""
    if read_only:
        uri = Path(path).resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
    else:
        conn = sqlite3.connect(path)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        if not read_only:
            conn.executescript(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
        return conn
    except BaseException:
        conn.close()
        raise


def _text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a nonempty string")
    return value


def _integer(value, field):
    # SQLite otherwise silently accepts numeric strings and bools as integers.
    if type(value) is not int or not 0 <= value < 2**63:
        raise ValueError(f"{field} must be a nonnegative SQLite integer")
    return value


def _records(value, field, *, empty=False):
    if not isinstance(value, list) or (not empty and not value):
        raise ValueError(f"{field} must be a {'nonempty ' if not empty else ''}list")
    if not all(isinstance(record, dict) for record in value):
        raise ValueError(f"{field} must contain objects")
    return value


def _canonical_rows(payload):
    """Validate JSON types before SQLite affinity can hide a malformed import."""
    if not isinstance(payload, dict) or not isinstance(payload.get("demo"), dict):
        raise ValueError("Expected an object containing a demo object")
    demo = payload["demo"]
    demo_id = _text(demo.get("id"), "demo.id")
    rows = {table: [] for table in _COLUMNS}
    rows["demo"].append((demo_id, _text(demo.get("map_name"), "demo.map_name")))
    for rnd in _records(payload.get("rounds"), "rounds"):
        number = _integer(rnd.get("number"), "round.number")
        start = _integer(rnd.get("start_tick"), "round.start_tick")
        end = _integer(rnd.get("end_tick"), "round.end_tick")
        clock = _text(rnd.get("tick_clock", "demo"), "round.tick_clock")
        if number == 0 or end < start:
            raise ValueError(f"Invalid round number or window: round {number}")
        key = (demo_id, number)
        rows["round"].append((*key, start, end, clock))
        players = {}
        for actor in _records(rnd.get("appearances"), "appearances"):
            player = _text(actor.get("player_id"), "appearance.player_id")
            side = actor.get("side")
            if side not in ("T", "CT") or player in players:
                raise ValueError(f"Invalid side or duplicate player in round {number}: {player}")
            players[player] = side
            rows["appearance"].append((*key, player, side))

        for route in _records(rnd.get("routes"), "routes", empty=True):
            player = _text(route.get("player_id"), "route.player_id")
            site, status = route.get("site"), route.get("status")
            if player not in players or site not in ("A", "B"):
                raise ValueError(f"Unknown player or invalid route site in round {number}")
            if status not in ("observed", "not_observed", "unknown"):
                raise ValueError(f"Invalid route status in round {number}")
            first, last = route.get("start_tick"), route.get("end_tick")
            if status == "observed" or first is not None or last is not None:
                first = _integer(first, "route.start_tick")
                last = _integer(last, "route.end_tick")
                if not start <= first <= last <= end:
                    raise ValueError(f"Invalid route window in round {number}")
            rows["route_observation"].append((*key, player, site, status, first, last))

        plant = rnd.get("plant")
        if plant is not None:
            if not isinstance(plant, dict):
                raise ValueError("plant must be an object or null")
            player = _text(plant.get("player_id"), "plant.player_id")
            tick = _integer(plant.get("tick"), "plant.tick")
            site = plant.get("site")
            if players.get(player) != "T" or site not in ("A", "B") or not start <= tick <= end:
                raise ValueError(f"Invalid plant player, site or tick in round {number}")
            rows["plant"].append((*key, player, site, tick))
    return rows


def _matches(conn, demo_id, rows):
    # Compare the actual facts, not serialized input order or a cached digest.
    for table, columns in _COLUMNS.items():
        key = "id" if table == "demo" else "demo_id"
        query = f'SELECT {columns} FROM "{table}" WHERE {key} = ?'
        existing = Counter(tuple(row) for row in conn.execute(query, (demo_id,)))
        if existing != Counter(rows[table]):
            return False
    return True


def ingest(conn: sqlite3.Connection, payload: dict) -> bool:
    """Insert atomically; return False for an exact repeat. Never overwrite a demo."""
    rows = _canonical_rows(payload)
    demo_id = rows["demo"][0][0]
    # A savepoint also protects callers' independent, not-yet-committed work.
    conn.execute("SAVEPOINT bobby_import")
    try:
        exists = conn.execute("SELECT 1 FROM demo WHERE id = ?", (demo_id,)).fetchone() is not None
        if exists:
            if not _matches(conn, demo_id, rows):
                raise ValueError(f"Conflicting data for existing demo {demo_id!r}")
        else:
            players = {row[2] for row in rows["appearance"]}
            conn.executemany(
                "INSERT INTO player(id) VALUES (?) ON CONFLICT(id) DO NOTHING",
                ((player,) for player in sorted(players)),
            )
            for table, columns in _COLUMNS.items():
                marks = ", ".join("?" for _ in columns.split(","))
                conn.executemany(f'INSERT INTO "{table}" ({columns}) VALUES ({marks})', rows[table])
        conn.execute("RELEASE bobby_import")
    except BaseException:
        conn.execute("ROLLBACK TO bobby_import")
        conn.execute("RELEASE bobby_import")
        raise
    return not exists


_EVIDENCE = """
SELECT d.id AS demo_id, d.map_name, r.number AS round_number,
       r.tick_clock, r.start_tick, r.end_tick, a.player_id,
       o.status, o.start_tick AS route_start, o.end_tick AS route_end,
       p.player_id AS planter, p.site AS plant_site, p.tick AS plant_tick
FROM demo AS d
JOIN "round" AS r ON r.demo_id = d.id
JOIN appearance AS a ON a.demo_id = d.id AND a.round_number = r.number
LEFT JOIN route_observation AS o
    ON o.demo_id = d.id AND o.round_number = r.number AND o.player_id = a.player_id
   AND o.site = :site
LEFT JOIN plant AS p ON p.demo_id = d.id AND p.round_number = r.number
WHERE a.side = :side AND (:map_name IS NULL OR d.map_name = :map_name)
ORDER BY d.id, r.number, a.player_id
"""


def _round_evidence(records, site):
    first = records[0]
    routes = [
        {"player_id": record["player_id"], "status": record["status"] or "unknown",
         "start_tick": record["route_start"], "end_tick": record["route_end"]}
        for record in records
    ]
    starts = [route["start_tick"] for route in routes if route["status"] == "observed"]
    if starts:
        status = "observed"
    elif all(route["status"] == "not_observed" for route in routes):
        status = "not_observed"
    else:
        status = "unknown"

    plant = None
    if first["planter"] is not None:
        plant = {"player_id": first["planter"], "site": first["plant_site"], "tick": first["plant_tick"]}
    # The observation must begin earlier. A tied tick cannot establish ordering.
    then_plant = bool(starts and plant and plant["site"] == site and min(starts) < plant["tick"])
    return {
        **{key: first[key] for key in ("demo_id", "map_name", "round_number", "tick_clock",
                                      "start_tick", "end_tick")},
        "status": status, "routes": routes, "plant": plant, "observed_then_plant": then_plant,
    }


def report(
    conn: sqlite3.Connection,
    map_name: str | None = None,
    side: str = "T",
    site: str = "B",
    round_numbers: Iterable[int] | None = None,
) -> dict:
    """Count rounds, never players. Missing routes are not negative evidence.

    Eligibility requires a recorded appearance on the selected side. If supplied,
    round_numbers selects those exact numbers in each matching demo, without
    inferring a buy type. Site plants are T outcomes regardless of the selected
    side. A temporal match does not establish player intent or cause and effect.
    """
    if side not in ("T", "CT") or site not in ("A", "B"):
        raise ValueError("Expected side T or CT and site A or B")
    if map_name is not None:
        _text(map_name, "map_name")
    selected = None
    if round_numbers is not None:
        if not isinstance(round_numbers, Iterable) or isinstance(round_numbers, (str, bytes)):
            raise ValueError("round_numbers must be an iterable of positive integers")
        selected = {_integer(number, "round number") for number in round_numbers}
        if 0 in selected:
            raise ValueError("Round numbers must be positive")
    filters = {"map_name": map_name, "side": side, "site": site}
    cur = conn.cursor()
    cur.row_factory = sqlite3.Row
    records = cur.execute(_EVIDENCE, filters)
    by_round = groupby(records, key=lambda row: (row["demo_id"], row["round_number"]))
    evidence = [
        _round_evidence(list(group), site)
        for (_, number), group in by_round
        if selected is None or number in selected
    ]
    counts = Counter(item["status"] for item in evidence)
    if selected is not None:
        filters["round_numbers"] = sorted(selected)
    return {
        **filters,
        "eligible_rounds": len(evidence),
        "classified_rounds": len(evidence) - counts["unknown"],
        "unknown_rounds": counts["unknown"],
        "observed_rounds": counts["observed"],
        "not_observed_rounds": counts["not_observed"],
        "site_plants": sum(1 for e in evidence if e["plant"] and e["plant"]["site"] == site),
        "observed_then_plant": sum(e["observed_then_plant"] for e in evidence),
        "evidence": evidence,
    }
