"""Optional exact-tick HUD observations; never a tactical rule input."""
from collections import Counter
from collections.abc import Mapping
from math import isfinite
import re

# Decoder 0.42.2 doesn't expose 'is_ducking' on verified samples. Preserve its
# native crouch-state bit as is_ducking when the requested alias is unavailable.
NATIVE_DUCKED = "CCSPlayerPawn.CCSPlayer_MovementServices.m_bDucked"
STATE_PROPERTIES = (
    "health", "balance", "armor_value", "has_helmet", "has_defuser", "active_weapon_name",
    "is_walking", "is_ducking", NATIVE_DUCKED, "flash_duration", "is_scoped", "is_defusing",
    "spotted", "inventory", "current_equip_value",
)
_SIDES = {2: "T", 3: "CT"}
_SAFE_TEXT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_ -]{0,63}\Z")
_ID = re.compile(r"[1-9][0-9]{0,19}\Z")
_PRIMARY = frozenset("ak47 aug awp famas g3sg1 galilar m249 m4a1 m4a1_silencer mac10 mag7 mp5sd mp7 mp9 negev nova p90 sawedoff scar20 sg556 ssg08 ump45 xm1014 bizon".split())
_SECONDARY = frozenset("glock hkp2000 usp_silencer p250 elite tec9 fiveseven cz75a deagle revolver".split())
_UTILITY = ("smoke", "flashbang", "hegrenade", "molotov", "incendiary", "decoy")
_LOADOUT_KEYS = _PRIMARY | _SECONDARY | frozenset(_UTILITY) | {"c4", "knife", "taser"}
_NAMES = {
    "ak-47":"ak47", "galil ar":"galilar", "m4a4":"m4a1", "m4a1-s":"m4a1_silencer",
    "mac-10":"mac10", "mag-7":"mag7", "mp5-sd":"mp5sd", "sawed-off":"sawedoff",
    "scar-20":"scar20", "sg 553":"sg556", "ssg 08":"ssg08", "ump-45":"ump45",
    "pp-bizon":"bizon", "glock-18":"glock", "p2000":"hkp2000", "usp-s":"usp_silencer",
    "dual berettas":"elite", "tec-9":"tec9", "five-seven":"fiveseven", "cz75-auto":"cz75a",
    "desert eagle":"deagle", "r8 revolver":"revolver",
    "smoke grenade":"smoke", "smokegrenade":"smoke", "high explosive grenade":"hegrenade",
    "he grenade":"hegrenade", "incendiary grenade":"incendiary", "incgrenade":"incendiary",
    "decoy grenade":"decoy", "c4 explosive":"c4", "zeus x27":"taser", "knife_t":"knife",
    "shadow daggers":"knife", "talon":"knife", "nomad":"knife", "navaja":"knife",
}


def _number(value, low, high):
    return value if type(value) in (int, float) and low <= value <= high and isfinite(value) else None


def _integer(value, cap):
    value = _number(value, 0, cap)
    return int(value) if value is not None and int(value) == value else None


def _bool(value):
    return value if type(value) is bool else None


def _player_id(value):
    token = str(value) if type(value) in (int, str) else ""
    return token if _ID.fullmatch(token) and int(token) < 2**64 else None


def _callout(value):
    return value if isinstance(value, str) and _SAFE_TEXT.fullmatch(value) else None


def _weapon(value):
    if not isinstance(value, str):
        return None
    text = value.lower().strip().removeprefix("weapon_")
    key = _NAMES.get(text, text)
    if key in _LOADOUT_KEYS:
        return key
    if len(key) <= 64 and ("knife" in key or "bayonet" in key or key.startswith("daggers")):
        return "knife"
    return None


def classify_team_buy(round_num, team_equip_value):
    """HUD-only dollar bands, not the existing rules or inferred buy intent."""
    if type(round_num) is not int or not 1 <= round_num <= 24:
        return None
    if round_num in (1, 13):
        return "pistol"
    value = _integer(team_equip_value, 250_000)
    if value is None:
        return None
    return "eco" if value < 10_000 else "force" if value < 20_000 else "full"


def is_effectively_blind(flash_duration):
    value = _number(flash_duration, 0, 60)
    return None if value is None else value >= 0.8


def is_stealth_moving(is_walking, is_ducking):
    if is_walking is True or is_ducking is True:
        return True
    return False if is_walking is False and is_ducking is False else None


def was_spotted_at_tick(spotted):
    # This is the native pawn flag, not enemy identity or proof of vision.
    return _bool(spotted)


def _loadout(value, alive, side):
    absent = dict(primary=None, secondary=None, utility=None, has_c4=None)
    if not isinstance(value, (list, tuple)) or len(value) > 32 or not value and alive:
        return absent
    items = Counter(_weapon(item) for item in value)
    primaries, secondaries = items.keys() & _PRIMARY, items.keys() & _SECONDARY
    if (None in items or len(primaries) > 1 or len(secondaries) > 1
            or items["c4"] > 1 or side == "CT" and items["c4"]
            or any(items[k] > 8 for k in _UTILITY)):
        return absent
    return dict(primary=next(iter(primaries), None), secondary=next(iter(secondaries), None),
                utility={k:items[k] for k in _UTILITY}, has_c4=bool(items["c4"]))


def _flash_map(moment, source):
    overlay = moment.get("replayOverlay")
    if (not isinstance(overlay, Mapping) or overlay.get("ruleset") != "bobby-replay-overlay-v1"
            or overlay.get("tick") != moment["tick"] or overlay.get("roundNumber") != source["roundNumber"]
            or overlay.get("demoSha256") != source.get("demoSha256")):
        return {}
    flashes = overlay.get("flashes")
    if not isinstance(flashes, (list, tuple)) or len(flashes) > 16:
        return {}
    out = {}
    for item in flashes:
        if not isinstance(item, Mapping) or (pid := _player_id(item.get("playerId"))) is None:
            continue
        value = _number(item.get("remainingSeconds"), 0, 60)
        if pid in out:
            out[pid] = None
        else:
            out[pid] = value if item.get("source") == "player_blind" and value and item.get("effectId") else None
    return out


def _state(row, alive, side, remaining):
    ducked = _bool(row.get("is_ducking"))
    if ducked is None:
        ducked = _bool(row.get(NATIVE_DUCKED))
    return {
        "side":side, "is_alive":alive,
        "health":_integer(row.get("health"),100),
        "balance":_integer(row.get("balance"),65_535),
        "armor_value":_integer(row.get("armor_value"),100),
        "has_helmet":_bool(row.get("has_helmet")),
        "has_defuser":_bool(row.get("has_defuser")),
        "active_weapon_name":_weapon(row.get("active_weapon_name")),
        "yaw":_number(row.get("yaw"),-360,360),
        "is_walking":_bool(row.get("is_walking")) if alive else None,
        "is_ducking":ducked if alive else None,
        "flash_duration":_number(row.get("flash_duration"),0,60) if alive else None,
        "flash_remaining_seconds":remaining if alive else None,
        "is_scoped":_bool(row.get("is_scoped")) if alive else None,
        "is_defusing":_bool(row.get("is_defusing")) if alive else None,
        "last_place_name":_callout(row.get("last_place_name")),
        "spotted":was_spotted_at_tick(row.get("spotted")) if alive else None,
        **_loadout(row.get("inventory"),alive,side),
    }


def collect_player_states(report, indexed, *, freeze_actors=None):
    """Save only retained exact roster samples, never raw inventory or nearby frames."""
    source = report["source"]
    freeze, end = source["freezeEndTick"], source["roundEndTick"]
    roster = report["roster"]
    ids = Counter(a.get("id") for a in roster)
    by_side = {side:{a["id"] for a in roster if a.get("side")==side and ids[a.get("id")]==1
                    and _player_id(a.get("id"))} for side in _SIDES.values()}
    wanted = {pid:side for side in by_side for pid in by_side[side]}
    if not wanted or len(wanted) > 10:
        return None

    def actors(tick, rows):
        return {pid:r for pid,r in rows.items() if isinstance(r, Mapping) and pid in wanted
                and type(r.get("tick")) is int and r["tick"] == tick and _player_id(r.get("steamid")) == pid
                and _SIDES.get(r.get("team_num")) == wanted[pid] and type(r.get("is_alive")) is bool}

    raw_freeze = indexed.get(freeze, {}) if freeze_actors is None else freeze_actors
    freeze_actors = actors(freeze,raw_freeze)
    economy = {}
    for side, players in by_side.items():
        values = [_integer(freeze_actors[pid].get("current_equip_value"),50_000)
                  if pid in freeze_actors and freeze_actors[pid]["is_alive"] else None for pid in players]
        extras = any(isinstance(r,Mapping) and _SIDES.get(r.get("team_num"))==side and pid not in players
                     for pid,r in raw_freeze.items())
        total = sum(values) if len(values)==5 and None not in values and not extras else None
        economy[side] = {"team_equip_value":total,
                         "buy_type":classify_team_buy(report["round"],total),
                         "sample_tick":freeze if total is not None else None}
    samples = {}
    counts = Counter(m.get("tick") for m in report["moments"] if isinstance(m,Mapping) and type(m.get("tick")) is int)
    for moment in report["moments"]:
        tick = moment.get("tick")
        if (type(tick) is not int or counts[tick] != 1 or not freeze <= tick <= end
                or moment.get("id") != f"tick-{tick}"):
            continue
        flashes = _flash_map(moment,source)
        # Positional frame always wins for exact replay state; older freeze-only
        # rows are for the independent economy summary, not filled into a seek.
        rows = actors(tick,indexed.get(tick,{}))
        projected = {pid:_state(row,row["is_alive"],wanted[pid],flashes.get(pid))
                     for pid,row in rows.items() if any(k in row for k in STATE_PROPERTIES[:-1])}
        if projected:
            samples[str(tick)] = projected
    if not samples and not any(v["team_equip_value"] is not None for v in economy.values()):
        return None
    return {"samples":samples,"team_economy":economy}
