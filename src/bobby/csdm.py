"""CS2 match JSON adapters for AkiVer's Manager 3.21 and Analyzer 1.16.

Manager: src/node/database/json/fetch-matches-for-json-export.ts and
src/common/types/{round,player-economy,bomb-planted}.ts in akiver/cs-demo-manager.
Analyzer: pkg/api/{match,round,player_economy,bomb_planted}.go in
akiver/cs-demo-analyzer. Analyzer.currentTick() uses GameState().IngameTick().
Neither checksum is the full demo SHA-256 used by the raw replay adapter.
"""

import json
from pathlib import Path
import re


_MAX_BYTES = 64 * 1024 * 1024
_SIDES = {2: "T", 3: "CT"}


def _steam_id(value):
    # The analyzer writes uint64 numbers; Manager preserves them as strings.
    if type(value) is int:
        value = str(value)
    if not isinstance(value, str) or not re.fullmatch(r"[1-9][0-9]{0,19}", value) or int(value) >= 2**64:
        raise ValueError("CSDM needs exact positive Steam IDs (no floats or anonymous bots)")
    return value


def _integer(row, field):
    value = row.get(field)
    if type(value) is not int or not 0 <= value < 2**63:
        raise ValueError(f"Invalid CSDM integer: {field}")
    return value


def _rows(match, key):
    records = match.get(key)
    if not isinstance(records, list):
        raise ValueError(f"CSDM requires a {key} array")
    for row in records:
        if not isinstance(row, dict) or row.get("matchChecksum", match["checksum"]) != match["checksum"]:
            raise ValueError(f"Invalid or mismatched CSDM {key} row")
        yield row


def _convert(match):
    if not isinstance(match, dict) or match.get("game") != "CS2":
        raise ValueError("Expected one CS2 match exported by CS Demo Manager or Analyzer")
    checksum, map_name = match.get("checksum"), match.get("mapName")
    if not isinstance(checksum, str) or not re.fullmatch(r"[a-fA-F0-9]{1,16}", checksum):
        raise ValueError("Missing or invalid CSDM checksum")
    if not isinstance(map_name, str) or not map_name.strip():
        raise ValueError("Missing CSDM mapName")
    if ("playersEconomies" in match) == ("playerEconomies" in match):
        raise ValueError("Expected exactly one CSDM playersEconomies or Analyzer playerEconomies array")
    desktop = "playersEconomies" in match
    economies, identity = (("playersEconomies", "playerSteamId") if desktop
                           else ("playerEconomies", "steamId"))

    rounds, sides, official_end = {}, {}, {}
    for row in _rows(match, "rounds"):
        number = _integer(row, "number")
        start, end = _integer(row, "startTick"), _integer(row, "endTick")
        if not number or number in rounds or end < start:
            raise ValueError(f"Invalid or duplicate CSDM round {number}")
        rounds[number] = {
            "number": number, "start_tick": start, "end_tick": end, "tick_clock": "csdm:ingame",
            "appearances": [], "routes": [], "plant": None,
        }
        sides[number] = {}
        official_end[number] = row.get("endOfficiallyTick")
    if not rounds:
        raise ValueError("No CSDM rounds")

    # Coaches can have economy rows without being in the active roster.
    # Do not use the match's static team assignment to infer a player's side.
    roster = None
    if "players" in match:
        if desktop:
            roster = {_steam_id(row.get("steamId")) for row in _rows(match, "players")}
        elif isinstance(match["players"], dict):
            roster = {_steam_id(key) for key in match["players"]}
        else:
            raise ValueError("Expected Analyzer players keyed by Steam ID")
    for row in _rows(match, economies):
        number, side = _integer(row, "roundNumber"), _integer(row, "playerSide")
        player = _steam_id(row.get(identity))
        if number not in rounds or side not in _SIDES:
            raise ValueError(f"Unknown CSDM economy round or side: {number}, {side}")
        if roster is not None and player not in roster:
            continue
        if player in sides[number]:
            raise ValueError(f"Duplicate CSDM player in round {number}")
        sides[number][player] = _SIDES[side]
        rounds[number]["appearances"].append({"player_id": player, "side": _SIDES[side]})
    if not all(sides.values()):
        raise ValueError("Missing CSDM roster evidence in one or more rounds")

    # A plant start, defuse or inferred destination is not a completed plant.
    for row in _rows(match, "bombsPlanted"):
        number, tick = _integer(row, "roundNumber"), _integer(row, "tick")
        # CS2 can record a plant after the round is won. Discard only events
        # in the documented post-score tail, never an arbitrary invalid tick.
        tail = official_end.get(number)
        if type(tail) is int and rounds[number]["end_tick"] < tick <= tail:
            continue
        player, site = _steam_id(row.get("planterSteamId")), row.get("site")
        rnd = rounds.get(number)
        if (rnd is None or rnd["plant"] is not None or site not in ("A", "B")
                or sides[number].get(player) != "T" or not rnd["start_tick"] <= tick <= rnd["end_tick"]):
            raise ValueError(f"Invalid or duplicate CSDM plant in round {number}")
        rnd["plant"] = {"player_id": player, "site": site, "tick": tick}
    return {"demo": {"id": "csdm:" + checksum.lower(), "map_name": map_name},
            "rounds": [rounds[n] for n in sorted(rounds)]}


def load_csdm(path: str | Path) -> dict:
    """Import a single match. Positions are not needed; route evidence stays unknown."""
    with Path(path).open("rb") as stream:
        data = stream.read(_MAX_BYTES + 1)
    if len(data) > _MAX_BYTES:
        raise ValueError("CSDM JSON exceeds 64 MiB; export without positions (-format=json only)")
    return _convert(json.loads(data))
