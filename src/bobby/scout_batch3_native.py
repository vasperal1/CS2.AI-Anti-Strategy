"""Private bridge from the unchanged, cached native smoke-detonation read.

Lowercase x/y/z are effect coordinates. Attached player coordinates, location,
throw/releases, trajectories and inferred sites do not enter this bridge.
"""

from collections import Counter
from math import isfinite

SOURCE = "smokegrenade_detonate"
REQUIRED_COLUMNS = frozenset(("tick", "user_steamid", "entityid", "x", "y", "z"))
MAX_STREAM_ROWS = 16_000
MAX_ROUND_LANDINGS = 64
MAX_EVENT_INT = (1 << 31) - 1
_SIDES = {2: "T", 3: "CT"}


def _integer(value, cap=MAX_EVENT_INT):
    return type(value) is int and 0 <= value <= cap


def _event_integer(value, cap=MAX_EVENT_INT):
    """Normalize small pandas-unboxed integer fields, never actor IDs or round metadata."""
    if _integer(value, cap):
        return value
    if isinstance(value, float) and isfinite(value) and 0 <= value <= cap and value.is_integer():
        return int(value)
    return None


def _xyz(value):
    if type(value) not in (int, float):
        return False
    try:
        return isfinite(value)
    except OverflowError:
        return False


def _actor(value):
    if type(value) is int:
        return str(value) if 0 < value < 2**64 else None
    if (isinstance(value, str) and 0 < len(value) <= 20 and value.isascii()
            and value.isdecimal() and str(int(value)) == value and 0 < int(value) < 2**64):
        return value
    return None


def cached_native_smokes(event_batches, single_events):
    """Read only successful prior query results; never invoke a decoder."""
    candidates = []
    for names, tables in event_batches.items():
        if SOURCE not in names or not isinstance(tables, (list, tuple)):
            continue
        for pair in tables:
            if isinstance(pair, (list, tuple)) and len(pair) == 2 and pair[0] == SOURCE:
                candidates.append(pair[1])
    if SOURCE in single_events:
        candidates.append(single_events[SOURCE])
    if len(candidates) != 1:
        return None
    try:
        [frame] = candidates
        if len(frame) > MAX_STREAM_ROWS or not REQUIRED_COLUMNS <= set(frame.columns):
            return None
        rows = frame.to_dict("records")
        return rows if isinstance(rows, list) and len(rows) <= MAX_STREAM_ROWS else None
    except Exception:
        return None


def native_landing_packet(rows, roster, window, map_key):
    freeze, end, rate = (window.get(key) for key in ("freezeEndTick", "roundEndTick", "tickRate"))
    bounds_ok = (_integer(freeze) and _integer(end) and rate in (32,64,128)
                 and type(rate) is int and freeze < end and end - freeze <= 600 * rate)
    upper = min(freeze + 25 * rate, end - 1) if bounds_ok else None
    coverage = {"source": SOURCE, "status": "unavailable", "reason": "unsupported_round_or_map",
                "windowStartTick": freeze if bounds_ok else None, "windowEndTick": upper}
    result = {"coverage": coverage, "landings": []}
    if (not bounds_ok or map_key != "de_mirage" or window.get("roundPhase") != "regulation_buy"
            or not _integer(window.get("roundNumber"), 24) or window["roundNumber"] not in range(2,25)
            or window["roundNumber"] == 13 or window.get("scoreEndTick") != end):
        return result
    if not isinstance(rows, list) or len(rows) > MAX_STREAM_ROWS:
        coverage["reason"] = "native_smoke_stream_unavailable"
        return result

    appearances = Counter()
    sides = {}
    for actor in roster:
        if not isinstance(actor, dict):
            coverage["reason"] = "historical_roster_unverified"
            return result
        pid, side = _actor(actor.get("id")), actor.get("side")
        if pid is None or side not in ("T", "CT"):
            coverage["reason"] = "historical_roster_unverified"
            return result
        appearances[pid] += 1
        sides[pid] = side
    if Counter(sides.values()) != {"T": 5, "CT": 5} or any(value != 1 for value in appearances.values()):
        coverage["reason"] = "historical_roster_unverified"
        return result

    valid, counts, partial = [], Counter(), False
    for ordinal, row in enumerate(rows):
        tick = _event_integer(row.get("tick")) if isinstance(row, dict) else None
        if tick is None:
            partial = True  # An unclocked event might belong to any round.
            continue
        if not freeze <= tick <= upper:
            continue
        actor, entity = _actor(row.get("user_steamid")), _event_integer(row.get("entityid"), cap=65535)
        identity_ok = entity is not None and entity > 0
        if identity_ok:
            # An invalid twin poisons the same native receipt, not just the
            # denominator. Never prefer a well-formed competing row.
            counts[tick, entity] += 1
        xyz = tuple(row.get(axis) for axis in "xyz")
        native_side = row.get("user_team_num")
        if (actor not in sides or not identity_ok
                or any(not _xyz(axis) for axis in xyz) or not any(axis != 0 for axis in xyz)
                or ("is_warmup_period" in row and row["is_warmup_period"] is not False)
                or ("is_match_started" in row and row["is_match_started"] is not True)
                or ("total_rounds_played" in row
                    and _event_integer(row["total_rounds_played"], cap=24) != window["roundNumber"] - 1)
                or (native_side is not None and _SIDES.get(_event_integer(native_side)) != sides.get(actor))):
            partial = True
            continue
        valid.append({"id": f"{SOURCE}:{ordinal}", "source": SOURCE, "sourceOrdinal": ordinal,
                      "tick": tick, "actorId": actor, "side": sides[actor], "kind": "smoke",
                      "world": dict(zip("xyz", xyz, strict=True)), "coordinateSource": "native_effect_xyz",
                      "actorSource": "native_user_steamid_historical_freeze_roster",
                      "_entity": entity})
        if len(valid) > MAX_ROUND_LANDINGS:
            coverage["reason"] = "landing_window_limit"
            return result
    rows = []
    for landing in valid:
        entity = landing.pop("_entity")
        if counts[landing["tick"], entity] == 1:
            rows.append(landing)
        else:
            partial = True
    coverage.update(status="partial" if partial else "complete",
                    reason="incomplete_or_ambiguous_native_smokes" if partial else None)
    result["landings"] = sorted(rows, key=lambda row: (row["tick"], row["sourceOrdinal"]))
    return result
