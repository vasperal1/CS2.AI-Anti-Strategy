"""Private timing-only proof: firearm HP damage inside a native flash window.

Not a visibility measurement, causal attribution, flash assist, or missed
utility diagnosis. Missing or overlapping evidence never establishes absence.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass
from math import ceil, isfinite

from .scout_contacts import _event_side, _id, _stable_rows, _weapon
from .scout_flash import _entity, _steam
from .trade_detector import _round
from .trade_pins import MAX_POSITION_TICKS


RULE = "bobby.flash.enemy_window.same_victim.firearm_hp.v1"
MAX_BLIND_SECONDS = 6.0
_FIREARMS = frozenset("""
    glock hkp2000 usp_silencer p250 elite tec9 fiveseven cz75a deagle revolver
    mac10 mp9 mp7 mp5sd ump45 p90 bizon nova xm1014 mag7 sawedoff m249 negev
    ak47 m4a1 m4a1_silencer famas galilar aug sg556 awp ssg08 scar20 g3sg1
""".split())
_CAPS = {"flashbang_detonate": 4000, "player_blind": 10000, "player_hurt": 50000,
         "weapon_fire": 100000}
_LABELS = {"flash": "Recorded flash detonation", "hit": "Damage in recorded flash window"}


@dataclass(frozen=True)
class FlashStreams:
    digest: str
    frames: dict
    hurts: dict
    shots: dict


def build_flash_streams(events, digest):
    fields = {name: events.get(name) for name in _CAPS}
    if any(type(rows) is not list or not 0 < len(rows) <= _CAPS[name]
           for name, rows in fields.items()):
        return None
    hurts = defaultdict(list)
    for ordinal, key, row, conflict in _stable_rows(fields["player_hurt"]):
        if row and (actor := _steam(row.get("user_steamid"))) is not None:
            hurts[actor].append((ordinal, key, row, conflict))
    shots = defaultdict(list)
    for _, _, row, conflict in _stable_rows(fields["weapon_fire"]):
        if row and type(row.get("tick")) is int:
            shots[row["tick"], _steam(row.get("user_steamid"))].append(None if conflict else row)
    return FlashStreams(digest, fields, hurts, shots)


def _int_tick(value):
    return type(value) is int and 0 <= value < 2**53


def _context(report):
    try:
        digest, key, number, freeze, score, rate, sides = _round(report)
    except ValueError:
        return None
    s = report["source"]
    epoch = s.get("liveMatchStartTick")
    if (s.get("reportMode") != "regulation" or s.get("scoreEndTick") != score
            or not _int_tick(epoch) or epoch > freeze or rate not in (64, 128)
            or Counter(sides.values()) != {"T": 5, "CT": 5}
            or any(_steam(actor) != actor for actor in sides)):
        return None
    return {"rule": RULE, "demoSha256": digest, "mapKey": key, "nativeRoundId": report["id"],
            "roundNumber": number, "matchEpochStartTick": epoch, "tickClock": "demo",
            "freezeEndTick": freeze, "scoreEndTick": score, "tickRate": rate}, sides


def _native(row, name, scope):
    return (type(row) is dict and row.get("is_match_started") is True
            and row.get("is_warmup_period") is False
            and type(row.get("total_rounds_played")) is int
            and row["total_rounds_played"] == scope["roundNumber"] - 1
            and row.get("demo_sha256", scope["demoSha256"]) == scope["demoSha256"]
            and row.get("match_epoch_tick", scope["matchEpochStartTick"]) == scope["matchEpochStartTick"]
            and row.get("tick_clock", "demo") == "demo"
            and row.get("event_name", name) == name)


def _roles(row, attacker, sides):
    a, b = (_steam(row.get(f"{key}_steamid")) for key in (attacker, "user"))
    sa, sb = (_event_side(row.get(f"{key}_team_num")) for key in (attacker, "user"))
    if a and b and sa and sb and sides.get(a) == sa and sides.get(b) == sb:
        return a, b, sa, sb
    return None


def _duration(value):
    if type(value) not in (int, float) or not 0 < value <= MAX_BLIND_SECONDS or not isfinite(value):
        return None
    return float(value)


def _live_window(rows, scope):
    for ordinal, row in enumerate(rows):
        tick = row.get("tick") if type(row) is dict else None
        if not _int_tick(tick):
            # A row without usable time cannot disprove a sequence, but it
            # can make its native temporal exclusivity unverifiable.
            yield ordinal, row, None
        elif scope["freezeEndTick"] <= tick < scope["scoreEndTick"] and row.get("is_warmup_period") is not True:
            yield ordinal, row, tick


def _detonations(rows, scope, sides):
    by_occurrence = defaultdict(list)
    for ordinal, row, tick in _live_window(rows, scope):
        if tick is None:
            return None
        entity = _entity(row.get("entityid"))
        thrower = _steam(row.get("user_steamid"))
        side = _event_side(row.get("user_team_num"))
        if not entity:
            # An unidentified explosion on the same tick can't strengthen an
            # attribution. It remains a veto for every known ID on that tick.
            by_occurrence[tick, None].append(None)
        elif (not thrower or not side or sides.get(thrower) != side
              or not _native(row, "flashbang_detonate", scope)):
            by_occurrence[tick, entity].append(None)
        else:
            by_occurrence[tick, entity].append((ordinal, thrower, side))
    return by_occurrence


def _blind_rows(rows, scope, sides):
    by_person = defaultdict(list)
    unidentified = set()
    for ordinal, row, tick in _live_window(rows, scope):
        if tick is None:
            return None, set()
        victim = _steam(row.get("user_steamid"))
        roles = _roles(row, "attacker", sides)
        dur = _duration(row.get("blind_duration"))
        valid = roles and dur and _native(row, "player_blind", scope) and _entity(row.get("entityid"))
        if not victim:
            unidentified.add(tick)
        else:
            # Even unjoined, self, and friendly effects may supersede a
            # claimed earlier window on this recipient; retain that hazard.
            by_person[victim].append((tick, ordinal, row, roles if valid else None, dur if valid else None))
    return by_person, unidentified


def _deaths(rows, scope):
    by_person = defaultdict(list)
    unknown = set()
    for _, row, tick in _live_window(rows, scope):
        if tick is None:
            return None, set()
        victim = _steam(row.get("user_steamid"))
        # Lifecycle vetoes don't rely on gun kills: self/world/deaths with
        # missing class still prevent a positive if they match a critical actor.
        if victim is None:
            unknown.add(tick)
        else:
            by_person[victim].append(tick)
    return by_person, unknown


def _hurt_on_recipient(rows, scope, sides, victim, flash_tick, last, thrower, stream, deaths, unknown_deaths):
    hits = defaultdict(list)
    for ordinal, key, row, conflict in rows:
        tick = row.get("tick")
        if not _int_tick(tick) or not flash_tick < tick <= last or row.get("is_warmup_period") is True:
            continue
        if (type(row.get("dmg_health")) is not int or row["dmg_health"] <= 0
                or _weapon(row.get("weapon")) not in _FIREARMS):
            continue
        roles = _roles(row, "attacker", sides)
        if not roles or conflict:
            hits[tick].append(None)
            continue
        attacker, target, sa, sb = roles
        if target != victim or sa != sides[thrower] or sb != sides[victim] or attacker == victim:
            continue
        weapon = _weapon(row.get("weapon"))
        shots = stream.shots.get((tick, attacker), ())
        hp, damage = row.get("health"), row["dmg_health"]
        if (not _native(row, "player_hurt", scope) or type(hp) is not int or not 0 < hp <= 100
                or hp + damage > 100 or len(shots) != 1 or not _native(shots[0], "weapon_fire", scope)
                or _event_side(shots[0].get("user_team_num")) != sa
                or _weapon(shots[0].get("weapon")) != weapon
                or any(t <= tick for t in (*deaths[attacker], *deaths[victim], *unknown_deaths))):
            hits[tick].append(None)
            continue
        hits[tick].append({
            "id": f"player_hurt:{ordinal}", "source": "player_hurt", "sourceOrdinal": ordinal,
            "sourceEventKey": key, "tick": tick, "tickClock": "demo", "attackerId": attacker,
            "attackerSide": sa, "victimId": victim, "victimSide": sb,
            "weapon": weapon, "weaponClass": "firearm", "damageHealth": damage, "healthRemaining": hp,
        })
    if not hits:
        return None
    earliest = hits[min(hits)]
    # Do not choose a later shot to make the candidate look cleaner.
    return earliest[0] if len(earliest) == 1 else None


def plan_flash_followup(report, stream, captured):
    """Strict positive-only candidate packets. No UI, bins or rate estimates."""
    context = _context(report)
    if not context or not stream or not captured:
        return None
    scope, sides = context
    if scope["demoSha256"] != stream.digest or stream.digest != captured.digest:
        return None
    dets = _detonations(stream.frames["flashbang_detonate"], scope, sides)
    blind, unknown_blind = _blind_rows(stream.frames["player_blind"], scope, sides)
    deaths, unknown_deaths = _deaths(captured.rows, scope)
    if dets is None or blind is None or deaths is None:
        return None
    rate, score = scope["tickRate"], scope["scoreEndTick"]
    positive = []
    for victim, rows in blind.items():
        if victim not in sides:
            continue
        for tick, ordinal, row, roles, dur in rows:
            if not roles:
                continue
            thrower, target, a_side, v_side = roles
            entity = row["entityid"]
            det = dets.get((tick, entity), ())
            if (target != victim or a_side == v_side or (tick, None) in dets or len(det) != 1
                    or not det[0] or det[0][1:] != (thrower, a_side)
                    or any(t <= tick for t in (*deaths[victim], *unknown_deaths))):
                continue
            # A prior valid effect that might still be active (including an
            # exact same tick), or an unidentifiable overlapping effect, vetoes.
            if (any(i != ordinal and t <= tick and (d is None and tick - t <= MAX_BLIND_SECONDS * rate
                                                     or d is not None and tick - t <= d * rate)
                    for t, i, _, _, d in rows)
                    or any(0 <= tick - t <= MAX_BLIND_SECONDS * rate for t in unknown_blind)):
                continue
            superseding = [t for t, *_ in rows if t > tick]
            superseding.extend(t for t in unknown_blind if t > tick)
            last = min(score - 1, tick + ceil(dur * rate) - 1,
                       min(superseding, default=score) - 1)
            if last <= tick:
                continue
            hit = _hurt_on_recipient(stream.hurts[victim], scope, sides, victim, tick, last,
                                     thrower, stream, deaths, unknown_deaths)
            if not hit:
                continue
            dt = hit["tick"] - tick
            if not 0 < dt / rate < dur:
                continue
            det_ordinal = det[0][0]
            positive.append({
                "id": f"flashbang_detonate:{det_ordinal}/player_blind:{ordinal}->{hit['id']}",
                "relationship": "thrower" if thrower == hit["attackerId"] else "teammate",
                "elapsedTicks": dt,
                "flash": {"source": "flashbang_detonate", "sourceOrdinal": det_ordinal,
                          "tick": tick, "tickClock": "demo", "entityId": entity,
                          "throwerId": thrower, "throwerSide": a_side},
                "blind": {"source": "player_blind", "sourceOrdinal": ordinal, "tick": tick,
                          "tickClock": "demo", "entityId": entity, "victimId": victim, "victimSide": v_side,
                          "throwerId": thrower, "throwerSide": a_side, "reportedSeconds": dur},
                "hit": hit,
            })
    # A single hurt never creates extra positive pairs for multiple effects.
    counts = Counter(row["hit"]["id"] for row in positive)
    pairs = sorted([row for row in positive if counts[row["hit"]["id"]] == 1],
                   key=lambda row: (row["flash"]["tick"], row["hit"]["tick"], row["blind"]["sourceOrdinal"]))
    return {**scope, "evidence": pairs} if 0 < len(pairs) <= 160 else None


def reserve_flash_followup(packet, pins, available, limit=MAX_POSITION_TICKS):
    """Only admit the optional two-pin pairs after core and trade work."""
    if not packet:
        return None
    kept = []
    for row in packet["evidence"]:
        needed = {row[k]["tick"] for k in _LABELS}
        if len(available | needed) > limit:
            continue
        available.update(needed)
        for key, label in _LABELS.items():
            pins.setdefault(row[key]["tick"], label)
        kept.append(row)
    return {**packet, "evidence": kept} if kept else None


def _alive(indexed, tick, actor, side, *, allow_dead=False):
    snap = indexed.get(tick, {}).get(actor)
    return (type(snap) is dict and type(snap.get("tick")) is int and snap["tick"] == tick
            and _id(snap.get("steamid")) == actor and _event_side(snap.get("team_num")) == side
            and (snap.get("is_alive") is True or (allow_dead and snap.get("is_alive") is False)))


def bind_flash_followup(report, packet, indexed):
    if not packet or not (context := _context(report)):
        return None
    scope, sides = context
    if any(packet.get(key) != value for key, value in scope.items()):
        return None

    def exact_moment(tick):
        mid = f"tick-{tick}"
        matches = [m for m in report["moments"] if m["tick"] == tick or m["id"] == mid]
        return mid if len(matches) == 1 and matches[0]["tick"] == tick and matches[0]["id"] == mid else None

    result = []
    for row in packet["evidence"]:
        flash, blind, hit = (row[k] for k in ("flash", "blind", "hit"))
        start, finish = flash["tick"], hit["tick"]
        f, h = exact_moment(start), exact_moment(finish)
        target, player, thrower = blind["victimId"], hit["attackerId"], flash["throwerId"]
        if (not f or not h or not _alive(indexed, start, target, sides[target])
                or not _alive(indexed, start, thrower, sides[thrower], allow_dead=True)
                or not _alive(indexed, finish, target, sides[target])
                or not _alive(indexed, finish, player, sides[player])):
            continue
        result.append({**row, "flashMomentId": f, "hitMomentId": h})
    return {**scope, "evidence": result} if result else None
