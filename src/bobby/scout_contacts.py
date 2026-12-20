"""Observed opposing damage and deaths, not first sight or inferred trajectories."""

from collections import Counter, defaultdict
from math import isfinite

_CONTACT_TYPES = ("firstDamage", "firstKill", "finalKills")
_EVENT_PROPERTIES = ("player_hurt", "player_death", "hegrenade_detonate")
_SIDES = {2: "T", 3: "CT", "T": "T", "CT": "CT"}
_UTILITY = {"hegrenade", "molotov", "incgrenade", "inferno", "flashbang", "smokegrenade", "decoy"}


def _id(value):
    if type(value) is int and value > 0:
        return str(value)
    if isinstance(value, str) and value.strip() and value not in ("0", "None"):
        return value
    return None


def _tick(value):
    return value if type(value) is int and value >= 0 else None


def _number(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value):
        return value
    return None


def _text(value):
    return value.strip() if isinstance(value, str) and value.strip() else None


def _weapon(value):
    label = _text(value)
    return label.lower().removeprefix("weapon_") if label else None


def _event_side(value):
    return _SIDES.get(value) if isinstance(value, (str, float, int)) and not isinstance(value, bool) else None


def _source_id(row):
    for field in ("source_event_id", "event_id"):
        key = _id(row.get(field))
        if key is not None:
            return key
    return None


def _stable_rows(rows):
    """Deduplicate only explicit source IDs; ordinals preserve coincident events.

    Rows without a native identity keep their original stream offsets. Conflicting
    revisions of an explicit source ID become ambiguous rather than 'last wins'.
    """
    seen = defaultdict(list)
    for ordinal, row in enumerate(rows):
        if not isinstance(row, dict):
            yield ordinal, None, None, True
            continue
        key = _source_id(row)
        if key is None:
            yield ordinal, None, row, False
        else:
            seen[key].append((ordinal, row))
    for key, matches in seen.items():
        first_ordinal, first = matches[0]
        if any(row != first for _, row in matches[1:]):
            for ordinal, row in matches:
                yield ordinal, key, row, True
        else:
            yield first_ordinal, key, first, False


def _lookups(events):
    firearm = defaultdict(set)
    for row in events.get("weapon_fire") or ():
        if not isinstance(row, dict) or row.get("is_warmup_period") is not False:
            continue
        tick, actor, weapon = _tick(row.get("tick")), _id(row.get("user_steamid")), _weapon(row.get("weapon"))
        if tick is not None and actor and weapon and weapon not in _UTILITY:
            firearm[tick, actor].add(weapon)
    explosions = defaultdict(list)
    for ordinal, row in enumerate(events.get("hegrenade_detonate") or ()):
        if not isinstance(row, dict) or row.get("is_warmup_period") is not False:
            continue
        tick, actor = _tick(row.get("tick")), _id(row.get("user_steamid"))
        xyz = [_number(row.get(axis)) for axis in ("x", "y", "z")]
        if tick is not None and actor and None not in xyz:
            explosions[tick, actor].append({
                "source": "hegrenade_detonate", "sourceOrdinal": ordinal,
                "entityId": _number(row.get("entityid")), "tick": tick,
                "world": dict(zip(("x", "y", "z"), xyz)),
                "provenance": "same actor, weapon kind and event tick; not a flight path",
            })
    return firearm, explosions


def _project_rows(event_name, rows, players, freeze_tick, end_tick, firearm, explosions):
    good, uncertain = [], []
    present = isinstance(rows, (list, tuple)) and bool(rows)
    if not present:
        return good, uncertain, present
    kind = "damage" if event_name == "player_hurt" else "kill"
    for ordinal, source_id, row, conflict in _stable_rows(rows):
        tick = _tick(row.get("tick")) if row else None
        if tick is None:
            uncertain.append(None)
            continue
        if tick < freeze_tick or tick > end_tick or row.get("is_warmup_period") is True:
            continue
        if conflict or row.get("is_warmup_period") is not False:
            uncertain.append(tick)
            continue
        attacker, victim = _id(row.get("attacker_steamid")), _id(row.get("user_steamid"))
        damage, armor = _number(row.get("dmg_health")), _number(row.get("dmg_armor"))
        if kind == "damage":
            if (damage is not None and damage < 0) or (armor is not None and armor < 0):
                uncertain.append(tick)
                continue
            if damage == 0 and armor == 0:
                continue
            if (damage or 0) == 0 and (armor or 0) == 0:
                uncertain.append(tick)
                continue
        if attacker is not None and attacker == victim:
            continue  # Explicit self-event, not an opposing contact.
        a, v = players.get(attacker), players.get(victim)
        native_a, native_v = _event_side(row.get("attacker_team_num")), _event_side(row.get("user_team_num"))
        if not a or not v or not native_a or not native_v or (a["side"], v["side"]) != (native_a, native_v):
            uncertain.append(tick)
            continue
        if native_a == native_v:
            continue
        weapon = _weapon(row.get("weapon"))
        pairs = [{"source": event_name, "weapon": weapon}] if weapon else []
        if weapon and weapon not in _UTILITY and "knife" not in weapon and "bayonet" not in weapon:
            pairs.extend({"source": "weapon_fire", "weapon": name} for name in sorted(firearm[tick, attacker]))
        conflict = len({p["weapon"] for p in pairs}) > 1
        hits = explosions[tick, attacker] if weapon == "hegrenade" else ()
        good.append({
            "id": f"{event_name}:{ordinal}", "kind": kind, "tick": tick, "tickClock": "demo",
            "source": event_name, "sourceOrdinal": ordinal, "sourceEventKey": source_id,
            "attackerId": attacker, "attackerLabel": a["label"], "attackerSide": a["side"],
            "victimId": victim, "victimLabel": v["label"], "victimSide": v["side"],
            "damageHealth": damage, "damageArmor": armor,
            "weapon": None if conflict else weapon, "weaponEvidence": pairs,
            "weaponStatus": "conflicting" if conflict else ("reported" if weapon else "unknown"),
            "attackerEventNativeCallout": _text(row.get("attacker_last_place_name")),
            "victimEventNativeCallout": _text(row.get("user_last_place_name")),
            "attackerPosition": None, "victimPosition": None,
            "effect": hits[0] if len(hits) == 1 else None,
            "moment": f"tick-{tick}",
        })
    return sorted(good, key=lambda r: (r["tick"], r["sourceOrdinal"])), uncertain, present


_BATCH2_MAX_CONTACTS = 1024


def _batch2_project_contacts(full, name, good, ambiguous, present):
    if len(good) > _BATCH2_MAX_CONTACTS or len(ambiguous) > _BATCH2_MAX_CONTACTS:
        full[name], full["uncertainTicks"][name], full["coverage"][name] = [], [None], "unavailable"
        return
    full[name] = [
        {"tick": row["tick"], "attackerId": row["attackerId"], "attackerSide": row["attackerSide"],
         "victimId": row["victimId"], "victimSide": row["victimSide"],
         "attackerNativeCallout": row["attackerEventNativeCallout"], "victimNativeCallout": row["victimEventNativeCallout"]}
        for row in good
    ]
    full["uncertainTicks"][name] = sorted(set(ambiguous), key=lambda tick: -1 if tick is None else tick)
    full["coverage"][name] = "partial" if present and ambiguous else "complete" if present else "unavailable"


def select_contacts(events, roster, *, freeze_tick, end_tick, full_combat=None):
    """Return first observed opposing damage/death groups and score-tick kills.

    The event window is inclusive at both ends. A group is unknown if a missing
    or ambiguous row could be earlier or tied. Actual visibility is not inferred.
    """
    if _tick(freeze_tick) is None or _tick(end_tick) is None or end_tick < freeze_tick:
        raise ValueError("Invalid contact evidence window")
    valid = [p for p in roster if isinstance(p, dict) and _id(p.get("id")) and p.get("side") in ("CT", "T")]
    counts = Counter(_id(p["id"]) for p in valid)
    players = {_id(p["id"]): {**p, "label": _text(p.get("label")) or "Unknown player"}
               for p in valid if counts[_id(p["id"])] == 1}
    firearm, explosions = _lookups(events)
    result = {"firstDamage": [], "firstKill": [], "finalKills": [], "coverage": {}, "coverageReason": {}}
    if full_combat is not None:
        full_combat.update({"coverage": {}, "uncertainTicks": {}})
    for name, event_name in (("damage", "player_hurt"), ("kill", "player_death")):
        good, ambiguous, present = _project_rows(event_name, events.get(event_name), players,
                                                 freeze_tick, end_tick, firearm, explosions)
        if full_combat is not None:
            _batch2_project_contacts(full_combat, name, good, ambiguous, present)
        first = good[0]["tick"] if good else end_tick
        groups = [(name, "firstDamage" if name == "damage" else "firstKill", first)]
        if name == "kill":
            groups.append(("finalKill", "finalKills", end_tick))
        for kind, key, bound in groups:
            blocked = any(t is None or (t == bound if kind == "finalKill" else t <= bound)
                          for t in ambiguous)
            if not present or blocked:
                result["coverage"][kind] = "unknown"
                result["coverageReason"][kind] = (
                    "An unverified event could change this result." if blocked
                    else "The decoder did not expose a readable event stream."
                )
                continue
            result[key] = [item for item in good if item["tick"] == bound]
            result["coverage"][kind] = "observed" if result[key] else "none_observed"
            result["coverageReason"][kind] = None
    return result


def contact_events(contacts):
    """One instance per source event, even when it belongs to multiple groups."""
    seen = set()
    for key in _CONTACT_TYPES:
        for event in contacts[key]:
            if event["id"] not in seen:
                seen.add(event["id"])
                yield event
