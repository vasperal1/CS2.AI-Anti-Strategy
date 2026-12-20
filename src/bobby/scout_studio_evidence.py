"""Deterministic evidence metadata for Studio exports and the separate dataset store."""

from collections import Counter
from collections.abc import Mapping
import re

_SIDES = ("CT", "T")
_STATES = frozenset(("unknown", "unavailable", "partial", "observed"))
_PLAYER_ALIAS = re.compile(r"(?:player-|p)(10|[1-9])\Z", re.I)


def _mapping(value):
    return value if isinstance(value, Mapping) else {}


def _rows(value):
    return value if isinstance(value, (tuple, list)) else ()


def status_for_player_states(value):
    """Distinguish unknown, absent, partial and observed rather than filling null fields."""
    value = _mapping(value)
    status = value.get("status")
    if not isinstance(status, str) or status not in _STATES:
        return "unknown"
    if status == "observed":
        players = value.get("players")
        if isinstance(players, (tuple, list)) and (not players or any(
            not isinstance(player, Mapping) or any(v is None for v in player.values())
            for player in players
        )):
            return "partial"
    return status


def combine_player_states(values):
    values = {status_for_player_states(value) for value in values}
    if values == {"observed"}:
        return "observed"
    if "partial" in values or "observed" in values:
        return "partial"
    if "unavailable" in values:
        return "unavailable"
    return "unknown"


def _checked_alive_counts(value):
    value = _mapping(value)
    counts = tuple(value.get(side) for side in _SIDES)
    return counts if all(type(count) is int and 0 <= count <= 5 for count in counts) else None


def _counts_from_states(states):
    sides, seen = Counter(), set()
    alive_sides = Counter()
    for row in _rows(_mapping(states).get("players")):
        row = _mapping(row)
        side, alive, player = row.get("side"), row.get("is_alive"), row.get("player")
        alias = _PLAYER_ALIAS.fullmatch(player) if isinstance(player,str) else None
        if not alias or side not in _SIDES or type(alive) is not bool:
            return None
        number = int(alias.group(1))
        if number in seen or side != ("CT" if number <= 5 else "T"):
            return None
        seen.add(number)
        sides[side] += 1
        alive_sides[side] += int(alive)
    if len(seen) == 10 and all(sides[side] == 5 for side in _SIDES):
        return tuple(alive_sides[side] for side in _SIDES)
    return None


def evidence_flags(evidence, annotations=(), *, zones_attested=None):
    evidence = _mapping(evidence)
    annotations = [_mapping(item) for item in annotations]
    plant = _mapping(evidence.get("plant"))
    tick = plant.get("tick")
    status = plant.get("status")
    freeze, end = evidence.get("freeze_end_tick"), evidence.get("round_end_tick")
    possible = set()
    if (type(tick) is int and tick >= 0 and status in (None, "observed")
            and (type(freeze) is not int or freeze <= tick)
            and (type(end) is not int or tick <= end)):
        for value in (plant.get("alive_counts"), plant.get("alive"),
                      evidence.get("alive_counts_at_plant"),
                      {"CT":plant.get("ct_alive"), "T":plant.get("t_alive")}):
            counts = _checked_alive_counts(value)
            if counts is not None:
                possible.add(counts)
        # Explicit exact plant telemetry takes precedence over attached snapshots.
        # A set with a conflicting annotation cannot invalidate known plant evidence.
        if not possible:
            for item in annotations:
                if type(item.get("tick")) is int and item["tick"] == tick:
                    states = item.get("player_states")
                    if status_for_player_states(states) in ("observed", "partial"):
                        counts = _counts_from_states(states)
                        if counts is not None:
                            possible.add(counts)
    mop_up = None
    if len(possible) == 1:
        ct, t = possible.pop()
        mop_up = (ct <= 1 and t >= 4) or (t <= 1 and ct >= 4)
    zones = any(isinstance(item,Mapping) and item for item in _rows(evidence.get("zone_timings")))
    if zones_attested is False:
        zones = False
    observed_states = [item["player_states"] for item in annotations if item.get("player_states") is not None]
    if evidence.get("player_states") is not None:
        observed_states.append(evidence["player_states"])
    return {"is_mop_up_at_plant":mop_up, "has_zone_timings":zones,
            "player_states_status":combine_player_states(observed_states)}
