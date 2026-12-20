"""Exact native bomb-plant facts with optional, independently verified replay links."""

# Native place labels, never numeric trigger/brush IDs or geometry inference.
_SITE_LABELS = {"BombsiteA": "A", "BombsiteB": "B"}
_SITE_MAPS = frozenset(("de_dust2", "de_mirage", "de_ancient"))
_EVENT = "bomb_planted"


def _text(value):
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value if value and len(value) <= 64 and value.isascii() and value.isprintable() else None


def _pid(raw):
    value = str(raw)
    return (value if 0 < len(value) <= 20 and value.isascii() and value.isdecimal()
            and 0 < int(value) < 2**64 else None)


def _site(native, map_key):
    return _SITE_LABELS.get(native) if map_key in _SITE_MAPS else None


def _coverage(status, reason=None):
    return {"status": status, "reason": reason, "source": _EVENT}


def select_plant(events, window, roster, map_key, *, label_time):
    """Bind at most one live native event to the verified, inclusive score window.

    A missing stream or ambiguity is never a claim that no plant happened.
    A verified event can have an unresolved planter, site, or replay link.
    """
    rows = events.get(_EVENT)
    if not isinstance(rows, (list, tuple)):
        return None, _coverage("unavailable", "native_stream_unavailable")
    freeze, end, rate = (window.get(k) for k in ("freezeEndTick", "roundEndTick", "tickRate"))
    score = window.get("scoreEndTick")
    if not (type(freeze) is type(end) is type(rate) is int and 0 <= freeze < end and rate > 0):
        return None, _coverage("unavailable", "unverified_round_clock")
    if type(score) is int:
        if not freeze <= score <= end:
            return None, _coverage("unavailable", "unverified_score_clock")
        end = score
    number = window.get("roundNumber")
    valid = []
    for native in rows:
        if not isinstance(native, dict):
            return None, _coverage("partial", "malformed_native_row")
        if native.get("is_warmup_period") is True:
            continue
        tick = native.get("tick")
        if type(tick) is not int or tick < 0:
            return None, _coverage("partial", "malformed_native_tick")
        if not freeze <= tick <= end:
            continue
        if native.get("is_warmup_period") is not False or native.get("is_match_started") is False:
            return None, _coverage("partial", "unverified_event_phase")
        counter = native.get("total_rounds_played")
        if (counter is not None and type(number) is int and
                (type(counter) is not int or counter != number - 1)):
            return None, _coverage("partial", "conflicting_round_counter")
        valid.append(native)
        if len(valid) > 1:
            # One round can have only one actual plant. Never choose the first
            # among duplicate/same-tick or multiple conflicting source rows.
            return None, _coverage("partial", "ambiguous_native_plant_rows")
    if not valid:
        return None, _coverage("none_observed", "no_live_plant_in_verified_window")

    native = valid[0]
    tick, raw_id = native["tick"], _pid(native.get("user_steamid"))
    actors = [a for a in roster if isinstance(a, dict) and raw_id and a.get("id") == raw_id]
    raw_side = native.get("user_team_num")
    if (raw_side is not None and not (type(raw_side) is int and raw_side == 2)
            or actors and (len(actors) != 1 or actors[0].get("side") != "T")):
        return None, _coverage("partial", "conflicting_planter_side")
    planter = raw_id if len(actors) == 1 else None
    callout = _text(native.get("user_last_place_name"))
    site = _site(callout, map_key) if planter or raw_side == 2 else None
    return {
        "tick": tick,
        "time": label_time(tick, freeze, rate),
        "moment": None,
        "site": site,
        "planterId": planter,
        "nativeCallout": callout,
        "evidence": {
            "source": _EVENT,
            "sitePrecision": "native_event_planter_callout" if site else "unknown",
            "actorCoverage": "historical_t_roster" if planter else "unresolved",
            "anchorCoverage": "event_only",
        },
    }, _coverage("observed")


def reserve_plant_pin(plant, pins, requested_ticks, limit):
    """Append only an optional exact plant pin within the already owned request budget."""
    if not plant or plant["tick"] in pins:
        return False
    tick = plant["tick"]
    if tick not in requested_ticks:
        if len(requested_ticks) >= limit:
            return False
        requested_ticks.add(tick)
    suffix = f" ({plant['site']})" if plant["site"] else ""
    pins[tick] = f"Bomb planted{suffix}"
    return True


def snapshot_row(tick, row, actor=None):
    return (isinstance(row, dict) and type(row.get("tick")) is int and row["tick"] == tick
            and (actor is None or _pid(row.get("steamid")) == actor))


def bind_plant(plant, pins, indexed, map_key):
    """Verify the exact tick exists; do not seek to a neighbor or an empty synthetic pin."""
    if plant is None:
        return None
    plant = {**plant, "evidence": dict(plant["evidence"])}
    tick, actor = plant["tick"], plant["planterId"]
    exact = indexed.get(tick, {})
    raw = exact.get(actor) if actor else None
    same_actor = snapshot_row(tick, raw, actor) and type(raw.get("team_num")) is int and raw["team_num"] == 2
    if same_actor:
        callout = _text(raw.get("last_place_name")) if raw.get("is_alive") is True else None
        site = _site(callout, map_key)
        if plant["site"] and site and plant["site"] != site:
            plant["site"] = None
            plant["evidence"]["sitePrecision"] = "conflicting_native_callouts"
        elif not plant["site"] and site:
            plant["nativeCallout"], plant["site"] = callout, site
            plant["evidence"]["sitePrecision"] = "exact_tick_planter_callout"
    if tick in pins and any(snapshot_row(tick, row) for row in exact.values()):
        plant["moment"] = f"tick-{tick}"
        plant["evidence"]["anchorCoverage"] = "exact_tick_retained"
    return plant
