"""Link opposing deaths from locked evidence v2 without reading a demo.

Stream coverage is separate from available positions. An empty pair list
contains no established positives, not a count of failed trade attempts.
"""

from collections import Counter
from math import dist, isfinite

_MAX_TICK = 2**53 - 1
_MAX_DEATHS = 1024  # Same limit as a saved v2 combat stream.
_MAX_FRAMES = 17000  # No new positional request.
_SIDES = {2: "T", 3: "CT", "T": "T", "CT": "CT"}


def _integer(value, cap=_MAX_TICK):
    return type(value) is int and 0 <= value <= cap


def _actor(value):
    ident = str(value) if type(value) is int and 0 < value < 2**64 else value
    if (type(ident) is str and 0 < len(ident) <= 20 and ident.isascii() and ident.isdecimal()
            and not ident.startswith("0") and 0 < int(ident) < 2**64):
        return ident
    return None


def _world(values):
    if (len(values) == 3 and all(type(v) in (int, float) and abs(v) <= 1_000_000
                                 and isfinite(v) for v in values)):
        return tuple(values)
    return None


def _side(value):
    return _SIDES.get(value) if type(value) in (int, float, str) else None


def _roster(rows):
    if type(rows) not in (list, tuple) or not 3 <= len(rows) <= 10:
        return None
    sides = {}
    for row in rows:
        if type(row) is not dict:
            return None
        actor, side = _actor(row.get("id")), row.get("side")
        if actor is None or actor in sides or type(side) is not str or side not in ("CT", "T"):
            return None
        sides[actor] = side
    return sides if set(sides.values()) == {"CT", "T"} and max(Counter(sides.values()).values()) <= 5 else None


def _packet(combat, rate):
    """Accept the native death packet, or the whole saved round with its clock."""
    if type(combat) is not dict:
        return None, None
    if "combat" not in combat:
        return combat, None
    window = combat.get("window")
    if (type(combat.get("schemaVersion")) is not int or combat["schemaVersion"] != 2
            or combat.get("tickClock") != "demo" or type(window) is not dict
            or type(combat["combat"]) is not dict
            or type(window.get("tickRate")) is not int or window["tickRate"] != rate):
        return None, None
    start, freeze, end = (window.get(k) for k in ("roundStartTick", "freezeEndTick", "roundEndTick"))
    if not all(_integer(t) for t in (start, freeze, end)) or not start <= freeze < end:
        return None, None
    return combat["combat"].get("player_death"), (freeze, end)


def _verified_deaths(rows, sides, limits, number):
    ordinals, identities, victims, counters = set(), set(), set(), set()
    deaths = []
    for row in rows:
        if type(row) is not dict or not _integer(tick := row.get("tick")):
            return None
        if limits is not None and not limits[0] <= tick <= limits[1]:
            # Native v2 capture begins at round_start; trades are playable
            # from freeze end. A row after the native score contradicts scope.
            if tick > limits[1]:
                return None
            continue
        order, native_id, completed = (row.get(k) for k in ("sourceOrdinal", "nativeEventId", "completedRounds"))
        if (row.get("isWarmup") is not False or not _integer(order, 15999) or order in ordinals
                or not _integer(completed, 23) or number is not None and completed != number - 1):
            return None
        if native_id is not None and not (_integer(native_id) or
                                         type(native_id) is str and 0 < len(native_id) <= 512 and native_id.strip()):
            return None
        # sourceOrdinal is the original saved parser table's identity.
        # Never substitute iteration index, a tick key, or another generated ID.
        ident = order if native_id is None else native_id
        if ident in identities:
            return None
        victim, attacker = row.get("victim"), row.get("attacker")
        if type(victim) is not dict or type(attacker) is not dict:
            return None
        vi, at = _actor(victim.get("steamId")), _actor(attacker.get("steamId"))
        if vi not in sides or victim.get("side") != sides[vi] or vi in victims:
            return None  # No resurrection/duplicate-lifecycle assumptions.
        if at is None:
            if row.get("weapon") not in ("world", "worldspawn") or attacker.get("steamId") is not None:
                return None
        elif at not in sides or (attacker.get("side") != sides[at]
                                 and not (at == vi and attacker.get("side") is None)):
            return None
        opposing = at is not None and at != vi and sides[at] != sides[vi]
        world = victim.get("world")
        xyz = (_world(tuple(world.get(k) for k in ("x", "y", "z")))
               if victim.get("positionSource") == "native_event_actor" and type(world) is dict else None)
        deaths.append((tick, order, ident, at, vi, opposing, xyz, attacker.get("isAlive")))
        ordinals.add(order)
        identities.add(ident)
        victims.add(vi)
        counters.add(completed)
    return sorted(deaths, key=lambda d: (d[0], d[1])) if len(counters) <= 1 else None


def _exact_frames(rows, sides):
    if type(rows) not in (list, tuple) or len(rows) > _MAX_FRAMES:
        return {}
    frames, ambiguous = {}, set()
    for packed in rows:
        if type(packed) not in (list, tuple) or len(packed) != 2 or not _integer(packed[0]):
            continue
        tick, actors = packed
        if tick in frames or tick in ambiguous:
            frames.pop(tick, None)
            ambiguous.add(tick)
            continue
        if type(actors) not in (list, tuple) or len(actors) > 64:
            ambiguous.add(tick)
            continue
        index, seen = {}, set()
        for row in actors:
            if type(row) not in (list, tuple) or not row or (actor := _actor(row[0])) not in sides:
                continue
            if actor in seen:
                index.pop(actor, None)
                continue
            seen.add(actor)
            if (len(row) in (9, 10) and row[1] is True and row[2] is True
                    and _side(row[3]) == sides[actor] and type(row[4]) is bool):
                index[actor] = (row[4], _world(tuple(row[6:9])))
        frames[tick] = index
    return frames


def _exact_moments(rows, frames, sides):
    if type(rows) not in (list, tuple) or len(rows) > _MAX_FRAMES:
        return {}
    tick_counts, id_counts = Counter(), Counter()
    valid = []
    for row in rows:
        if type(row) is not dict:
            continue
        tick, ident = row.get("tick"), row.get("id")
        if _integer(tick):
            tick_counts[tick] += 1
        if type(ident) is str:
            id_counts[ident] += 1
        if (type(ident) is not str or not _integer(tick) or ident != f"tick-{tick}"
                or not frames.get(tick) or type(row.get("players")) is not list):
            continue
        if any(type(p) is dict and (actor := _actor(p.get("id"))) in frames[tick]
               and p.get("side") == sides[actor] and p.get("isAlive") is True
               and frames[tick][actor][0] is True
               for p in row["players"]):
            valid.append((tick, ident))
    return {tick: ident for tick, ident in valid if tick_counts[tick] == id_counts[ident] == 1}


def link_trades(combat_stream, frames, roster, tick_rate):
    """Return coverage and positive pairs from saved v2 death rows and frames.

    The first argument is the v2 player_death packet or full round-native
    section. The second is the original packed array or an envelope with
    frames, optional round_number, and moments exactly as retained in the
    paired v2 recording. Partial/contradictory streams cannot verify a trade.
    The earliest eligible initial takes a response; equal-time initials use
    saved ordinal as a tie-break, never to trade at an equal tick.
    """
    def result(coverage, pairs=None):
        return {"coverage": coverage, "pairs": [] if pairs is None else pairs}

    sides = _roster(roster)
    if type(tick_rate) is not int or tick_rate not in (64, 128) or sides is None:
        return result("unknown")
    packet, limits = _packet(combat_stream, tick_rate)
    if type(packet) is not dict:
        return result("unknown")
    status, rows = packet.get("status"), packet.get("rows")
    if status == "partial":
        return result("partial")
    if status not in ("observed", "none_observed"):
        return result("unknown")
    if (type(rows) not in (list, tuple) or len(rows) > _MAX_DEATHS
            or bool(rows) != (status == "observed")):
        return result("partial")

    envelope = frames if type(frames) is dict else {"frames": frames}
    number = envelope.get("round_number")
    if number is not None and (not _integer(number, 24) or number == 0):
        return result("unknown")
    deaths = _verified_deaths(rows, sides, limits, number)
    if deaths is None:
        return result("partial")
    raw = _exact_frames(envelope.get("frames"), sides) if deaths else {}
    retained = _exact_moments(envelope.get("moments"), raw, sides) if raw else {}
    by_victim = {d[4]: d for d in deaths}
    used_responses, pairs = set(), []
    for tick, order, ident, killer, victim, opposing, event_world, _ in deaths:
        if not opposing or (response := by_victim.get(killer)) is None:
            continue
        later, reply_order, reply_id, helper, _, reply_opp, _, reply_alive = response
        if (not reply_opp or helper == victim or sides[helper] != sides[victim]
                or not tick < later <= tick + 5 * tick_rate or reply_order in used_responses
                or reply_alive is False or (helper in by_victim and by_victim[helper][0] <= later)):
            continue
        exact = raw.get(tick, {})
        if (helper_frame := exact.get(helper)) is None or helper_frame[0] is not True:
            continue
        # A native death-event position takes precedence over a same-tick
        # sampled victim position. Never use a radar or neighboring frame.
        a_world = event_world or exact.get(victim, (None, None))[1]
        b_world = helper_frame[1]
        distance = dist(a_world, b_world) if a_world is not None and b_world is not None else None
        pairs.append({"initial_death_id": ident, "response_death_id": reply_id,
                      "initial_source_ordinal": order, "response_source_ordinal": reply_order,
                      "elapsed_seconds": (later - tick) / tick_rate,
                      "distance_units": distance, "within_trade_distance": distance <= 600 if distance is not None else None,
                      "initial_tick": tick, "response_tick": later,
                      "moment_ids": [retained.get(tick), retained.get(later)]})
        used_responses.add(reply_order)
    return result("complete", pairs)
