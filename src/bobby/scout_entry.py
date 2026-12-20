"""Optional regulation evidence: a teammate hit the opening killer.

The anchor is the sole first recorded opposing death, not first sight,
damage, a site entry or someone's role. A verified returning *hit* is not
a trade. The separate trade detector owns deaths of the opener. Absence
of this packet never establishes that a player was isolated or untraded.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass

from .scout_contacts import _event_side, _id, _project_rows, _stable_rows, _weapon
from .trade_detector import _bounded_rows, _round
from .trade_pins import MAX_POSITION_TICKS


RULE = "bobby.entry.opening_kill.teammate_firearm_hit.5s.v1"
_LABEL = "Opening follow-up"
_FIREARMS = frozenset("""
    glock hkp2000 usp_silencer p250 elite tec9 fiveseven cz75a deagle revolver
    mac10 mp9 mp7 mp5sd ump45 p90 bizon nova xm1014 mag7 sawedoff m249 negev
    ak47 m4a1 m4a1_silencer famas galilar aug sg556 awp ssg08 scar20 g3sg1
""".split())
_RECEIPT = ("id", "source", "sourceOrdinal", "sourceEventKey", "tick", "tickClock",
            "attackerId", "attackerSide", "victimId", "victimSide", "weapon")


@dataclass(frozen=True)
class EntryStream:
    digest: str
    deaths: list
    hurts: list
    shots: dict


def entry_stream(events, digest):
    """Reuse only native frames from the same staged recording and read."""
    deaths, hurts, shots = (events.get(name) for name in ("player_death", "player_hurt", "weapon_fire"))
    if any(type(rows) is not list or not 0 < len(rows) <= cap
           for rows, cap in ((deaths, 10_000), (hurts, 50_000), (shots, 100_000))):
        return None
    index = defaultdict(list)
    for _, _, row, conflict in _stable_rows(shots):
        if row and type(row.get("tick")) is int:
            index[row["tick"], _id(row.get("user_steamid"))].append(None if conflict else row)
    return EntryStream(digest, deaths, hurts, index)


def _live(row, number):
    return bool(row and row.get("is_warmup_period") is False and row.get("is_match_started") is True
                and type(row.get("total_rounds_played")) is int
                and row["total_rounds_played"] == number - 1)


def _confirmed_shot(stream, event, number):
    """Require the same shooter, live round, exact tick and same named gun.

    Some native hurt rows collapse silenced variants. Do not silently infer a
    weapon from the family, even if the rest of the sequence looks plausible.
    """
    rows = stream.shots.get((event["tick"], event["attackerId"]), ())
    return (event["weapon"] in _FIREARMS and len(rows) == 1 and _live(rows[0], number)
            and _event_side(rows[0].get("user_team_num")) == event["attackerSide"]
            and _weapon(rows[0].get("weapon")) == event["weapon"])


def _identity(report):
    try:
        digest, map_key, number, freeze, score, rate, sides = _round(report)
    except ValueError:
        return None
    source = report["source"]
    if (source.get("reportMode") != "regulation" or source.get("scoreEndTick") != score
            or rate not in (64, 128) or Counter(sides.values()) != {"T": 5, "CT": 5}):
        return None
    return ({"rule": RULE, "demoSha256": digest, "nativeRoundId": report["id"],
             "roundNumber": number, "mapKey": map_key, "tickClock": "demo", "tickRate": rate,
             "freezeEndTick": freeze, "scoreEndTick": score}, sides)


def _opening(contacts):
    group = contacts.get("firstKill")
    if (contacts.get("coverage", {}).get("kill") != "observed" or type(group) is not list
            or len(group) != 1 or group[0].get("weaponStatus") != "reported"):
        return None
    return group[0]


def _receipt(event):
    return {key: event[key] for key in _RECEIPT}


def plan_entry(report, contacts, stream, captured, trades):
    """Select one unambiguous positive hit, never count inferred misses.

    Validate the opener independently against the trade decoder's full
    death table before using the selected contact as an anchor. No later
    firearm kill can stand in for an earlier utility kill or tied group.
    """
    identity = _identity(report)
    opening = _opening(contacts)
    if not identity or not opening or not stream or not captured:
        return None
    scope, sides = identity
    number, score = scope["roundNumber"], scope["scoreEndTick"]
    tick = opening["tick"]
    if (stream.digest != scope["demoSha256"] or captured.digest != stream.digest
            or not scope["freezeEndTick"] <= tick < score
            or not _confirmed_shot(stream, opening, number)
            or any(pair["initialDeath"]["tick"] == tick for pair in trades)):
        return None
    deaths, hazards = _bounded_rows(captured.rows, number=number, freeze=scope["freezeEndTick"],
                                    end=score, sides=sides)
    first = next((row for row in deaths or () if row.opposing), None)
    if (not first or first.tick != tick or first.attacker_alive is not True
            or sum(row.tick == tick for row in deaths) != 1
            or any(first.evidence()[key] != opening[key] for key in _RECEIPT if key != "weapon")
            or first.ordinal >= len(stream.deaths) or not _live(stream.deaths[first.ordinal], number)
            or _weapon(captured.rows[first.ordinal].get("weapon")) != opening["weapon"]):
        return None
    # No score-tick event: the order of scoring and damage is not established.
    deadline = min(score - 1, tick + 5 * scope["tickRate"])
    if deadline <= tick:
        return None
    players = {row["id"]: row for row in report["roster"]}
    hits, uncertain, _ = _project_rows("player_hurt", stream.hurts, players, tick, deadline, defaultdict(set), defaultdict(list))
    eligible = [hit for hit in hits if hit["victimId"] == first.attacker
                and hit["attackerSide"] == first.victim_side and hit["attackerId"] != first.victim
                and hit["weapon"] in _FIREARMS and type(hit["damageHealth"]) is int
                and hit["damageHealth"] > 0]
    if not eligible:
        return None
    hit = eligible[0]  # _project_rows orders by native tick, then ordinal.
    at = hit["tick"]
    raw = stream.hurts[hit["sourceOrdinal"]]
    hp = raw.get("health")
    if (at <= tick or sum(row["tick"] == at for row in eligible) != 1 or not _live(raw, number)
            or type(hp) is not int or hp <= 0 or hp + hit["damageHealth"] > 100
            or not _confirmed_shot(stream, hit, number)
            or any(t is None or t <= at for t in (*uncertain, *hazards))
            or any(row.tick <= at and row.victim in (first.attacker, hit["attackerId"]) for row in deaths)
            or sum(row.victim == first.victim for row in deaths) != 1):
        return None
    return {**scope, "elapsedTicks": at - tick, "initial": _receipt(opening),
            "response": {**_receipt(hit), "damageHealth": hit["damageHealth"], "healthRemaining": hp}}


def reserve_entry(plan, pins, all_ticks, limit=MAX_POSITION_TICKS):
    """Respect all preexisting base/trade labels and the shared position cap."""
    if not plan or plan["initial"]["tick"] not in pins:
        return None
    tick = plan["response"]["tick"]
    if tick not in all_ticks and len(all_ticks) >= limit:
        return None
    all_ticks.add(tick)
    pins.setdefault(tick, _LABEL)
    return plan


def bind_entry(report, plan, indexed, trades):
    """Require exact samples for both actors per receipt; never seek nearest."""
    if not plan:
        return None
    identity = _identity(report)
    opening = _opening(report["contacts"])
    if not identity or not opening or _receipt(opening) != plan["initial"]:
        return None
    scope, sides = identity
    if (any(plan.get(k) != v for k, v in scope.items())
            or any(row["initial"]["tick"] == opening["tick"] for row in (trades or {}).get("evidence", ()))):
        return None
    packet = {**scope, "elapsedTicks": plan["elapsedTicks"]}
    for which in ("initial", "response"):
        event = plan[which]
        tick = event["tick"]
        moment_id = f"tick-{tick}"
        matches = [m for m in report["moments"] if m["tick"] == tick or m["id"] == moment_id]
        if len(matches) != 1 or matches[0]["tick"] != tick or matches[0]["id"] != moment_id:
            return None
        for role in ("attacker", "victim"):
            actor = event[role + "Id"]
            side = event[role + "Side"]
            row = indexed.get(tick, {}).get(actor)
            alive = which == "response" or role == "attacker"
            if (not row or sides.get(actor) != side or type(row.get("tick")) is not int
                    or row["tick"] != tick or _id(row.get("steamid")) != actor
                    or _event_side(row.get("team_num")) != side or row.get("is_alive") is not alive):
                return None
        packet[which] = {"momentId": moment_id, "tick": tick,
                         "receipt": {**event, "weaponClass": "firearm", "attackerAliveAtSample": True}}
    return packet
