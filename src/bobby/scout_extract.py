"""Local exact-tick Scout Room evidence for supported regulation pistols.

The +5-second observation is a snapshot of native labels, not a held setup,
team intent, or a validation of game-map geometry.
"""

from collections import Counter, defaultdict
from importlib.metadata import version
import math
from pathlib import Path

from .adapters import _hash
from .scout_contacts import _EVENT_PROPERTIES, contact_events, select_contacts
from .scout_flash import bind_opening_flash_moments, plan_opening_flashes
from .scout_saved_rules import capture_active, remember_native_round, remember_setup, remember_tactical
from .scout_native_evidence import CapturedNativeEvents, MAX_STREAM_ROWS, NATIVE_STREAMS, TERMINALS, bomb_terminal
from .scout_map_profiles import alignment_reviewed, overview_profile, project_candidate
from .scout_plant import bind_plant, reserve_plant_pin, select_plant, snapshot_row
from .scout_player_states import STATE_PROPERTIES, collect_player_states


_EVENT_NAMES = ["begin_new_match", "round_start", "round_freeze_end", "round_end",
                "round_announce_last_round_half", "weapon_fire", "bomb_planted", *_EVENT_PROPERTIES]
_FLASH_IMPACT_EVENTS = ("flashbang_detonate", "player_blind")
_OPTIONAL_SCOUT_FRAMES = (*_FLASH_IMPACT_EVENTS, "bomb_planted")
_SIDES = {2: "T", 3: "CT"}
_PISTOLS = set("glock hkp2000 usp_silencer p250 elite tec9 fiveseven cz75a deagle revolver".split())
# Numeric origin/scale referenced to the 1024-pixel north-up overview.
# https://github.com/Starfie1d1272/Mizar/issues/30
# These are display extents, not geometry, map assets or verified build hashes.
_MAPS = {
    "de_dust2": ("Dust II", "dust2-world-northup-v1", -2476.0, 3239.0, 4.4),
    "de_mirage": ("Mirage", "mirage-world-northup-v1", -3230.0, 1713.0, 5.0),
    "de_ancient": ("Ancient", "ancient-world-northup-v1", -2953.0, 2164.0, 5.0),
}
_CANDIDATE_MAPS = {"de_anubis": "Anubis", "de_cache": "Cache"}
_CANDIDATE_PATCH = "14191"
SUPPORTED_MAPS = {**{key: values[0] for key, values in _MAPS.items()}, **_CANDIDATE_MAPS}
MAP_CAPABILITIES = {
    **{key: {"label": label, "events": True, "projectionMode": "schematic",
             "projectionId": projection, "projectionPatchFamily": None}
       for key, (label, projection, *_config) in _MAPS.items()},
    **{key: {"label": label, "events": True, "projectionMode": "coordinate_only",
             "projectionId": overview_profile(key).profile_id,
             "projectionPatchFamily": _CANDIDATE_PATCH}
       for key, label in _CANDIDATE_MAPS.items()},
}
_REFERENCE_PIXELS = 1024
_ALIASES = {
    "BombsiteA": "A Site", "BombsiteB": "B Site", "MidDoors": "Mid Doors", "BDoors": "B Doors",
    "TSpawn": "T Spawn", "CTSpawn": "CT Spawn", "CTMid": "CT Mid", "TopofMid": "Top Mid",
    "Middle": "Mid", "ShortStairs": "Short Stairs", "OutsideTunnel": "Outside Tunnels",
    "UpperTunnel": "Upper Tunnel", "LowerTunnel": "Lower Tunnel", "TunnelStairs": "Tunnel Stairs",
    "LongA": "Long A", "LongDoors": "Long Doors", "OutsideLong": "Outside Long",
    "UnderA": "Under A", "ExtendedA": "Extended A",
}


def _text(value):
    return value.strip() if isinstance(value, str) and value.strip() else None


def _finite(value):
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _pid(value):
    token = str(value)
    return token if token.isascii() and token.isdecimal() and 0 < int(token) < 2**64 else None


def _tick(row):
    value = row.get("tick")
    if type(value) is not int or value < 0:
        raise ValueError("Demo parser returned an invalid tick")
    return value


def _live(row):
    return row.get("is_warmup_period") is False


def _result(row):
    # Some old exports use side numbers, newer event tables use side names.
    value = row.get("winner")
    return _SIDES.get(value) or (value if value in ("CT", "T") else None)


def _weapon(row):
    value = _text(row.get("weapon"))
    return value.lower().removeprefix("weapon_") if value else None


def _knife(value):
    return bool(value and (value.startswith("knife") or value.startswith("bayonet")))


def _round_lifecycle(events):
    """Keep native phase metadata separate from the scoring event ordinal."""
    starts = sorted(map(_tick, events.get("round_start", [])))
    freezes = sorted(filter(_live, events.get("round_freeze_end", [])), key=_tick)
    ends = sorted((r for r in events.get("round_end", []) if _live(r) and _result(r)), key=_tick)
    signals = [_tick(row) for row in events.get("begin_new_match", [])
               if row.get("is_warmup_period") is not True]
    # Knife events can themselves be non-warmup and report round 1. A
    # recording with no usable match marker cannot establish this identity.
    if not signals:
        raise ValueError("No live match-start marker; cannot verify the first regulation pistol")
    boundary = max(signals)
    fire = sorted((r for r in events.get("weapon_fire", []) if _live(r)), key=_tick)

    def completed(freeze_row):
        freeze = _tick(freeze_row)
        start = max((t for t in starts if t < freeze), default=None)
        end_row = next((r for r in ends if _tick(r) > freeze), None)
        if start is None or end_row is None:
            return None
        end = _tick(end_row)
        if any(freeze < t <= end for t in starts) or any(freeze < _tick(f) < end for f in freezes):
            return None
        return start, freeze, end, end_row

    return boundary, freezes, fire, completed


def _pistol_window(candidate, fire):
    start, freeze, end, frow, erow = candidate
    evidence = [r for r in fire if freeze <= _tick(r) <= end and _weapon(r) in _PISTOLS]
    if not evidence:
        raise ValueError("Regulation round has no recorded pistol fire; pistol not verified")
    return {
        "roundStartTick": start, "freezeEndTick": freeze, "roundEndTick": end,
        "parserEndRound": erow.get("round") if type(erow.get("round")) is int else None,
        "winnerSide": _result(erow), "firstPistolFireTick": _tick(evidence[0]),
        "firstPistolWeapon": _weapon(evidence[0]), "tickRate": _rate(frow, erow),
    }


def _select_first_pistol(events):
    """Pair round boundaries; never treat a displayed ordinal as identity."""
    boundary, freezes, fire, completed = _round_lifecycle(events)
    candidates = []
    previous = []
    for frow in freezes:
        bounds = completed(frow)
        if bounds is None:
            continue
        start, freeze, end, erow = bounds
        if end < boundary:
            fired = [_weapon(r) for r in fire if freeze <= _tick(r) <= end]
            if fired and all(_knife(name) for name in fired):
                previous.append({"roundStartTick": start, "freezeEndTick": freeze,
                                 "roundEndTick": end, "classification": "pre-match knife-only fire"})
            continue
        if freeze < boundary or start < boundary - 2 or frow.get("total_rounds_played") != 0:
            continue
        candidates.append((start, freeze, end, frow, erow))
    if len(candidates) != 1:
        raise ValueError("Could not isolate one complete first regulation round after the live start")
    return {
        **_pistol_window(candidates[0], fire),
        "liveMatchStartTick": boundary, "preMatchKnifeWindows": previous,
        "regulationHalf": 1, "roundNumber": 1,
    }


def _select_regulation_pistols(events):
    """Identify R13 from 12 completed rounds, not score captions or halfway by length.

    This is the event-only gate. The caller must separately require a stable
    5v5 roster and actual side swap at the candidate second-half freeze tick.
    """
    first = _select_first_pistol(events)
    boundary, freezes, fire, completed = _round_lifecycle(events)
    valid = [row for row in freezes if _tick(row) >= boundary]
    if len(valid) < 13:
        return [first], "Second regulation pistol unavailable: recording lacks 13 live freeze windows."
    first_thirteen = valid[:13]
    counters = [row.get("total_rounds_played") for row in first_thirteen]
    if counters != list(range(13)) or _tick(first_thirteen[0]) != first["freezeEndTick"]:
        return [first], "Second regulation pistol unverified: live round counters are not continuous."
    if any(row.get("is_overtime") is True or
           (_finite(n := row.get("overtime_playing")) and n > 0) for row in first_thirteen):
        return [first], "Second regulation pistol unverified: overtime phase detected."
    windows = [completed(row) for row in first_thirteen]
    if any(window is None for window in windows):
        return [first], "Second regulation pistol unverified: a live round lacks a scoring boundary."
    if any(windows[i - 1][2] >= windows[i][0] for i in range(1, 13)):
        return [first], "Second regulation pistol unverified: live round windows overlap."
    # A last-round-of-half event corroborates MR12, not merely that ten
    # players flipped sides after twelve windows. If a SourceTV export omits
    # the native event, report this kind of halftime as unverified.
    announce_ticks = [
        _tick(r) for r in events.get("round_announce_last_round_half", [])
        if boundary <= _tick(r) < windows[12][1] and r.get("is_warmup_period") is not True
    ]
    if not announce_ticks or any(not windows[11][0] <= tick <= windows[11][2] for tick in announce_ticks):
        return [first], "Second regulation pistol unverified: no unambiguous native halftime announcement in R12."
    start, freeze, end, score = windows[12]
    previous_score = windows[11][2]
    # Exactly the actual R13 markers, never a nearest replacement after a
    # halftime reconnect. The ordered native start and freeze can have any
    # positive tick distance; their counters and scoring boundary do not
    # require aligning or shifting either event.
    starts = [_tick(row) for row in events.get("round_start", ())
              if row.get("is_warmup_period") is not True]
    if [tick for tick in starts if previous_score < tick < freeze] != [start] or freeze in starts:
        return [first], "Second regulation pistol unverified: ambiguous native round start."
    if (sum(previous_score < _tick(row) < end for row in valid) != 1
            or (len(valid) > 13 and valid[13].get("total_rounds_played") == 12)):
        return [first], "Second regulation pistol unverified: ambiguous native freeze boundary."
    next_start = min((tick for tick in starts if tick > freeze), default=float("inf"))
    if sum(freeze < _tick(row) < next_start for row in events.get("round_end", ())
           if _live(row) and _result(row)) != 1:
        return [first], "Second regulation pistol unverified: ambiguous native scoring boundary."
    try:
        second = _pistol_window((start, freeze, end, first_thirteen[12], score), fire)
    except ValueError as exc:
        return [first], f"Second regulation pistol unverified: {exc}"
    if second["tickRate"] != first["tickRate"]:
        return [first], "Second regulation pistol unverified: demo tick rate changed."
    second.update({
        "roundNumber": 13, "regulationHalf": 2, "liveMatchStartTick": boundary,
        "completedBefore": 12, "liveFreezeTicksThroughHalftime": [_tick(r) for r in first_thirteen],
        "lastRoundOfHalfTick": announce_ticks[0],
    })
    return [first, second], None


def _regulation_swap(rosters_by_counter):
    """Require identical unique players on their historical sides through R12, then reverse."""
    def participants(number):
        rows = rosters_by_counter.get(number, ())
        if len(rows) != 10:
            return None
        sides = {r["id"]: r["side"] for r in rows}
        if len(sides) != 10 or Counter(sides.values()) != {"CT": 5, "T": 5}:
            return None
        return sides
    first = participants(0)
    if first is None or any(participants(i) != first for i in range(1, 12)):
        return False
    return participants(12) == {player: "T" if side == "CT" else "CT"
                                for player, side in first.items()}


def _rate(start, end):
    # Game-time progression validates the demo-clock rate rather than
    # borrowing a server or playback clock from another parser.
    a, b = start.get("game_time"), end.get("game_time")
    if _finite(a) and _finite(b) and b > a:
        span = _tick(end) - _tick(start)
        # A boundary event's sampled game time may lag the event by one
        # packet tick. Compare residual ticks rather than the slope so that
        # this does not punish short pistol windows or choose an ambiguous rate.
        rates = [supported for supported in (64, 128)
                 if abs(span - (b - a) * supported) <= 1]
        if len(rates) == 1:
            return rates[0]
    raise ValueError("Demo tick rate could not be verified from native game-time markers")


def _world(row):
    x, y, z = (row.get(axis) for axis in ("X", "Y", "Z"))
    if not all(_finite(value) for value in (x, y, z)):
        return None
    return {"x": x, "y": y, "z": z}


def _overview_world(row):
    x, y, z = (row.get(axis) for axis in ("X", "Y", "Z"))
    if not (_finite(x) and _finite(y)):
        return None
    return {"x": x, "y": y, "z": z if _finite(z) else None}


def _project(row, map_name="de_dust2"):
    world = _overview_world(row)
    config = _MAPS.get(map_name)
    if world is None or config is None:
        return None
    _, _, x0, y0, scale = config
    width = scale * _REFERENCE_PIXELS
    px, py = 100 * (world["x"] - x0) / width, 100 * (y0 - world["y"]) / width
    # Off-viewport position evidence is not clamped into a fictitious point.
    if not (0 <= px <= 100 and 0 <= py <= 100):
        return None
    return round(px, 4), round(py, 4), world


def _projection_source(map_name, patch_version):
    alignment = "reviewed" if alignment_reviewed(map_name, patch_version) else "unverified"
    if map_name in _MAPS:
        _, projection, x0, y0, scale = _MAPS[map_name]
        return {"projection": projection, "projectionAlignment": alignment,
                "projectionConfig": {"originX": x0, "originY": y0, "scale": scale,
                                     "referencePixels": _REFERENCE_PIXELS}}
    profile = overview_profile(map_name)
    if profile is None:
        return {
            "projection": None, "projectionMode": "evidence_only",
            "projectionStatus": "unavailable", "projectionConfig": None,
            "projectionProfile": None, "projectionAlignment": "unverified",
            "projectionUnavailableReason": "No canonical overview for this map.",
        }
    return {
        "projection": profile.profile_id, "projectionMode": "coordinate_only",
        "projectionStatus": "candidate_projected", "projectionAlignment": alignment,
        "projectionConfig": {"originX": profile.origin_x, "originY": profile.origin_y,
                             "scale": float(profile.world_units_per_pixel),
                             "referencePixels": profile.reference_pixels},
        "projectionProfile": {
            "id": profile.profile_id, "patchFamily": profile.patch_version,
            "overviewSha256": profile.overview_sha256, "overviewUrl": profile.overview_url,
            "patchUrl": profile.patch_url, "referenceMapSha1": profile.reference_map_sha1,
            "referenceDepotUrl": profile.reference_depot_url,
            "referencePixelsSource": profile.reference_pixels_source,
            "scope": profile.scope, "candidateOnly": profile.candidate_only,
            "mapArchiveVerified": False, "geometryVerified": False,
        },
    }


def _point_evidence(row, map_name, patch_version, *, keep_native=False):
    if map_name in _CANDIDATE_MAPS:
        # Do not clobber evidence when the positional rendering gate fails.
        # Round-level candidate availability must never imply every pin projects.
        result = project_candidate(map_name, patch_version, *(row.get(axis) for axis in ("X", "Y", "Z")))
        if result.world is None:
            return None
        x, y = (map(lambda n: round(n * 100, 4), result.normalized_xy)
                if result.normalized_xy is not None else (None, None))
        return {"x": x, "y": y, "world": result.world._asdict(),
                "projectionStatus": result.status}
    point = _project(row, map_name)
    if point is not None:
        x, y, world = point
    elif keep_native and (world := _overview_world(row)) is not None:
        x, y = None, None
    else:
        return None
    return {"x": x, "y": y, "world": world}


def _display_callout(native, map_name):
    # Candidate views pass through native labels verbatim; the numeric
    # overview doesn't establish what any of their landmarks means.
    return native if map_name in _CANDIDATE_MAPS else _ALIASES.get(native, native)


def _snapshot_rows(parser, ticks):
    props = ["team_num", "team_clan_name", "is_alive", "X", "Y", "Z", "last_place_name"]
    index = defaultdict(dict)
    targets=set(ticks)
    if not targets:
        return index
    wanted=sorted(targets)
    try:
        frame=parser.parse_ticks([*props,"yaw",*STATE_PROPERTIES],ticks=wanted)
    except BaseException as exc:
        if not _parse_failed(exc):
            raise
        # Unavailable optional HUD inputs must not break the original replay.
        # The supported decoder path doesn't repeat the positional read.
        if capture_active():
            try:
                frame=parser.parse_ticks([*props,"yaw"],ticks=wanted)
            except BaseException as fallback:
                if not _parse_failed(fallback):
                    raise
                frame=parser.parse_ticks(props,ticks=wanted)
        else:
            frame=parser.parse_ticks(props,ticks=wanted)
    for row in frame.to_dict("records"):
        tick, player = _tick(row), _pid(row.get("steamid"))
        if tick in targets and player and row.get("team_num") in _SIDES:
            # Ambiguous duplicate actor rows are not a detectable position.
            index[tick][player] = None if player in index[tick] else row
    return index


def _roster(snapshot):
    people = []
    for pid, row in snapshot.items():
        if row and row.get("team_num") in _SIDES:
            people.append({"id": pid, "label": _text(row.get("name")) or "Unknown player",
                           "side": _SIDES[row["team_num"]], "team": _text(row.get("team_clan_name"))})
    return sorted(people, key=lambda p: (p["side"], p["label"].casefold(), p["id"]))


def _team(people, side):
    teams = {p["team"] for p in people if p["side"] == side and p["team"]}
    if len(teams) > 1:
        raise ValueError(f"Conflicting {side} team names at regulation freeze end")
    return next(iter(teams), None)


def _positions(people, indexed, overlay=None, *, map_name="de_dust2", patch_version=None,
               include_dead=False):
    pins = []
    for actor in people:
        row = indexed.get(actor["id"])
        if not row or _SIDES.get(row.get("team_num")) != actor["side"]:
            continue
        alive = row.get("is_alive")
        if alive is not True and not (include_dead and alive is False):
            continue
        point = _point_evidence(row, map_name, patch_version, keep_native=include_dead)
        if point is None:
            continue
        native = _text(row.get("last_place_name"))
        pin = {**actor, **point, "isAlive": alive, "nativeCallout": native,
               "callout": _display_callout(native, map_name)}
        if overlay is not None and _world(row) is not None:
            pin["calloutEvidence"] = overlay.classify(
                row["X"], row["Y"], row["Z"], native=native
            )
        pins.append(pin)
    return pins


def _routes(roster, snapshots, sampled_ticks, *, map_name="de_dust2"):
    routes = []
    for actor in roster:
        segments = []
        for tick in sampled_ticks:
            row = snapshots.get(tick, {}).get(actor["id"])
            if not row or _SIDES.get(row.get("team_num")) != actor["side"]:
                status, native = "unknown", None
            elif row.get("is_alive") is False:
                status, native = "not_alive", None
            else:
                native = _text(row.get("last_place_name")) if row.get("is_alive") is True else None
                status = "recorded" if native else "unknown"
            if (segments and segments[-1]["status"] == status
                    and segments[-1]["nativeCallout"] == native):
                segments[-1]["endTick"] = tick
                segments[-1]["samples"] += 1
            else:
                segments.append({"status": status, "nativeCallout": native,
                                 "callout": _display_callout(native, map_name), "startTick": tick,
                                 "endTick": tick, "samples": 1})
        routes.append({**actor, "segments": segments})
    return routes


def _moment_id(tick):
    return f"tick-{tick}"


def _moment_label(tick, freeze, rate):
    return f"+{(tick - freeze) / rate:.2f}".rstrip("0").rstrip(".") + " s"


def _spawn_callout(label):
    token = "".join(c for c in label.lower() if c.isascii() and c.isalnum())
    return token in {"spawn", "ctspawn", "tspawn", "ctspawnarea", "tspawnarea",
                     "counterterroristspawn", "terroristspawn"}


def _exact_live_callouts(roster, side, indexed, tick):
    seen = {}
    rows = indexed.get(tick, {})
    for person in roster:
        if person["side"] != side:
            continue
        actor = person["id"]
        row = rows.get(actor)
        if (row and _pid(row.get("steamid")) == actor and type(row.get("tick")) is int
                and row["tick"] == tick and _SIDES.get(row.get("team_num")) == side
                and row.get("is_alive") is True and (native := _text(row.get("last_place_name")))):
            seen[actor] = native
    return seen


def _opening_labels(roster, side, indexed, *, freeze, score, rate, map_name, repeated):
    """Observed locale labels; two sampled instants never imply a continuous hold."""
    first, second = freeze + 5 * rate, freeze + 10 * rate
    required = [p["id"] for p in roster if p["side"] == side]
    a = _exact_live_callouts(roster, side, indexed, first) if first < score else {}
    b = _exact_live_callouts(roster, side, indexed, second) if second < score else {}
    counts = Counter(a.values())
    display = Counter(_display_callout(label, map_name) for label in a.values())
    breakdown = ", ".join(f"{n} {label}"
                          for label, n in sorted(display.items(), key=lambda x: (-x[1], x[0])))
    # A checked sample can still show a subset of the roster. Do not label
    # it a complete team read, infer missing players, or erase its timing.
    evidence = ({"tickClock": "demo", "offsetSeconds": 5, "tick": first, "moment": _moment_id(first),
                 "complete": len(required) == len(a) == 5, "labeled": len(a),
                 "spawnCount": sum(n for label, n in counts.items() if _spawn_callout(label)),
                 "labels": [{"nativeCallout":label, "callout":_display_callout(label, map_name), "count":n}
                            for label, n in sorted(counts.items(), key=lambda x: (-x[1], x[0]))]} if a else None)
    enough = len(required) == len(set(required)) == len(a) == 5
    if not enough:
        return "Unknown", False, "Opening setup not confirmed: incomplete live +5 s labels.", evidence
    if evidence["spawnCount"]:
        return "Unknown", False, "Starting positions at +5 s, not a confirmed setup.", evidence
    if repeated and (len(b) != 5 or a != b):
        return "Unknown", False, "Opening setup not confirmed across the live +5 s and +10 s samples.", evidence
    return (breakdown, True,
            "Same native labels for the same five players at +5 s and +10 s; not a continuous hold."
            if repeated else "Observed native labels at +5 s; not a continuous hold.", evidence)


def _setup_snapshot(roster, side, indexed, *, target_tick, score_tick, contacts, pins, map_name):
    """A separate +10 s reading. It never replaces the +5 s setup/rank."""
    required = {player["id"] for player in roster if player["side"] == side}
    no_damage = {"relation": "not_established", "tick": None, "moment": None}
    report = {
        "offsetSeconds": 10, "targetTick": target_tick, "tickClock": "demo",
        "sampleTick": None, "moment": None, "status": "unknown", "known": False,
        "reason": None, "setup": "Unknown", "summary": None, "labels": [],
        "counts": {"roster": len(required), "alive": None, "dead": None,
                   "labeled": None, "unknown": None},
        "firstOpposingDamage": no_damage,
    }
    if target_tick >= score_tick:
        report.update(reason="score_at_or_before_snapshot",
                      summary="No live +10s snapshot. The round had reached its scoring tick.")
        return report

    rows = indexed.get(target_tick, {})
    labels = Counter()
    alive = dead = 0
    for actor in required:
        row = rows.get(actor)
        if (not row or row.get("tick") != target_tick or
                _SIDES.get(row.get("team_num")) != side):
            continue
        if row.get("is_alive") is False:
            dead += 1
        elif row.get("is_alive") is True:
            alive += 1
            if label := _text(row.get("last_place_name")):
                labels[label, _display_callout(label, map_name)] += 1
    if not (alive or dead):
        report.update(reason="exact_snapshot_unavailable",
                      summary="No exact +10s player snapshot was readable for this side.")
        return report

    counts = {"roster": len(required), "alive": alive, "dead": dead,
              "labeled": sum(labels.values()), "unknown": len(required) - alive - dead}
    order = sorted(labels.items(), key=lambda pair: (-pair[1], pair[0][1], pair[0][0]))
    labels = [{"nativeCallout": native, "callout": label, "count": count}
              for (native, label), count in order]
    breakdown = ", ".join(f"{item['count']} {item['callout']}" for item in labels)
    known = len(required) == 5 and counts["unknown"] == 0 and alive > 0 and counts["labeled"] == alive
    if len(required) != 5 or counts["unknown"]:
        reason = "historical_side_snapshot_incomplete"
    elif not alive:
        reason = "no_living_players_in_snapshot"
    elif counts["labeled"] != alive:
        reason = "incomplete_native_labels"
    else:
        reason = None
    summary = (f"At +10s, {counts['labeled']} of {alive} observed living {side} players "
               f"had native demo labels; {dead} were recorded dead.")
    if counts["unknown"]:
        summary += f" {counts['unknown']} roster observations were unreadable."
    if breakdown:
        summary += f" Recorded: {breakdown}."
    report.update(
        sampleTick=target_tick, moment=_moment_id(target_tick) if target_tick in pins else None,
        status="observed" if known else "unknown", known=known, reason=reason,
        setup=breakdown if known else "Unknown", summary=summary, labels=labels, counts=counts,
    )
    if contacts.get("coverage", {}).get("damage") == "observed":
        ticks = {hit.get("tick") for hit in contacts.get("firstDamage", ())}
        if len(ticks) == 1 and type(hit_tick := next(iter(ticks))) is int and hit_tick in pins:
            relation = ("before_snapshot" if hit_tick < target_tick else
                        "after_snapshot" if hit_tick > target_tick else "at_snapshot")
            report["firstOpposingDamage"] = {
                "relation": relation, "tick": hit_tick, "moment": _moment_id(hit_tick),
            }
    return report


def _select_side(team, ct, t):
    if team is None:
        return "CT"
    if not isinstance(team, str) or not team.strip():
        raise ValueError("Team must be the exact observed clan name, or omitted")
    matches = [side for side, name in (("CT", ct), ("T", t))
               if name and team.strip().casefold() == name.casefold()]
    if len(matches) != 1:
        raise ValueError(f"Team not uniquely identified. This regulation pistol CT: "
                         f"{ct or 'unknown team'}; T: {t or 'unknown team'}.")
    return matches[0]


def extract_scout_round(path, *, team=None, overlay=None):
    """Return the first regulation pistol (backward-compatible singular API)."""
    return _extract(path, team, overlay, include_second=False)[0]


def extract_scout_rounds(path, *, team=None, overlay=None, mode="pistols"):
    """Return verified pistols (default), or every verified regulation round.

    Regulation is opt-in, returns a contiguous verified prefix and names any
    unavailable suffix. It does not ingest knife, warmup or overtime as
    regulation. Team is an exact observed clan name; omission selects CT.
    """
    if mode not in ("pistols", "regulation"):
        raise ValueError("Scout mode must be pistols or regulation")
    return _extract(path, team, overlay, include_second=True, mode=mode)


def _positions_for(window, *, compact=False):
    freeze, end = window["freezeEndTick"], window["roundEndTick"]
    step = window["tickRate"] if compact else window["tickRate"] // 4
    # Exact tick sampling without an accidental unbounded parse on an
    # impossible freeze/result span from a damaged recording.
    if end - freeze > 10 * 60 * window["tickRate"]:
        raise ValueError("Unusually long playable round; evidence window not verified")
    return sorted(set(range(freeze, end + 1, step)) | {end})


def _read_scout_events(parser, state_fields, *, replay=False, native=False, terminal=False):
    """Keep native v2 streams in the same core event pass where supported."""
    smoke_names = ("smokegrenade_detonate","smokegrenade_expired")
    def read(names, *, v2=False, bounds=False):
        events={}
        replay_counts=Counter()
        native_counts=Counter()
        private={}
        new_names=set(NATIVE_STREAMS if v2 else (*TERMINALS,"bomb_planted") if bounds else ())
        optional=set((*_OPTIONAL_SCOUT_FRAMES,*smoke_names,*NATIVE_STREAMS)) - {"player_hurt","player_death","hegrenade_detonate"}
        properties=["team_num","last_place_name"]
        if v2:
            properties.extend(("X","Y","Z","is_alive"))
        for name,frame in parser.parse_events(names,player=properties,other=state_fields):
            if replay and name in (*smoke_names,*_FLASH_IMPACT_EVENTS):
                replay_counts[name]+=1
            if name in new_names:
                native_counts[name]+=1
            try:
                if ((replay and name in smoke_names or name in new_names and name not in _EVENT_NAMES)
                        and hasattr(frame,"__len__") and len(frame)>MAX_STREAM_ROWS):
                    continue
                rows=frame.to_dict("records")
                if name in optional and not isinstance(rows,(list,tuple)):
                    continue
                if name in new_names and isinstance(rows,(list,tuple)):
                    private[name]=rows
                if name in _EVENT_NAMES or name in (*_FLASH_IMPACT_EVENTS,*smoke_names):
                    events[name]=rows
            except BaseException as exc:
                if name not in optional or not _parse_failed(exc):
                    raise
        if new_names:
            events["_nativeEvents"]={k:v for k,v in private.items() if native_counts[k]==1}
        if replay and any(name in names for name in smoke_names):
            events["_replayEvents"]={name:events.get(name) for name in (*smoke_names,*_FLASH_IMPACT_EVENTS)
                                     if replay_counts[name]==1}
            for name in smoke_names:
                events.pop(name,None)
        return events
    if replay:
        names=list(dict.fromkeys([*_EVENT_NAMES,*_FLASH_IMPACT_EVENTS,*smoke_names]))
        if native or terminal:
            try:
                return read(list(dict.fromkeys([*names,*(NATIVE_STREAMS if native else TERMINALS)])),
                            v2=native,bounds=terminal)
            except BaseException as exc:
                if not _parse_failed(exc):
                    raise
        try:
            result=read(names)
        except BaseException as exc:
            if not _parse_failed(exc):
                raise
        else:
            if native or terminal:
                # Known v1 streams were actually read; all unobserved v2 extras stay unavailable.
                events={**result,**{k:v for k,v in result.get("_replayEvents",{}).items() if v is not None}}
                result["_nativeEvents"]={k:events[k] for k in NATIVE_STREAMS if k in events}
            return result
    try:
        return read(list(dict.fromkeys([*_EVENT_NAMES,*_FLASH_IMPACT_EVENTS])))
    except BaseException as exc:
        if not _parse_failed(exc):
            raise
        return read(_EVENT_NAMES)


def _extract(path, team, overlay, *, include_second, mode="pistols"):
    path = Path(path)
    with path.open("rb") as source:
        if source.read(8) != b"PBDEMS2\x00":
            raise ValueError("Expected an uncompressed CS2 PBDEMS2 demo")
    try:
        from demoparser2 import DemoParser
        import pandas  # Native dataframe runtime.
        import polars
        import pyarrow
    except ImportError as exc:
        raise ValueError("CS2.AI's local demo decoder is not installed") from exc
    from .scout_utility import extract_utility

    try:
        # This experiment runs on files staged by Scout's worker or unchanged
        # local QA paths. Guard against drift between native parser reads.
        def fingerprint():
            s = path.stat()
            return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
        stamp = fingerprint() if mode == "regulation" or capture_active() else None
        parser = DemoParser(str(path))
        header = parser.parse_header()
        map_name = header.get("map_name")
        if not isinstance(map_name, str) or map_name not in SUPPORTED_MAPS:
            raise ValueError("The Scout Room importer supports " + ", ".join(SUPPORTED_MAPS.values())
                             + "; no evidence profile is enabled for this demo's map")
        overlay_status = None
        if overlay is not None:
            if overlay.metadata.get("map") != map_name:
                overlay_status = "ignored_for_different_map"
            elif map_name in _CANDIDATE_MAPS:
                overlay_status = "ignored_for_unverified_map_geometry"
            if overlay_status:
                overlay = None
        state_fields = ["is_warmup_period", "total_rounds_played", "game_time"]
        if mode == "regulation":
            from .scout_round_ledger import _GAME_FIELDS
            state_fields = list(_GAME_FIELDS)
        events = _read_scout_events(parser, state_fields, replay=True,native=capture_active(),terminal=True)
        if mode == "regulation":
            from .trade_pins import capture_deaths
            digest = _hash(path)
            captured_deaths = capture_deaths(parser, digest)
            rounds = _extract_regulation(
                parser, extract_utility, events, header, map_name, digest,
                team, overlay, overlay_status, captured_deaths=captured_deaths,
            )
            if fingerprint() != stamp:
                raise ValueError("The local recording changed during analysis; retry with a stable local file")
            return rounds
        if include_second:
            windows, coverage = _select_regulation_pistols(events)
        else:
            windows, coverage = [_select_first_pistol(events)], None
        sampled = {w["roundNumber"]: _positions_for(w) for w in windows}
        all_ticks = {tick for ticks in sampled.values() for tick in ticks}
        if len(windows) == 2:
            all_ticks.update(windows[1]["liveFreezeTicksThroughHalftime"])
        indexed = _snapshot_rows(parser, all_ticks)
        if len(windows) == 2:
            rosters = {i: _roster(indexed.get(tick, {}))
                       for i, tick in enumerate(windows[1]["liveFreezeTicksThroughHalftime"])}
            if not _regulation_swap(rosters):
                windows = windows[:1]
                coverage = ("Second regulation pistol unverified: the same 5v5 roster's "
                            "first-half sides and R13 swap were not both observed.")
            else:
                windows[1]["verifiedRosterSwap"] = True
        digest = _hash(path)
        utility_source = _UtilityParser(parser)
        reports = [_format_round(
            parser, utility_source, extract_utility, indexed, sampled[w["roundNumber"]],
            {**w, "phaseCoverage": coverage}, header, digest, team, overlay,
            events, map_name, overlay_status,
        ) for w in windows]
        for report in reports:
            _attach_player_states(report, indexed)
        if capture_active():
            context=CapturedNativeEvents(events.get("_nativeEvents",{}))
            # Pistols has no existing full loadout frame. One narrow freeze-only
            # read, never a second position or combat pass.
            from .scout_economy import FIELDS
            wanted={w["freezeEndTick"] for w in windows}
            freeze_rows=defaultdict(list)
            try:
                frames=parser.parse_ticks([*FIELDS,"inventory"],ticks=sorted(wanted)).to_dict("records")
                for row in frames:
                    if row.get("tick") in wanted:
                        freeze_rows[row["tick"]].append(row)
            except BaseException as exc:
                if not _parse_failed(exc):
                    raise
            for report in reports:
                remember_native_round(report,context,freeze_rows[report["source"]["freezeEndTick"]])
        if stamp is not None and fingerprint()!=stamp:
            raise ValueError("The local recording changed during analysis; retry with a stable local file")
        return reports
    except BaseException as exc:
        if type(exc).__name__ == "PanicException":
            raise ValueError("Native parser could not read this recording") from exc
        raise


class _UtilityParser:
    """Reuse parser-owned event frames across the two sides and two pistols."""

    def __init__(self, parser):
        self._parser = parser
        self._events = {}
        self._single = {}
        self._cached_smokes_key = None
        self._cached_smokes = None

    def parse_events(self, names):
        key = tuple(names)
        if key not in self._events:
            self._events[key] = self._parser.parse_events(names)
        return self._events[key]

    def parse_event(self, name):
        if name not in self._single:
            self._single[name] = self._parser.parse_event(name)
        return self._single[name]

    def parse_ticks(self, *args, **kwargs):
        return self._parser.parse_ticks(*args, **kwargs)

    def cached_smoke_rows(self):
        """Observe the existing opening utility cache. Never trigger a decoder read."""
        from .scout_batch3_native import cached_native_smokes
        key = (len(self._events), len(self._single))
        if key != self._cached_smokes_key:
            self._cached_smokes = cached_native_smokes(self._events, self._single)
            self._cached_smokes_key = key
        return self._cached_smokes


class _RowsFrame:
    """Minimal readonly projection reused by the existing utility extractor."""

    def __init__(self, rows):
        self._rows = rows

    def to_dict(self, orient):
        if orient != "records":
            raise ValueError("Only record projection is supported")
        return self._rows


class _BatchedUtilityParser(_UtilityParser):
    """Cache decoder queries and freeze-end inventory across all sides/rounds."""

    def __init__(self, parser, by_tick):
        super().__init__(parser)
        self._by_tick = by_tick
        self._record_batches = {}
        self._record_single = {}

    def parse_events(self, names):
        key = tuple(names)
        if key not in self._record_batches:
            self._record_batches[key] = [
                (name, _RowsFrame(frame.to_dict("records")))
                for name, frame in super().parse_events(names)
            ]
        return self._record_batches[key]

    def parse_event(self, name):
        if name not in self._record_single:
            self._record_single[name] = _RowsFrame(super().parse_event(name).to_dict("records"))
        return self._record_single[name]

    def parse_ticks(self, fields, *, ticks, players):
        if set(fields) != {"inventory", "team_num", "is_alive"}:
            raise ValueError("The cached utility query requires exact inventory snapshots")
        wanted = {str(p) for p in players}
        return _RowsFrame([row for tick in ticks for row in self._by_tick.get(tick, ())
                           if _pid(row.get("steamid")) in wanted])


def _parse_failed(exc):
    return isinstance(exc, Exception) or type(exc).__name__ == "PanicException"


def _extract_regulation(parser, extract_utility, events, header, map_name, digest,
                        team, overlay, overlay_status, *, captured_deaths=None):
    from .scout_entry import bind_entry, entry_stream, plan_entry, reserve_entry
    from .scout_flash_followup import (bind_flash_followup, build_flash_streams, plan_flash_followup,
                                       reserve_flash_followup)
    from .trade_pins import (MAX_POSITION_TICKS, append_pair_pins, bind_trade_pins, plan_trade_round,
                             prune_unbound_trade_pins, reserve_pair_ticks, round_for_trade)
    from .scout_economy import FIELDS, classify_economy, compact_round_economy
    from .scout_round_ledger import build_round_ledger
    from .scout_tactics import ct_settle_tick

    first = _select_first_pistol(events)
    candidates = defaultdict(list)
    for row in events.get("round_freeze_end", ()):
        counter = row.get("total_rounds_played")
        if (_live(row) and _tick(row) >= first["liveMatchStartTick"]
                and type(counter) is int and 0 <= counter < 24):
            candidates[counter].append(row["tick"])
    freeze_ticks = {values[0] for values in candidates.values() if len(values) == 1}
    raw_freeze = defaultdict(list)
    indexed_freeze = defaultdict(dict)
    try:
        fields = [*FIELDS, "inventory", "team_clan_name"]
        for row in parser.parse_ticks(fields, ticks=sorted(freeze_ticks)).to_dict("records"):
            tick, pid = _tick(row), _pid(row.get("steamid"))
            if tick not in freeze_ticks:
                continue
            raw_freeze[tick].append(row)
            if pid and row.get("team_num") in _SIDES:
                indexed_freeze[tick][pid] = None if pid in indexed_freeze[tick] else row
    except BaseException as exc:
        if not _parse_failed(exc):
            raise
        # Later roster/phase can still be established if only optional inventory
        # failed. Don't turn a missing economy field into a negative buy claim.
        raw_freeze.clear()
        indexed_freeze = _snapshot_rows(parser, freeze_ticks)
    rosters = {counter: _roster(indexed_freeze[values[0]]) for counter, values in candidates.items()
               if len(values) == 1}
    ledger = build_round_ledger(events, rosters_by_counter=rosters)
    coverage = ledger["coverage"]
    if not ledger["rounds"]:
        raise ValueError("No verified regulation rounds were found in this recording")
    plans, all_ticks, optional_trade, optional_entry = [], set(), [], []
    awp_holders_by_round = {}
    stream = entry_stream(events, digest)
    optional_flash = []
    flash_streams = build_flash_streams(events, digest)
    utility_source = _BatchedUtilityParser(parser, raw_freeze)
    for native in ledger["rounds"]:
        number, freeze, phase = native["number"], native["freezeEndTick"], native["phase"]
        roster = rosters.get(number - 1) or []
        if not roster:
            # A valid round boundary can coexist with missing local actor data.
            # Keep the round, but do not invent a roster, setup, or team name.
            roster = native["roster"]
        source = native["source"]
        window = {
            **{key: native[key] for key in ("roundStartTick", "freezeEndTick", "roundEndTick",
                                            "scoreEndTick", "winnerSide", "tickRate",
                                            "regulationHalf", "clockCheck")},
            "roundNumber": number, "roundPhase": phase, "reportMode": "regulation",
            "roundLedgerCoverage": coverage, "roundLedgerVersion": ledger["version"],
            "overtimeCoverage": ledger["overtimeCoverage"],
            "phaseCoverage": None if coverage["state"] == "complete" else coverage["stopReason"],
            "liveMatchStartTick": ledger["source"]["liveMatchStartTick"],
            "sourceRoundEvidence": source,
            "parserEndRound": source["rawEndRound"],
            **({"preMatchKnifeWindows": ledger["source"]["preMatchKnifeWindows"]} if number == 1 else {}),
            "positionalSampling": "one-second route samples plus exact evidence pins",
        }
        sampled = _positions_for(window, compact=True)
        plan = _plan_round(
            utility_source, extract_utility, roster, window, events, compact=True, digest=digest, map_name=map_name
        )
        economy = classify_economy(raw_freeze[freeze], roster, freeze_tick=freeze, phase=phase)
        economy["snapshotStatus"] = "read" if raw_freeze[freeze] else "unavailable"
        awp_holders_by_round[number] = _awp_inventory_holders(economy, freeze)
        plans.append((window, roster, sampled, plan, compact_round_economy(economy)))
        all_ticks.update(sampled)
        all_ticks.update(plan[0])
        scope = round_for_trade(window, roster, digest, map_name)
        pairs = plan_trade_round(scope, captured_deaths)
        optional_trade.append(pairs)
        optional_entry.append(plan_entry(scope, plan[2], stream, captured_deaths, pairs))
        optional_flash.append(plan_flash_followup(scope, flash_streams, captured_deaths))
    # Fixed round count, bounded window spans and one-second route steps keep
    # malformed demos from generating unbounded position buffers.
    if len(all_ticks) > MAX_POSITION_TICKS:
        raise ValueError("Verified regulation evidence exceeds the position sampling limit")
    base_pins = [set(plan[0]) for _, _, _, plan, _ in plans]
    extra_ticks = reserve_pair_ticks(all_ticks, optional_trade)
    if extra_ticks is None:
        optional_trade = [() for _ in plans]  # Existing imports still work.
    else:
        all_ticks.update(extra_ticks)
        for (_, _, _, plan, _), pairs in zip(plans, optional_trade, strict=True):
            append_pair_pins(plan[0], pairs)
    # Reserve only after every base and trade pin; no new decoder pass.
    optional_entry = [reserve_entry(entry, plan[0], all_ticks)
                      for (_, _, _, plan, _), entry in zip(plans, optional_entry, strict=True)]
    # Reserve flash last, only after the exact a3 pin budget. Keep the old
    # set independently so an exceptional flash-expanded read can fall back.
    original_ticks = set(all_ticks)
    optional_flash = [reserve_flash_followup(flash, plan[0], all_ticks)
                      for (_, _, _, plan, _), flash in zip(plans, optional_flash, strict=True)]
    # Put plant pins last, independently of plant-event availability. A
    # plant-only addition never introduces a new positional fallback read.
    had_prior_fallback = all_ticks != original_ticks
    plants_added = [reserve_plant_pin(plan[4], plan[0], all_ticks, MAX_POSITION_TICKS)
                    for _, _, _, plan, _ in plans]
    # CT's exact settled snapshot is optional and gets only spare capacity in
    # the existing positional read. Existing sample, trade and plant pins win.
    for window, _, _, plan, _ in plans:
        _reserve_ct_settle_tick(ct_settle_tick({**window, "mapName": map_name}, plan[2]),
                                all_ticks, MAX_POSITION_TICKS)
    indexed, status, retain_flash = _regulation_position_samples(
        parser, all_ticks, original_ticks if had_prior_fallback else all_ticks, indexed_freeze)
    if not retain_flash:
        optional_flash = [None] * len(plans)
    reports = [_format_round(
        parser, utility_source, extract_utility, indexed, sampled,
        {**window, "positionEvidenceStatus": status}, header, digest, team, overlay,
        events, map_name, overlay_status, plan=plan, roster=roster, economy=economy,
        plant_pin_added=plant_added,
    ) for (window, roster, sampled, plan, economy), plant_added in zip(plans, plants_added, strict=True)]
    native_capture=CapturedNativeEvents(events.get("_nativeEvents",{})) if capture_active() else None
    for round_report, pairs, entry, flash, base, (_, roster, sampled, plan, _) in zip(
            reports, optional_trade, optional_entry, optional_flash, base_pins, plans, strict=True):
        plant = round_report.get("plant")
        # Keep using the legacy base set to classify flash-owned pins; the
        # plant may share a flash pin, but is stripped first on wire pressure.
        plant_retained = {plant["tick"]} if plant and plant["moment"] else set()
        packet = bind_trade_pins(round_report, captured_deaths, pairs, indexed)
        followup = bind_entry(round_report, entry, indexed, packet)
        if followup is not None:
            round_report["entryFollowup"] = followup
            base.add(followup["response"]["tick"])
        timing = bind_flash_followup(round_report, flash, indexed)
        if timing is not None:
            needed = {row[k]["tick"] for row in timing["evidence"] for k in ("flash", "hit")}
            trade = {row[k]["tick"] for row in (packet or {}).get("evidence", ())
                     for k in ("initial", "response")}
            # If serialized response nears the existing cap, the server
            # may drop only these genuinely flash-owned moments.
            timing["addedMomentIds"] = [_moment_id(tick) for tick in sorted(needed - base - trade)]
            round_report["flashFollowupEvidence"] = timing
            base.update(needed)
        prune_unbound_trade_pins(round_report, base | plant_retained, packet)
        if packet is not None:
            round_report["tradeEvidence"] = packet
        _attach_tactical(
            round_report, roster, sampled, indexed, overlay, header.get("patch_version"),
            awp_holders_by_side=awp_holders_by_round.get(round_report["round"]),
            batch2_input={
                **plan[6], "combat": _batch2_death_liveness(plan[6]["combat"], captured_deaths, round_report),
            },
        )
        _attach_replay_overlay(round_report, events)
        _attach_player_states(round_report,indexed,
                              freeze_actors=indexed_freeze.get(round_report["source"]["freezeEndTick"],{}))
        if native_capture is not None:
            remember_native_round(round_report,native_capture,raw_freeze[round_report["source"]["freezeEndTick"]])
    return reports


def _regulation_position_samples(parser, ticks, prior_ticks, freeze_samples):
    for first, target in ((True, ticks), (False, prior_ticks)):
        if not first and ticks == prior_ticks:
            break
        try:
            indexed = _snapshot_rows(parser, target)
        except BaseException as exc:
            if not _parse_failed(exc):
                raise
        else:
            if indexed or ticks == prior_ticks:
                return indexed, "sampled" if indexed else "unavailable", first
    return freeze_samples, "unavailable", False


def _plan_round(utility_source, extract_utility, roster, window, events, *, compact=False, digest=None, map_name=None):
    start, freeze, end = (window[key] for key in ("roundStartTick", "freezeEndTick", "roundEndTick"))
    rate = window["tickRate"]
    opening_end = min(end, freeze + 10 * rate)
    census = freeze + 5 * rate
    pins = {freeze: "Regulation freeze ends"}
    if census <= end:
        pins[census] = "Native callouts at +5 s"
    pins.setdefault(opening_end, "Opening utility window ends")
    pins.setdefault(end, "Round result")
    if not compact:
        for tick in range(freeze + rate * 2, opening_end, rate * 2):
            pins.setdefault(tick, "Opening +" + str((tick - freeze) // rate) + " s")
        for tick in range(freeze + rate * 15, end, rate * 5):
            pins.setdefault(tick, "Round +" + str((tick - freeze) // rate) + " s")

    utility_by_side = {}
    for view_side in ("CT", "T"):
        selected = {p["id"]: p["label"] for p in roster if p["side"] == view_side}
        utility = extract_utility(
            utility_source, start_tick=start, freeze_tick=freeze, opening_end_tick=opening_end,
            player_ids=selected, sample_tick=freeze, side=view_side,
        ) if selected else []
        utility_by_side[view_side] = utility
        for item in utility:
            item["side"] = view_side
            evidence_moments = {}
            # Prefer release, then effect, then exact carry inventory.
            # A pre-freeze purchase stays visible but gets no fake marker.
            for field, action in (("throwTick", "release"), ("detonationTick", "effect"),
                                  ("carryTick", "freeze-end inventory")):
                tick = item.get(field)
                if type(tick) is int and freeze <= tick <= opening_end:
                    evidence_moments[field] = _moment_id(tick)
                    pins.setdefault(tick, f"{item['player']}: {item['item']} {action}")
            item["evidenceMoments"] = evidence_moments
            item["moment"] = next(iter(evidence_moments.values()), None)

    flash_pins = {}
    flash_coverage = {"status": "unavailable", "reason": "unverified_window"}
    if digest is not None and window.get("roundPhase") != "overtime":
        utility_by_side, flash_coverage, flash_pins = plan_opening_flashes(
            events, roster, window, digest, utility_by_side
        )
    combat = {}
    contacts = select_contacts(events, roster, freeze_tick=freeze, end_tick=end, full_combat=combat)
    for key, label in (("firstDamage", "First opposing damage"),
                       ("firstKill", "First opposing kill"), ("finalKills", "Score-tick kill")):
        for contact in contacts[key]:
            pins.setdefault(contact["tick"], label)
    for tick, label in flash_pins.items():
        pins.setdefault(tick, label)  # Existing event labels can share this cursor.
    plant, plant_coverage = select_plant(events, window, roster, map_name, label_time=_moment_label)
    packet = {"combat": combat, "utility": _batch2_native_utility(events, roster, freeze, end),
              "bomb_terminal":bomb_terminal(events.get("_nativeEvents",events),window,plant)}
    if map_name == "de_mirage" and window.get("roundPhase") == "regulation_buy":
        from .scout_batch3_native import native_landing_packet
        packet["batch3"] = native_landing_packet(utility_source.cached_smoke_rows(), roster, window, map_name)
    return (pins, utility_by_side, contacts, flash_coverage, plant, plant_coverage, packet)


def _reserve_ct_settle_tick(tick, requested, limit):
    if type(tick) is int and tick not in requested and len(requested) < limit:
        requested.add(tick)
        return True
    return False


def _format_round(parser, utility_source, extract_utility, indexed, sampled_ticks,
                  window, header, digest, team, overlay, events, map_name, overlay_status,
                  *, plan=None, roster=None, economy=None, plant_pin_added=False):
    map_label = SUPPORTED_MAPS[map_name]
    patch_version = header.get("patch_version")
    projection_source = _projection_source(map_name, patch_version)
    freeze, end = window["freezeEndTick"], window["roundEndTick"]
    rate = window["tickRate"]
    opening_end = min(end, freeze + 10 * rate)
    compact = plan is not None
    step = rate if compact else rate // 4
    if roster is None:
        roster = _roster(indexed.get(freeze, {}))
    ct, t = (_team(roster, side) for side in ("CT", "T"))
    if not roster and not compact:
        raise ValueError("No historical player-side snapshot at regulation freeze end")
    side = _select_side(team, ct, t)
    ct_name, t_name = ct or "CT team (name unavailable)", t or "T team (name unavailable)"
    census = freeze + 5 * rate
    position_kwargs = {"map_name": map_name, "patch_version": patch_version}
    round_plan = plan or _plan_round(
        utility_source, extract_utility, roster, window, events, digest=digest, map_name=map_name
    )
    pins, utility_by_side, contacts = round_plan[:3]
    flash_coverage = (round_plan[3] if len(round_plan) > 3 else
                      {"status": "unavailable", "reason": "unverified_window"})
    team_options = []
    pistol_setup = not compact or window.get("roundPhase") == "regulation_pistol"
    for view_side, name, other in (("CT", ct_name, t_name), ("T", t_name, ct_name)):
        setup, known, summary, opening = _opening_labels(
            roster, view_side, indexed, freeze=freeze, score=end, rate=rate,
            map_name=map_name, repeated=pistol_setup)
        team_options.append({"team": name, "opponent": other, "side": view_side,
                             "setup": setup, "known": known, "summary": summary,
                             "openingPositionSample": opening,
                             "openingSetupRule": "same_five_native_labels_at_5_10" if pistol_setup else None,
                             "utility": utility_by_side[view_side]})
    raw_plant, plant_coverage = round_plan[4:6]
    if not compact:
        from .scout_tactics import ct_settle_tick
        from .trade_pins import MAX_POSITION_TICKS
        sampled_set = set(sampled_ticks)
        extra_ticks = set(pins) - sampled_set
        # Do not turn a plant into another positional pass on a pistol
        # that did not already need the legacy exact evidence request.
        if raw_plant and (raw_plant["tick"] in sampled_set or extra_ticks):
            requested = set(indexed) | sampled_set | extra_ticks
            plant_pin_added = reserve_plant_pin(raw_plant, pins, requested, MAX_POSITION_TICKS)
            extra_ticks = set(pins) - sampled_set
        if extra_ticks:
            target = ct_settle_tick({**window, "mapName": map_name}, contacts)
            requested = set(indexed) | sampled_set | extra_ticks
            if _reserve_ct_settle_tick(target, requested, MAX_POSITION_TICKS):
                extra_ticks.add(target)
            indexed.update(_snapshot_rows(parser, extra_ticks))
    plant = bind_plant(raw_plant, pins, indexed, map_name)
    added_moments = []
    if plant_pin_added:
        if plant["moment"] is None:
            pins.pop(plant["tick"], None)
        else:
            # The exact-tick actor check can invalidate an event's site label.
            pins[plant["tick"]] = f"Bomb planted ({plant['site']})" if plant["site"] else "Bomb planted"
            added_moments.append(plant["moment"])
    moments = {tick: _positions(roster, indexed.get(tick, {}), overlay, **position_kwargs)
               for tick in pins}
    bind_opening_flash_moments(utility_by_side, moments, pins)
    for view in team_options:
        view["setupSnapshots"] = [_setup_snapshot(
            roster, view["side"], indexed, target_tick=freeze + 10 * rate,
            score_tick=end, contacts=contacts, pins=pins, map_name=map_name,
        )]
    contact_positions = {}
    for combat in contact_events(contacts):
        tick = combat["tick"]
        if tick not in contact_positions:
            contact_positions[tick] = {p["id"]: p for p in _positions(
                roster, indexed.get(tick, {}), overlay, include_dead=True, **position_kwargs)}
        for role in ("attacker", "victim"):
            position = contact_positions[tick].get(combat[role + "Id"])
            if position is not None:
                combat[role + "Position"] = {
                    **position, "positionSampleTick": tick, "positionSource": "parse_ticks_exact",
                }
        effect = combat["effect"]
        if effect is not None:
            xyz = {axis.upper(): value for axis, value in effect["world"].items()}
            projected = _point_evidence(xyz, map_name, patch_version)
            if projected is not None:
                effect.update(projected)
    for view in team_options:
        for item in view["utility"]:
            for field, label in (("throwTick", "release"), ("carryTick", "freeze end")):
                tick = item.get(field)
                sample = next((p for p in moments.get(tick, []) if p["id"] == item["player_id"]), None)
                if sample and sample["nativeCallout"]:
                    item["position"] = f"{sample['callout']} ({label})"
                    item["positionEvidence"] = {
                        "sampleTick": tick, "nativeCallout": sample["nativeCallout"],
                        "world": sample["world"], "kind": label,
                        **({"calloutEvidence": sample["calloutEvidence"]}
                           if "calloutEvidence" in sample else {}),
                    }
                    break
    selected_view = next(view for view in team_options if view["side"] == side)
    report = {
        "id": f"{digest}:r{window['roundNumber']}", "map": map_label,
        "match": " vs ".join(sorted((ct_name, t_name), key=str.casefold)),
        "round": window["roundNumber"], **selected_view, "teamOptions": team_options,
        "openingMoment": _moment_id(census) if census in pins else _moment_id(freeze),
        "roster": roster,
        "moments": [{"id": _moment_id(tick), "label": label, "time": _moment_label(tick, freeze, rate),
                     "tick": tick, "players": moments[tick]}
                    for tick, label in sorted(pins.items())],
        "routes": _routes(roster, indexed, sampled_ticks, map_name=map_name),
        "contacts": contacts, "flashImpactCoverage": flash_coverage,
        "plant": plant, "plantEvidenceCoverage": plant_coverage,
        "tacticalAddedMomentIds": added_moments,
        **({"economy": economy} if economy is not None else {}),
        "source": {
            **window, "demoSha256": digest, "parser": "demoparser2",
            "parserVersion": version("demoparser2"), "mapName": map_name,
            "patchVersion": patch_version, "tickClock": "demo",
            "openingEndTick": opening_end, "snapshotTick": census if census <= end else None,
            "positionSampleStepTicks": step, **projection_source,
            "calloutMethod": "native last_place_name; map volume unverified",
            **({"localOverlay": dict(overlay.metadata)} if overlay is not None else {}),
            **({"localOverlayStatus": overlay_status} if overlay_status else {}),
            "setupMethod": "alive selected-side native callouts at freeze end + 5 seconds; not a hold",
        },
    }

    remember_setup(report, pins, pistol_setup)
    if not compact:
        _attach_tactical(report, roster, sampled_ticks, indexed, overlay, patch_version,
                         batch2_input=round_plan[6])
        _attach_replay_overlay(report, events)
    return report


def _attach_replay_overlay(report, events):
    from .scout_replay_overlays import with_replay_overlays
    streams = events.get("_replayEvents")
    if isinstance(streams,dict):
        report["moments"] = with_replay_overlays(report, streams, _point_evidence)


def _attach_player_states(report,indexed,*,freeze_actors=None):
    # Build only after all exact-tick pin ownership and timers are finalized.
    if block := collect_player_states(report,indexed,freeze_actors=freeze_actors):
        report["player_states"] = block


def _awp_inventory_holders(economy, freeze_tick):
    """Project exact verified inventory to AWP holder IDs without sending raw gear."""
    holders = {side: None for side in ("CT", "T")}
    if economy.get("snapshotStatus") != "read" or economy.get("sampleTick") != freeze_tick:
        return holders
    for side, kit in economy["sides"].items():
        if side not in holders or kit.get("side") != side or kit.get("coverage") != "complete":
            continue
        players = kit.get("players", ())
        if (len(players) != 5 or any(
                player.get("complete") is not True or player.get("side") != side
                or player.get("sampleTick") != freeze_tick
                or _pid(player.get("playerId")) is None
                or not isinstance(player.get("inventoryItemIds"), list)
                or not player["inventoryItemIds"]
                or any(type(item) is not int or item <= 0 for item in player["inventoryItemIds"])
                for player in players)
                or len({_pid(player["playerId"]) for player in players}) != 5):
            continue
        holders[side] = [player["playerId"] for player in players if 9 in player["inventoryItemIds"]]
    return holders


def _native_tactical_frame(tick, rows, roster, map_name):
    if not rows:
        return None
    players = []
    for actor in roster:
        item = rows.get(actor["id"])
        if (snapshot_row(tick, item, actor["id"])
                and _SIDES.get(item.get("team_num")) == actor["side"]
                and type(item.get("is_alive")) is bool):
            native = _text(item.get("last_place_name"))
            players.append({"id": actor["id"], "side": actor["side"], "isAlive": item["is_alive"],
                            "nativeCallout": native, "callout": _display_callout(native, map_name),
                            "world": _world(item)})
    return {"tick": tick, "players": players} if players else None


def _attach_tactical(report, roster, sampled_ticks, indexed, overlay, patch_version,
                     *, awp_holders_by_side=None, batch2_input=None):
    """Derive tactics from existing actual samples, then bind optional timeline cursors."""
    from .scout_tactics import bind_tactics, classify_round, ct_settle_tick

    remember_tactical(report, sampled_ticks, indexed, awp_holders_by_side, batch2_input)
    source, contacts = report["source"], report["contacts"]
    map_name = source["mapName"]
    frames = [frame for tick in sampled_ticks
              if (frame := _native_tactical_frame(tick, indexed.get(tick), roster, map_name))]
    hits = [row["tick"] for row in contacts.get("firstDamage", ()) if type(row.get("tick")) is int]
    kills = [row["tick"] for row in contacts.get("firstKill", ()) if type(row.get("tick")) is int]
    window = {**source, "firstOpposingDamageTick": min(hits, default=None),
              "firstOpposingContactTick": min(hits + kills, default=None),
              "plantEvidenceCoverage": report["plantEvidenceCoverage"]}
    usable = {row["tick"] for row in frames}
    target = ct_settle_tick(window, contacts)
    ct_sample = (_native_tactical_frame(target, indexed.get(target), roster, map_name)
                 if target is not None and target not in usable else None)
    ct_frames = sorted([*frames, ct_sample], key=lambda item: item["tick"]) if ct_sample else frames
    plans = [classify_round(
        side=view["side"], roster=roster, frames=ct_frames if view["side"] == "CT" else frames,
        routes=report["routes"], contacts=contacts, plant=report["plant"],
        window=window, retained_moments=None,
    ) for view in report["teamOptions"]]
    if ct_sample:
        usable.add(target)
    moments = report["moments"]
    retained = {m["tick"]: m["id"] for m in moments
                if m["id"] == _moment_id(m["tick"]) and
                any(snapshot_row(m["tick"], row) for row in indexed.get(m["tick"], {}).values())}
    for plan in plans:
        openings = [(plan.get("anchorTick"), "Tactical evidence")]
        openings.extend((push.get("startTick"), "Early pressure evidence")
                        for push in (plan.get("earlyAggression") or ())[:2])
        for tick, label in openings:
            if type(tick) is not int or tick in retained or tick not in usable:
                continue
            if any(m["tick"] == tick or m["id"] == _moment_id(tick) for m in moments):
                continue
            mid = _moment_id(tick)
            retained[tick] = mid
            report["tacticalAddedMomentIds"].append(mid)
            moments.append({"id": mid, "label": label,
                            "time": _moment_label(tick, source["freezeEndTick"], source["tickRate"]),
                            "tick": tick, "players": _positions(
                                roster, indexed[tick], overlay, map_name=map_name, patch_version=patch_version)})
    moments.sort(key=lambda item: item["tick"])
    for view, plan in zip(report["teamOptions"], plans, strict=True):
        view["tactics"] = bind_tactics(plan, retained)
        if view["side"] == report["side"]:
            report["tactics"] = view["tactics"]
    _attach_batch1(report, roster, frames, indexed, overlay, patch_version, window,
                   awp_holders_by_side=awp_holders_by_side)
    if batch2_input is not None:
        _attach_batch2(report, roster, ct_frames, indexed, window, batch2_input)


_BATCH2_NATIVE_EFFECTS = ("flashbang_detonate", "hegrenade_detonate", "smokegrenade_detonate")
_BATCH2_MAX_EFFECTS = 128


def _batch2_native_utility(events, roster, freeze, end):
    """Take effect-location labels only; actor place and unchecked geometry are not effects."""
    t_actors = {p["id"] for p in roster if p["side"] == "T"}
    result = []
    for name in _BATCH2_NATIVE_EFFECTS:
        rows = events.get(name)
        if not isinstance(rows, (list, tuple)):
            continue
        for row in rows:
            if not isinstance(row, dict) or row.get("is_warmup_period") is not False:
                continue
            tick = row.get("tick")
            if (type(tick) is not int or not freeze <= tick <= end
                    or _pid(row.get("user_steamid")) not in t_actors
                    or _SIDES.get(row.get("user_team_num")) != "T"):
                continue
            place = _text(row.get("detonation_last_place_name"))
            entity = row.get("entityid")
            if place and type(entity) is int and entity >= 0:
                result.append({"id": f"{name}:{tick}:{entity}", "tick": tick, "side": "T", "source": name,
                               "nativeCallout": place, "entityId": entity,
                               "locationSource": "native_effect_callout"})
                if len(result) > _BATCH2_MAX_EFFECTS:
                    return []  # Never claim first pressure from a truncated stream.
    collisions = Counter((r["source"], r["tick"], r["entityId"]) for r in result)
    return sorted([r for r in result if collisions[r["source"], r["tick"], r["entityId"]] == 1],
                  key=lambda r: (r["tick"], r["source"], r["entityId"]))


def _batch2_death_liveness(combat, captured, report):
    """Reuse the verifier's existing regulation death read, never infer a missing alive field."""
    if captured is None or captured.digest != report["source"].get("demoSha256") or not combat.get("kill"):
        return combat
    wanted = Counter((row["tick"], row["attackerId"], row["victimId"]) for row in combat["kill"])
    found = defaultdict(list)
    number = report["round"]
    for native in captured.rows:
        if not isinstance(native, dict) or type(native.get("tick")) is not int:
            continue
        key = (native["tick"], _pid(native.get("attacker_steamid")), _pid(native.get("user_steamid")))
        if wanted[key] != 1:
            continue
        found[key].append(native)

    result = []
    for row in combat["kill"]:
        candidates = found[row["tick"], row["attackerId"], row["victimId"]]
        if len(candidates) == 1:
            sample, = candidates
            if (sample.get("is_warmup_period") is False and type(sample.get("total_rounds_played")) is int
                    and sample["total_rounds_played"] == number - 1
                    and _SIDES.get(sample.get("attacker_team_num")) == row["attackerSide"]
                    and _SIDES.get(sample.get("user_team_num")) == row["victimSide"]
                    and type(sample.get("attacker_is_alive")) is bool):
                row = {**row, "attackerAliveAtEvent": sample["attacker_is_alive"]}
        result.append(row)
    return {**combat, "kill": result}


def _attach_batch2(report, roster, route_frames, indexed, window, packet):
    """Only private, already captured evidence reaches the pure calculator."""
    from .scout_batch2 import derive_batch2

    freeze, end, map_key = (window[k] for k in ("freezeEndTick", "roundEndTick", "mapName"))
    # The dedicated pistol path independently pairs a live native round_end
    # with a winner, but historically named its score boundary roundEndTick.
    # Attest it privately for Batch 2 without changing published source fields.
    pair = (window.get("roundNumber"), window.get("regulationHalf"))
    if ("scoreEndTick" not in window and window.get("roundPhase") is None
            and (pair == (1, 1) or pair == (13, 2) and window.get("verifiedRosterSwap") is True)
            and type(window.get("firstPistolFireTick")) is int
            and freeze <= window["firstPistolFireTick"] <= end
            and window.get("firstPistolWeapon") in _PISTOLS and window.get("winnerSide") in ("CT", "T")):
        window = {**window, "scoreEndTick": end}
    moments = report["moments"]
    tick_counts = Counter(m["tick"] for m in moments)
    id_counts = Counter(m["id"] for m in moments)
    retained = {m["tick"]: m["id"] for m in moments if m["id"] == _moment_id(m["tick"])
                and tick_counts[m["tick"]] == id_counts[m["id"]] == 1}
    by_tick = {frame["tick"]: frame for frame in route_frames}
    for tick in retained.keys() - by_tick.keys():
        if freeze <= tick <= end:
            if frame := _native_tactical_frame(tick, indexed.get(tick), roster, map_key):
                by_tick[tick] = frame
    # Batch 2 measures horizontal distance only. Preserve exact XY when a
    # height is unavailable without changing Batch 1's existing frame semantics.
    frames = []
    for tick in sorted(by_tick):
        source = by_tick[tick]
        raw = indexed.get(tick, {})
        players = [
            actor if actor["world"] is not None else {
                **actor, "world": _overview_world(raw[actor["id"]])
                if snapshot_row(tick, raw.get(actor["id"]), actor["id"]) else None,
            }
            for actor in source["players"]
        ]
        frames.append({**source, "players": players})
    batch3 = packet.get("batch3")
    if batch3 is not None:
        from .scout_batch3 import derive_batch3
        # Existing pins only; a real native effect can contribute without a seek.
        landings = [{**item, "moment": retained.get(item["tick"])} for item in batch3["landings"]]
    for view in report["teamOptions"]:
        view["tactics"]["batch2"] = derive_batch2(
            side=view["side"], roster=roster, frames=frames, routes=report["routes"],
            contacts=report["contacts"], plant=report["plant"], utility=packet["utility"],
            trade_evidence=report.get("tradeEvidence"), tactics=view["tactics"], window=window,
            combat=packet["combat"], bomb_terminal=packet.get("bomb_terminal"), retained_moments=retained,
        )
        if batch3 is not None:
            view["tactics"]["batch3"] = derive_batch3(
                side=view["side"], roster=roster, frames=frames, landings=landings,
                coverage=batch3["coverage"], plant=report["plant"], window=window,
                tactics=view["tactics"], retained_moments=retained,
            )


_BATCH1_MAX_NEW_MOMENTS = 4


def _attach_batch1(report, roster, route_frames, indexed, overlay, patch_version,
                   window, *, awp_holders_by_side):
    """Add Batch 1 summaries using only existing exact route and evidence reads."""
    from .scout_batch1 import batch1_anchor_ticks, bind_batch1, derive_batch1

    freeze, end, rate = (window[key] for key in ("freezeEndTick", "roundEndTick", "tickRate"))
    map_name = window["mapName"]
    if (window.get("roundPhase") is None and window.get("roundNumber") in (1, 13)
            and type(window.get("firstPistolFireTick")) is int
            and freeze <= window["firstPistolFireTick"] <= end):
        # The legacy dedicated pistol route verifies the pistol independently,
        # but does not expose its phase in report.source. Keep that wire intact.
        window = {**window, "roundPhase": "regulation_pistol"}
    moments = report["moments"]
    moment_ticks = Counter(m["tick"] for m in moments)
    moment_ids = Counter(m["id"] for m in moments)
    retained = {m["tick"]: m["id"] for m in moments if m["id"] == _moment_id(m["tick"])
                and moment_ticks[m["tick"]] == moment_ids[m["id"]] == 1}
    by_tick = {frame["tick"]: frame for frame in route_frames}
    for tick in retained.keys() - by_tick.keys():
        if freeze <= tick <= end:
            if frame := _native_tactical_frame(tick, indexed.get(tick), roster, map_name):
                by_tick[tick] = frame
    frames = [by_tick[tick] for tick in sorted(by_tick)]
    signals = [derive_batch1(
        side=view["side"], roster=roster, frames=frames, routes=report["routes"],
        contacts=report["contacts"], plant=report["plant"], window=window,
        tactics=view["tactics"], economy=report.get("economy"),
        awp_player_ids_by_side=awp_holders_by_side,
    ) for view in report["teamOptions"]]

    # New entries refer only to already read route samples. Keep ownership
    # separate so byte pressure first drops Batch 1, not prior tactical/flash pins.
    added = []
    candidates = dict.fromkeys(tick for signal in signals for tick in batch1_anchor_ticks(signal))
    for tick in candidates:
        if len(added) >= _BATCH1_MAX_NEW_MOMENTS:
            break
        if type(tick) is not int or tick not in by_tick or tick in moment_ticks:
            continue
        mid = _moment_id(tick)
        if mid in moment_ids:
            continue
        players = _positions(roster, indexed[tick], overlay, map_name=map_name, patch_version=patch_version)
        if not players:
            continue
        added.append(mid)
        retained[tick] = mid
        moments.append({"id": mid, "label": "Scout brief evidence",
                        "time": _moment_label(tick, freeze, rate), "tick": tick, "players": players})
    if added:
        report["batch1AddedMomentIds"] = added
        moments.sort(key=lambda item: item["tick"])
    for view, signal in zip(report["teamOptions"], signals, strict=True):
        view["tactics"].update(bind_batch1(signal, retained))
