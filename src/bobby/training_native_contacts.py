"""Qualify the first opposing HP loss and tactical contact from native demo events."""
from collections import Counter
from collections.abc import Mapping

from .training_pack_revision import unknown_contact

_BALLISTIC = frozenset((
    "ak47 aug awp bizon cz75a deagle elite famas fiveseven g3sg1 galilar glock "
    "hkp2000 m249 m4a1 m4a1_silencer mac10 mag7 mp5sd mp7 mp9 negev nova "
    "p250 p90 revolver sawedoff scar20 sg556 ssg08 tec9 ump45 usp_silencer xm1014"
).split())
_UTILITY = frozenset("decoy flashbang hegrenade incendiary incgrenade inferno molotov smokegrenade".split())
_COMPLETE = frozenset(("observed", "none_observed"))
_KNOWN = _COMPLETE | {"partial"}
_SIDES = frozenset(("CT", "T"))


def _map(val):
    return val if isinstance(val, Mapping) else {}


def _rows(val):
    return val if isinstance(val, (list, tuple)) else ()


def _id(val):
    if type(val) is int:
        val = str(val)
    return val if isinstance(val, str) and 0 < len(val) <= 128 else None


def _weapon(val):
    if not isinstance(val, str):
        return None
    val = val.lower().removeprefix("weapon_")
    return val if val.isascii() and 0 < len(val) <= 32 and val.replace("_", "").isalnum() else None


def gun_event_kind(event, *, death=False):
    """Return event kind by authoritative native weapon and hurting event."""
    event = _map(event)
    weapon = _weapon(event.get("weapon"))
    damages = (event.get("damageHealth"), event.get("damageArmor"))
    if weapon in _BALLISTIC and (death or any(type(d) is int and d > 0 for d in damages)):
        return "ballistic"
    if death and weapon in _UTILITY:
        return "lethal_utility"
    return None


def derive_contacts(native, roster, freeze, end, alias=lambda val: val):
    """Return both measures without interpreting a missing stream as zero events."""
    unknown = {"first_damage": unknown_contact(), "first_gun_contact": unknown_contact()}
    if type(freeze) is not int or type(end) is not int or not 0 <= freeze < end:
        return unknown
    native = _map(native)
    if native.get("schemaVersion") != 2 or native.get("tickClock") != "demo":
        return unknown
    normalized = [(_id(_map(p).get("id")), _map(p).get("side")) for p in _rows(roster)]
    counts = Counter(pid for pid, _ in normalized)
    roster_sides = {pid: side for pid, side in normalized if pid and counts[pid] == 1 and isinstance(side, str) and side in _SIDES}
    if not roster_sides:
        return unknown
    combat = _map(native.get("combat"))
    found = {"first_damage": [], "first_gun_contact": []}
    incomplete = {"first_damage": False, "first_gun_contact": False}
    for key in ("player_hurt", "player_death"):
        death = key == "player_death"
        stream = _map(combat.get(key))
        supplied_state = stream.get("status")
        state = supplied_state if isinstance(supplied_state, str) else None
        if state not in _COMPLETE or not isinstance(stream.get("rows"), (tuple, list)):
            # Only hurt is needed to rule out HP losses. Death coverage is required
            # for gun contact to rule out an earlier utility kill.
            incomplete["first_gun_contact"] = True
            if not death:
                incomplete["first_damage"] = True
        if state not in _KNOWN:
            continue
        for item in _rows(stream.get("rows")):
            event = _map(item)
            tick = event.get("tick")
            if type(tick) is not int:
                incomplete["first_gun_contact"] = True
                if not death:
                    incomplete["first_damage"] = True
                continue
            if not freeze <= tick <= end or event.get("isWarmup") is True:
                continue
            if event.get("isWarmup") is not False:
                incomplete["first_gun_contact"] = True
                if not death:
                    incomplete["first_damage"] = True
                continue
            attacker = _map(event.get("attacker"))
            victim = _map(event.get("victim"))
            pa, pb = _id(attacker.get("steamId")), _id(victim.get("steamId"))
            sa, sb = attacker.get("side"), victim.get("side")
            if not pa or not pb or pa == pb:
                continue  # World/fall damage or the same player.
            if not isinstance(sa, str) or not isinstance(sb, str) or sa not in _SIDES or sb not in _SIDES:
                incomplete["first_gun_contact"] = True
                if not death:
                    incomplete["first_damage"] = True
                continue
            if sa == sb:
                continue
            if roster_sides.get(pa) != sa or roster_sides.get(pb) != sb:
                incomplete["first_gun_contact"] = True
                if not death:
                    incomplete["first_damage"] = True
                continue
            a_alias, b_alias = alias(pa), alias(pb)
            if not a_alias or not b_alias:
                continue
            weapon = _weapon(event.get("weapon"))
            hp = event.get("damageHealth")
            hp_loss = type(hp) is int and hp > 0
            entry = {"tick": tick, "kind": "kill" if death else "damage",
                     "attacker": a_alias, "victim": b_alias,
                     "attacker_side": sa, "victim_side": sb, "weapon": weapon}
            if hp_loss:
                found["first_damage"].append({**entry, "damage_health": hp})
            elif not death and type(hp) is not int:
                incomplete["first_damage"] = True
            if weapon is None:
                incomplete["first_gun_contact"] = True
            kind = gun_event_kind(event, death=death)
            if kind:
                found["first_gun_contact"].append({**entry, "contact_kind": kind})
    out = {}
    for field, events in found.items():
        if incomplete[field]:
            out[field] = unknown_contact()
            continue
        if not events:
            out[field] = {"status": "none_observed", "tick": None, "events": []}
            continue
        tick = min(e["tick"] for e in events)
        tied = sorted((e for e in events if e["tick"] == tick),
                      key=lambda e: (e["attacker"], e["victim"], e["kind"], e["weapon"] or ""))
        result = {"status": "observed", "tick": tick, "events": tied}
        if field == "first_gun_contact":
            # Both types may appear at the same tick. Each event keeps its own
            # attribution; the scalar tie favors ballistic deterministically.
            kinds = {e["contact_kind"] for e in result["events"]}
            result["contact_kind"] = "ballistic" if "ballistic" in kinds else "lethal_utility"
        out[field] = result
    return out
