"""Standalone canonical regulation-round ledger for CS2 MR12 evidence.

Boundary selection is recording-scoped. The arithmetic result caption is not
a round ID. No economy label or tactical claim is created by this module.
"""

from .scout_extract import (
    _live, _rate, _regulation_swap, _result, _roster, _round_lifecycle,
    _select_first_pistol, _select_regulation_pistols, _snapshot_rows, _tick,
)


LEDGER_VERSION = "mr12-native-windows-v1"
_EVENT_NAMES = (
    "begin_new_match", "round_start", "round_freeze_end", "round_end",
    "round_announce_last_round_half", "weapon_fire",
)
_OVERTIME_PROP = "CCSGameRulesProxy.CCSGameRules.m_nOvertimePlaying"
_GAME_FIELDS = ("is_warmup_period", "total_rounds_played", "game_time", "game_phase",
                "is_match_started", _OVERTIME_PROP)


def _opposite(side):
    return "CT" if side == "T" else "T"


def _int(value):
    return value if type(value) is int else None


def _clock_value(value):
    if type(value) is int and value >= 0:
        return value
    if type(value) is float and 0 <= value < float("inf"):
        return value
    return None


def _epoch_metadata(events, first=None):
    return {
        "nativeMatchMarkers": [_tick(row) for row in events.get("begin_new_match", [])],
        "nativeWarmupFreezeTicks": [_tick(row) for row in events.get("round_freeze_end", [])
                                    if row.get("is_warmup_period") is True],
        "liveMatchStartTick": first["liveMatchStartTick"] if first else None,
        "preMatchKnifeWindows": first["preMatchKnifeWindows"] if first else [],
        "scoreConvention": "wins by team’s side at the first regulation freeze",
    }


def _empty(reason, *, state="unverified", source=None):
    return {
        "version": LEDGER_VERSION, "tickClock": "demo", "tickRate": None, "rounds": [],
        "source": source or {},
        "overtimeCoverage": _unknown_overtime("tied_regulation_unverified"),
        "coverage": {"state": state, "verifiedRounds": 0, "nextRoundNumber": 1,
                     "stopReason": reason, "initialSideWins": None},
    }


def _validated(events):
    if not isinstance(events, dict):
        return False
    for key in _EVENT_NAMES:
        rows = events.get(key, ())
        if not isinstance(rows, (list, tuple)):
            return False
        for row in rows:
            if not isinstance(row, dict) or _int(row.get("tick")) is None or row["tick"] < 0:
                return False
    return True


def _roster_snapshot(rosters, index):
    supplied = rosters.get(index, ())
    if not isinstance(supplied, (list, tuple)):
        return []
    result = []
    for row in supplied:
        if not isinstance(row, dict):
            continue
        pid, side = row.get("id"), row.get("side")
        if isinstance(pid, str) and pid and side in ("T", "CT"):
            result.append({"id": pid, "side": side})
    return result


def _same_lineup_at(rosters, counter, expected):
    actual = _roster_snapshot(rosters, counter)
    return len(actual) == 10 and {p["id"]: p["side"] for p in actual} == expected


def _overtime(row, *, freeze=False):
    n = _int(row.get("overtime_playing"))
    native = _int(row.get(_OVERTIME_PROP)) if freeze else None
    return (row.get("is_overtime") is True or
            (n is not None and n > 0) or (native is not None and native > 0))


def _unknown_overtime(reason):
    return {"state": "not_established", "reason": reason, "evidence": None}


def _observe_overtime(events, rounds, regulation_state, wins):
    """Report a positive native OT freeze, not any OT round data or count.

    Phase IDs alone are not proof: phase 4 is also observed in a native
    regulation halftime transition. A scoring event can carry post-score
    game state; use the first post-tie freeze and a distinct native start.
    """
    if (regulation_state != "complete" or len(rounds) != 24 or
            wins != {"CT": 12, "T": 12}):
        return _unknown_overtime("tied_regulation_unverified")
    score = rounds[-1]["scoreEndTick"]
    after = sorted((r for r in events.get("round_freeze_end", ()) if _tick(r) > score), key=_tick)
    # Do not skip ahead past a missing, duplicated, warmup or restarted boundary.
    boundary_reason = "contiguous_native_overtime_boundary_unverified"
    if not after:
        return _unknown_overtime(boundary_reason)
    row = after[0]
    freeze = _tick(row)
    if (not _live(row) or row.get("is_match_started") is False or
            _int(row.get("total_rounds_played")) != 24 or
            sum(_tick(r) == freeze for r in after) != 1):
        return _unknown_overtime(boundary_reason)
    if any(score < _tick(r) <= freeze for r in events.get("begin_new_match", ())):
        return _unknown_overtime(boundary_reason)
    starts = [r for r in events.get("round_start", ()) if score < _tick(r) <= freeze]
    if (len(starts) != 1 or _tick(starts[0]) >= freeze or not _live(starts[0]) or
            starts[0].get("is_match_started") is False or
            _int(starts[0].get("total_rounds_played")) != 24):
        return _unknown_overtime(boundary_reason)
    if any(score < _tick(r) < freeze for r in events.get("round_end", ())):
        return _unknown_overtime(boundary_reason)
    native = _int(row.get(_OVERTIME_PROP))
    if native is None or native <= 0:
        return _unknown_overtime("native_overtime_signal_unverified")
    return {
        "state": "observed", "reason": "native_overtime_freeze_observed",
        "evidence": {
            "event": "round_freeze_end", "tickClock": "demo",
            "regulationScoreEndTick": score, "roundStartTick": _tick(starts[0]),
            "freezeEndTick": freeze, "completedBeforeFreeze": 24,
            "nativeProperty": _OVERTIME_PROP, "nativeValue": native,
            "nativeGamePhase": _int(row.get("game_phase")),
        },
    }


def _native_round(window, ordinal, freeze_row, start_row, round_rate, roster, terminal_proof=None):
    start, freeze, score_tick, score_row = window
    try:
        seen_rate = _rate(freeze_row, score_row)
    except ValueError:
        seen_rate = None
    return {
        "number": ordinal,
        "phase": "regulation_pistol" if ordinal in (1, 13) else "regulation_buy",
        "regulationHalf": 1 if ordinal <= 12 else 2,
        "roundStartTick": start, "freezeEndTick": freeze,
        "scoreEndTick": score_tick, "roundEndTick": score_tick,
        "tickClock": "demo", "tickRate": round_rate,
        "clockCheck": "same_rate" if seen_rate == round_rate else "unverified_local_game_time",
        "winnerSide": _result(score_row),
        "roster": roster,
        "source": {
            "rawStartRound": _int(start_row.get("round")),
            "rawEndRound": _int(score_row.get("round")),
            "completedBeforeFreeze": _int(freeze_row.get("total_rounds_played")),
            "completedAtScore": _int(score_row.get("total_rounds_played")),
            "startGameTime": _clock_value(start_row.get("game_time")),
            "freezeGameTime": _clock_value(freeze_row.get("game_time")),
            "scoreGameTime": _clock_value(score_row.get("game_time")),
            # Native numeric phase values vary with match setup. Retain, do not
            # equate the value to a verified half or overtime without other evidence.
            "freezeGamePhase": _int(freeze_row.get("game_phase")),
            "scoreGamePhase": _int(score_row.get("game_phase")),
            "scoreReason": score_row.get("reason") if type(score_row.get("reason")) in (str, int) else None,
            **(terminal_proof or {}),
        },
    }


def build_round_ledger(events, *, rosters_by_counter=None):
    """Build the verified prefix of one live MR12 recording.

    `events` are decoder-native lifecycle rows. `rosters_by_counter` maps the
    completed-round counter at exact freeze end to rows containing `id`/side.
    R13 and later require the existing MR12 announcement/pistol/side-swap
    proof and a continuous observed 5v5 lineage. A roster change after half
    is conservative unknown until the team identities are separately verified.
    Consumers can use only returned round+phase+freeze+roster facts, not infer
    negatives or buy types from unverified suffixes.
    """
    if not _validated(events):
        return _empty("invalid_native_event_stream")
    try:
        first = _select_first_pistol(events)
        boundary, _, _, completed = _round_lifecycle(events)
        pistols, phase_gap = _select_regulation_pistols(events)
    except ValueError:
        return _empty("first_regulation_pistol_unverified", source=_epoch_metadata(events))

    if rosters_by_counter is None:
        rosters_by_counter = {}
    if not isinstance(rosters_by_counter, dict):
        raise ValueError("Historical freeze rosters must be keyed by completed-round counter")
    clean_rosters = {counter: _roster_snapshot(rosters_by_counter, counter) for counter in range(24)}
    halftime_ok = len(pistols) == 2 and _regulation_swap(clean_rosters)
    first_roster = {p["id"]: p["side"] for p in clean_rosters[0]}
    known_first = len(first_roster) == 10 and list(first_roster.values()).count("CT") == 5
    expected_second = ({p["id"]: p["side"] for p in clean_rosters[12]} if halftime_ok else {})
    candidates = sorted((r for r in events.get("round_freeze_end", [])
                         if _tick(r) >= boundary and r.get("is_warmup_period") is not True), key=_tick)
    starts = sorted((r for r in events.get("round_start", [])
                     if r.get("is_warmup_period") is not True), key=_tick)
    scores = sorted((r for r in events.get("round_end", []) if _live(r) and _result(r)), key=_tick)
    half_announcements = [_tick(r) for r in events.get("round_announce_last_round_half", [])
                          if _tick(r) >= boundary and r.get("is_warmup_period") is not True]
    matches = []
    wins = {"CT": 0, "T": 0}
    state, why, details = "partial", "recording_coverage_ended", None
    for index in range(min(24, len(candidates))):
        row = candidates[index]
        ordinal = index + 1
        if not _live(row) or _int(row.get("total_rounds_played")) != index:
            state, why = "unverified", "non_contiguous_regulation_counter"
            break
        if index + 1 < len(candidates) and candidates[index+1].get("total_rounds_played") == index:
            state, why = "unverified", "duplicate_playable_counter"
            break
        if _overtime(row, freeze=True):
            state, why = "unverified", "overtime_before_regulation_verified"
            break
        if index == 12 and not halftime_ok:
            state, why = "unverified", "second_regulation_half_unverified"
            details = phase_gap or "The same 5v5 side swap could not be verified."
            break
        if 0 < index < 12 and known_first and clean_rosters[index]:
            if any(p["id"] in first_roster and first_roster[p["id"]] != p["side"]
                   for p in clean_rosters[index]):
                state, why = "unverified", "observed_side_swap_before_round_13"
                break
        if index > 12 and not _same_lineup_at(clean_rosters, index, expected_second):
            state, why = "unverified", "later_regulation_roster_unverified"
            break
        native_window = completed(row)
        if native_window is None:
            state, why = "unverified", "incomplete_native_round_window"
            break
        start, freeze, score_tick, score = native_window
        preceding_end = matches[-1]["scoreEndTick"] if matches else boundary - 3
        if start <= preceding_end or _overtime(score):
            state, why = "unverified", "overlapping_or_nonregulation_window"
            break
        if not index and freeze != first["freezeEndTick"]:
            state, why = "unverified", "first_pistol_freeze_mismatch"
            break
        ordered_starts = [r for r in starts if preceding_end < _tick(r) < freeze]
        if len(ordered_starts) != 1 or _tick(ordered_starts[0]) != start:
            state, why = "unverified", "ambiguous_round_start"
            break
        next_boundary = min((_tick(r) for r in starts if _tick(r) > freeze), default=float("inf"))
        competing = [r for r in scores if freeze < _tick(r) < next_boundary]
        if len(competing) != 1:
            state, why = "unverified", "multiple_score_events_for_round"
            break
        counter_at_end = _int(score.get("total_rounds_played"))
        if counter_at_end is not None and counter_at_end not in (index, ordinal):
            state, why = "unverified", "score_counter_does_not_match_freeze"
            break
        if index < 11 and any(start <= tick < next_boundary for tick in half_announcements):
            state, why = "unverified", "halftime_marker_before_round_12"
            break
        try:
            rate = _rate(row, score)
        except ValueError:
            rate = None
        if rate is not None and rate != first["tickRate"]:
            state, why = "unverified", "native_tick_rate_conflict"
            break
        proof = None
        if index == 0:
            proof = {"firstPistolFireTick": first["firstPistolFireTick"]}
        elif index == 12:
            proof = {"firstPistolFireTick": pistols[1]["firstPistolFireTick"],
                     "lastRoundOfHalfTick": pistols[1]["lastRoundOfHalfTick"],
                     "verifiedRosterSwap": True}
        current = _native_round(native_window, ordinal, row, ordered_starts[0], first["tickRate"],
                                clean_rosters[index], proof)
        matches.append(current)
        winner = current["winnerSide"]
        wins[winner if index < 12 else _opposite(winner)] += 1
        if max(wins.values()) == 13:
            state, why = "complete", "regulation_decided"
            break
        if ordinal == 24:
            state, why = "complete", "regulation_round_cap"
            break
    return {
        "version": LEDGER_VERSION, "tickClock": "demo", "tickRate": first["tickRate"],
        "rounds": matches, "source": _epoch_metadata(events, first),
        "overtimeCoverage": _observe_overtime(events, matches, state, wins),
        "coverage": {
            "state": state, "verifiedRounds": len(matches),
            "nextRoundNumber": None if state == "complete" else len(matches) + 1,
            "stopReason": why, "detail": details, "initialSideWins": wins if matches else None,
        },
    }


def _decoder_failure(exc):
    return isinstance(exc, Exception) or type(exc).__name__ == "PanicException"


def extract_round_ledger(parser, *, demo_sha256=None):
    """Read one initialized recording; a caller-supplied bytes hash scopes later joins."""
    if demo_sha256 is not None and (
        not isinstance(demo_sha256, str) or len(demo_sha256) != 64
        or any(char not in "0123456789abcdef" for char in demo_sha256)
    ):
        raise ValueError("Expected a verified lowercase SHA-256 of the recording bytes")

    def source_context(ledger, roster_status):
        source = ledger["source"]
        source["parser"] = "demoparser2"
        source["rosterSampling"] = roster_status
        source["demoSha256"] = demo_sha256
        try:
            header = parser.parse_header()
            if isinstance(header, dict):
                for field, prop in (("mapName", "map_name"), ("patchVersion", "patch_version")):
                    value = header.get(prop)
                    if type(value) in (str, int):
                        source[field] = value
        except BaseException as exc:
            if not _decoder_failure(exc):
                raise
        return ledger

    try:
        events = {name: frame.to_dict("records") for name, frame in parser.parse_events(
            list(_EVENT_NAMES), other=list(_GAME_FIELDS)
        )}
    except BaseException as exc:
        if not _decoder_failure(exc):
            raise
        return source_context(_empty("native_decoder_unavailable"), "unavailable")
    if not _validated(events):
        return source_context(build_round_ledger(events), "not_attempted")
    try:
        first = _select_first_pistol(events)
    except ValueError:
        return source_context(build_round_ledger(events), "not_attempted")
    boundary = first["liveMatchStartTick"]
    candidates = [(row["total_rounds_played"], row["tick"]) for row in events.get("round_freeze_end", [])
                  if _live(row) and _tick(row) >= boundary
                  and _int(row.get("total_rounds_played")) is not None
                  and 0 <= row["total_rounds_played"] < 24]
    ticks = {tick for _, tick in candidates}
    if not ticks:
        return source_context(build_round_ledger(events), "not_attempted")
    try:
        sampled = _snapshot_rows(parser, ticks)
    except BaseException as exc:
        if not _decoder_failure(exc):
            raise
        return source_context(build_round_ledger(events), "unavailable")
    # Scope each roster to an exact observed freeze tick. Duplicate native
    # counters cannot be overwritten into a supposedly reliable roster.
    counters = {counter for counter, _ in candidates}
    rosters = {counter: _roster(sampled.get(same[0], {})) for counter in counters
               if len(same := [tick for count, tick in candidates if count == counter]) == 1}
    return source_context(build_round_ledger(events, rosters_by_counter=rosters), "read")
