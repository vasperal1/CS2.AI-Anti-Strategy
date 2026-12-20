"""Local adapter boundary. No database writes or network access.

CS2DF: https://github.com/Starfie1d1272/cs2-demo-format/blob/main/docs/field-contract.md
Raw: https://github.com/LaihoE/demoparser/tree/main/examples/find_bomb_site
An absent route row means unknown, not a reviewed negative. Optional Mirage
observations describe sampled callout presence, never a team's intended site.
"""

from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile
from zlib import error as ZlibError


def _hash(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _round(number, start, end, appearances):
    if (any(type(v) is not int for v in (number, start, end))
            or number < 1 or not 0 <= start <= end):
        raise ValueError("Invalid round number or tick range")
    if not appearances or len({a["player_id"] for a in appearances}) != len(appearances):
        raise ValueError(f"Missing or duplicate player identities in round {number}")
    return {"number": number, "start_tick": start, "end_tick": end, "tick_clock": "demo",
            "appearances": appearances, "routes": [], "plant": None}


def _plant(rnd, player, site, tick):
    if (rnd["plant"] is not None or site not in ("A", "B")
            or type(tick) is not int or not rnd["start_tick"] <= tick <= rnd["end_tick"]
            or {"player_id": player, "side": "T"} not in rnd["appearances"]):
        raise ValueError(f"Ambiguous or invalid completed plant in round {rnd['number']}")
    rnd["plant"] = {"player_id": player, "site": site, "tick": tick}


def _stop(rnd):
    # Exclusive upper bound: never count after-round or same-tick/post-plant visits.
    return rnd["plant"]["tick"] if rnd["plant"] else rnd["end_tick"] + 1


def _visit(rnd, player, ticks, step):
    """First run of >=2 consecutive positive samples; never bridge gaps."""
    first = last = None
    for tick in ticks:
        if last is None or tick != last + step:
            if first != last:
                break
            first = tick
        last = tick
    if first != last:
        rnd["routes"].append({"player_id": player, "site": "B", "status": "observed",
                              "start_tick": first, "end_tick": last})


def _member(archive, name, limit=8):
    # Never extract user-supplied archive paths. Only read the small required
    # projections, plus the replay when the user explicitly asks for it.
    if not isinstance(name, str) or archive.namelist().count(name) != 1:
        raise ValueError(f"Missing or duplicate CS2DF member: {name!r}")
    member = archive.getinfo(name)
    if member.file_size > limit * 1024 * 1024 or member.flag_bits & 1:
        raise ValueError(f"Encrypted or oversized CS2DF member: {name!r}")
    return json.loads(archive.read(member))


def _actor(players, index):
    if type(index) is not int or not 0 <= index < len(players):
        raise ValueError(f"Invalid CS2DF player index: {index!r}")
    return players[index]


def _replay(replay, rounds, freezes):
    labels = replay["placeDict"]
    if not isinstance(labels, list) or not isinstance(replay["rounds"], list):
        raise ValueError("Invalid CS2DF replay place dictionary")
    apartments = {i for i, name in enumerate(labels) if name == "Apartments"}
    seen = set()
    for block in replay["rounds"]:
        number = block["roundNumber"]
        rnd = rounds[number]
        first, step, count = block["startTick"], block["tickStep"], block["frameCount"]
        if (any(type(v) is not int for v in (number, first, step, count)) or step <= 0 or count < 0
                or first != freezes[number] or number in seen):
            raise ValueError(f"Invalid CS2DF replay timing for round {number}")
        seen.add(number)
        tracked = set()
        for track in block["players"]:
            idx = track["playerIndex"]
            actor = _actor(rnd["appearances"], idx)
            if idx in tracked or any(
                not isinstance(track[k], list) or len(track[k]) != count or
                any(type(v) is not int for v in track[k]) for k in ("place", "flags")
            ):
                raise ValueError(f"Invalid CS2DF replay track for round {number}")
            tracked.add(idx)
            if actor["side"] == "T":
                ticks = (first + i * step for i, (label, flags) in
                         enumerate(zip(track["place"], track["flags"]))
                         if first + i * step < _stop(rnd) and flags & 1 and label in apartments)
                _visit(rnd, actor["player_id"], ticks, step)


def _cs2df(path, infer):
    """Project the consumed v3 fields, not a full upstream schema validator."""
    with ZipFile(path) as archive:
        manifest = _member(archive, "manifest.json", 1)
        if manifest["schemaVersion"] not in ("cs2-demo-format/3.0", "cs2-demo-format/3.1"):
            raise ValueError("Expected CS2 Demo Format version 3.0 or 3.1")
        files = manifest["files"]
        map_name = manifest["mapName"]
        digest = manifest["demo"]["hash"]
        if digest is None:
            digest = "zip:" + _hash(path)
        elif not re.fullmatch(r"[a-fA-F0-9]{64}", digest):
            raise ValueError("Invalid CS2DF demo SHA-256")
        players = _member(archive, files["players"])
        if not isinstance(players, list) or not all(
            re.fullmatch(r"[0-9]{17}", p["steamId64"]) and p["teamKey"] in ("teamA", "teamB")
            for p in players
        ):
            raise ValueError("Invalid CS2DF player identity or team")
        rounds, freezes = {}, {}
        for row in _member(archive, files["rounds"]):
            n = row["roundNumber"]
            if n in rounds or {row["teamASide"], row["teamBSide"]} != {"t", "ct"}:
                raise ValueError(f"Duplicate round or invalid CS2DF sides: {n}")
            # v3 uses the full indexed roster and round-specific team side map.
            appearances = [{"player_id": p["steamId64"], "side": row[p["teamKey"] + "Side"].upper()}
                           for p in players]
            rounds[n] = _round(n, row["startTick"], row["endTick"], appearances)
            if infer:
                freezes[n] = row["freezeEndTick"]
                if type(freezes[n]) is not int or not row["startTick"] <= freezes[n] <= row["endTick"]:
                    raise ValueError(f"Invalid freeze end tick for round {n}")
        bombs = _member(archive, files["bombs"])
        if not rounds or not isinstance(bombs, list):
            raise ValueError("Expected CS2DF rounds and bomb event array")
        for event in bombs:
            if event["type"] == "planted":
                if type(event["roundNumber"]) is not int:
                    raise ValueError("Invalid planted round number")
                player = _actor(players, event["actorIndex"])
                site = {"a": "A", "b": "B"}.get(event["site"])
                _plant(rounds[event["roundNumber"]], player["steamId64"], site, event["tick"])
        if infer:
            if map_name != "de_mirage" or "replay" not in files:
                raise ValueError("Mirage Apartments requires a de_mirage ZIP with replay data")
            _replay(_member(archive, files["replay"], 64), rounds, freezes)
    return {"demo": {"id": digest.lower(), "map_name": map_name}, "rounds": list(rounds.values())}


def _live_windows(events):
    # A pre-match knife round and the scored game can both be "round 1".
    # Use the final match boundary, and the counter at freeze end (not round
    # end, where parser versions differ by one). Reject unresolved restarts.
    boundary = max((e["tick"] for e in events.get("begin_new_match", [])), default=0)
    starts = sorted(e["tick"] for e in events.get("round_start", []))
    freezes = sorted((e for e in events.get("round_freeze_end", [])
                      if e["tick"] >= boundary and e["is_warmup_period"] is False),
                     key=lambda e: e["tick"])
    ends = sorted(e["tick"] for e in events.get("round_end", [])
                  if e["is_warmup_period"] is False)
    seen = set()
    for i, event in enumerate(freezes):
        freeze = event["tick"]
        number = int(event["total_rounds_played"]) + 1
        start = max((t for t in starts if t <= freeze), default=freeze)
        end = next((t for t in ends if t >= freeze), None)
        if end is None or any(freeze < t <= end for t in starts):
            continue  # partial round or cancelled before a result
        if number in seen or (i + 1 < len(freezes) and freezes[i + 1]["tick"] <= end):
            raise ValueError(f"Ambiguous raw round {number}; use a reviewed export")
        seen.add(number)
        yield number, start, freeze, end


def _dem(path, infer):
    try:
        from demoparser2 import DemoParser
        # Native conversion requires these, even if the parser itself imports.
        import pandas  # noqa: F401
        import pyarrow  # noqa: F401
        import polars  # noqa: F401
    except ImportError as exc:
        raise ValueError("Raw .dem requires demoparser2 and its dependencies; "
                         "install with python -m pip install demoparser2==0.42.2") from exc
    with path.open("rb") as src:
        if src.read(8) != b"PBDEMS2\x00":
            raise ValueError("Expected an uncompressed CS2 PBDEMS2 demo")
    parser = DemoParser(str(path))
    map_name = parser.parse_header()["map_name"]
    if infer and map_name != "de_mirage":
        raise ValueError("Mirage Apartments requires a de_mirage demo")
    events = {name: frame.to_dict("records") for name, frame in parser.parse_events(
        ["begin_new_match", "round_start", "round_freeze_end", "round_end", "bomb_planted"],
        player=["last_place_name"], other=["is_warmup_period", "total_rounds_played"])}
    windows = list(_live_windows(events))
    if not windows:
        raise ValueError("No complete live rounds found in raw demo")
    snapshots = defaultdict(list)
    sides = {2: "T", 3: "CT"}
    for row in parser.parse_ticks(["team_num"], ticks=[w[2] for w in windows]).itertuples():
        if row.team_num in sides:
            if not row.steamid:
                raise ValueError("Unidentified player in raw demo; use a reviewed export")
            snapshots[row.tick].append({"player_id": str(row.steamid), "side": sides[row.team_num]})
    rounds, sample_round = [], {}
    for number, start, freeze, end in windows:
        rnd = _round(number, start, end, snapshots[freeze])
        rounds.append(rnd)
        for event in events.get("bomb_planted", []):
            if freeze <= event["tick"] <= end:
                # "site" is a map-dependent entity ID; use the planter's place.
                site = {"BombsiteA": "A", "BombsiteB": "B"}.get(event["user_last_place_name"])
                _plant(rnd, str(event["user_steamid"]), site, event["tick"])
        if infer:
            sample_round.update(dict.fromkeys(range(freeze, _stop(rnd), 8), number))
    if sample_round:
        samples = parser.parse_ticks(["team_num", "is_alive", "last_place_name"],
                                     ticks=sorted(sample_round))
        hits = defaultdict(list)
        for row in samples.itertuples():
            if row.team_num == 2 and row.is_alive and row.last_place_name == "Apartments":
                hits[sample_round[row.tick], str(row.steamid)].append(row.tick)
        for rnd in rounds:
            for actor in rnd["appearances"]:
                if actor["side"] == "T":
                    pid = actor["player_id"]
                    _visit(rnd, pid, sorted(set(hits[rnd["number"], pid])), 8)
    return {"demo": {"id": _hash(path), "map_name": map_name}, "rounds": rounds}


def load_input(path, format="auto", *, mirage_apartments=False):
    """Read one source. Canonical JSON is type-checked by the ingest layer."""
    path = Path(path)
    if format == "auto":
        format = ("csdm" if path.name.lower().endswith(".csdm.json") else
                  {".zip": "cs2df", ".dem": "demoparser2", ".json": "json"}.get(path.suffix.lower()))
    if mirage_apartments and format not in ("cs2df", "demoparser2"):
        raise ValueError("Mirage Apartments requires demoparser2 or a CS2DF ZIP")
    if format == "json":
        return json.loads(path.read_text(encoding="utf-8-sig"))
    if format == "csdm":
        from .csdm import load_csdm
        return load_csdm(path)
    if format == "awpy":
        from .awpy_source import read_awpy_demo
        return read_awpy_demo(path)
    if format == "cs2df":
        try:
            return _cs2df(path, mirage_apartments)
        except (BadZipFile, ZlibError, KeyError, TypeError, IndexError, RuntimeError, EOFError) as exc:
            raise ValueError(f"Invalid or incomplete CS2DF ZIP: {exc}") from exc
    if format == "demoparser2":
        try:
            return _dem(path, mirage_apartments)
        except (OSError, ValueError):
            raise
        except BaseException as exc:
            # Rust panics are wrapped by PyO3 in a BaseException subclass.
            if not isinstance(exc, Exception) and type(exc).__name__ != "PanicException":
                raise
            raise ValueError(f"Could not parse raw CS2 demo: {exc}") from exc
    raise ValueError("Unsupported input format; expected .json, .csdm.json, .zip, or .dem")
