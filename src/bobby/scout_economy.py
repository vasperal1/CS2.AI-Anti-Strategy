"""Standalone, versioned CS2 freeze-end loadout observations.

This rule classifies the kit a verified five-player side actually carried at
one exact freeze-end tick. It never infers a purchase decision, a force buy,
or long-term economy. The caller must independently establish round phase.
No thresholds are calibrated against round outcomes.
"""

from collections import Counter, defaultdict
from math import isfinite


RULESET = "freeze-loadout-v1"
FIELDS = (
    "inventory_as_ids", "armor_value", "has_helmet", "has_defuser",
    "current_equip_value", "round_start_equip_value", "balance", "start_balance",
    "cash_spent_this_round", "team_num", "is_alive", "is_warmup_period", "is_freeze_period",
)
PHASES = {"regulation_pistol", "regulation_buy", "overtime", "unknown"}
_SOURCE = "demoparser2.parse_ticks"
_TEAM_NUM = {"T": 2, "CT": 3}
# Known ItemDefinitionIndex values in demoparser2's native inventory_as_ids.
# Keep these versioned; a future or custom item is NOT presumed harmless.
_RIFLE_OR_HEAVY_SNIPER = frozenset({7, 8, 9, 10, 11, 13, 16, 38, 39, 60})
_OTHER_PRIMARY = frozenset({14, 17, 19, 23, 24, 25, 26, 27, 28, 29, 33, 34, 35, 40})
_PISTOLS = frozenset({1, 2, 3, 4, 30, 32, 36, 61, 63, 64})
_DEFAULT_PISTOLS = {"T": {4}, "CT": {32, 61}}
_GRENADES = frozenset({43, 44, 45, 46, 47, 48})
_KNIVES = frozenset({41, 42, 59, 500, 503, 505, 506, 507, 508, 509, 512,
                     514, 515, 516, 517, 518, 519, 520, 521, 522, 523, 525, 526})
_ZEUS = 31
_C4 = 49
_KNOWN_ITEMS = _RIFLE_OR_HEAVY_SNIPER | _OTHER_PRIMARY | _PISTOLS | _GRENADES | _KNIVES | {_ZEUS, _C4}


def _int(value, hi=None):
    if type(value) is int:
        n = value
    elif type(value) is float and isfinite(value) and value.is_integer():
        n = int(value)
    else:
        return None
    return n if n >= 0 and (hi is None or n <= hi) else None


def _id(value):
    # Float Steam IDs are unsafe, even if they appear integral.
    if type(value) is int:
        value = str(value)
    if not isinstance(value, str) or not value.isascii() or not value.isdecimal():
        return None
    if len(value) > 20 or not 0 < int(value) < 2**64:
        return None
    return str(int(value))


def _bool(value):
    return value if type(value) is bool else None


def _player(player_id, row, side):
    """Keep observed facts even where classification must abstain."""
    raw = row.get("inventory_as_ids")
    parsed = [_int(item) for item in raw] if isinstance(raw, (list, tuple)) else []
    ids = parsed if parsed and None not in parsed and all(item > 0 for item in parsed) else None
    armor = _int(row.get("armor_value"), 100)
    helmet, defuser = _bool(row.get("has_helmet")), _bool(row.get("has_defuser"))
    valid_inventory = ids is not None and all(item in _KNOWN_ITEMS for item in ids)
    if ids is not None and side == "CT" and _C4 in ids:
        valid_inventory = False
    phase_ok = row.get("is_alive") is True and row.get("is_warmup_period") is False and row.get("is_freeze_period") is False
    consistent_kit = armor is not None and helmet is not None and defuser is not None
    if (armor == 0 and helmet is True) or (side == "T" and defuser is True):
        consistent_kit = False
    kinds = Counter(ids or [])
    rifle = None if not valid_inventory else any(i in _RIFLE_OR_HEAVY_SNIPER for i in ids)
    primary = None if not valid_inventory else any(i in (_RIFLE_OR_HEAVY_SNIPER | _OTHER_PRIMARY) for i in ids)
    pistol = None if not valid_inventory else sorted(i for i in ids if i in _PISTOLS)
    complete = bool(valid_inventory and consistent_kit and phase_ok)
    return {
        "playerId": player_id, "sampleTick": row["tick"], "side": side, "complete": complete,
        "inventoryItemIds": ids, "unknownItemIds": sorted(set(ids or ()) - _KNOWN_ITEMS),
        "armor": armor, "hasHelmet": helmet, "hasDefuser": defuser,
        "rifleOrHeavySniper": rifle, "hasPrimary": primary, "pistolItemIds": pistol,
        "grenades": None if not valid_inventory else sum(kinds[i] for i in _GRENADES),
        "zeus": None if not valid_inventory else _ZEUS in ids,
        "balance": _int(row.get("balance")), "startBalance": _int(row.get("start_balance")),
        "cashSpentReported": _int(row.get("cash_spent_this_round")),
        "equipmentValue": _int(row.get("current_equip_value")),
        "roundStartEquipmentValue": _int(row.get("round_start_equip_value")),
    }


def _loadout(players, side):
    """Apply deliberately conservative equipment-only thresholds to five complete kits.

    full: >=4 players with an eligible rifle/heavy sniper and any body armor.
    strict_eco: all five have exactly one default pistol for their side, no
    primary/armor/helmet/kit/Zeus, and the side carries at most one grenade.
    All other complete kits are mixed. Mixed does not mean a force buy.
    """
    armored_rifles = sum(p["rifleOrHeavySniper"] and p["armor"] > 0 for p in players)
    grenades = sum(p["grenades"] for p in players)
    easy = all(
        not p["hasPrimary"] and p["armor"] == 0 and not p["hasHelmet"]
        and not p["hasDefuser"] and not p["zeus"]
        and len(p["pistolItemIds"]) == 1 and p["pistolItemIds"][0] in _DEFAULT_PISTOLS[side]
        for p in players
    )
    return "full" if armored_rifles >= 4 else "strict_eco" if easy and grenades <= 1 else "mixed"


def classify_economy(rows, roster, *, freeze_tick, phase="unknown"):
    """Classify a verified freeze-end snapshot; no nearest-tick fallback.

    `roster` contains historical {id, side} rows, not current team membership.
    `phase` is an external phase assertion, not a consequence of equipment.
    Only verified non-pistol regulation phases receive the v1 loadout labels.
    Missing money fields do not invent zero or prevent an otherwise proven kit.
    """
    if type(freeze_tick) is not int or freeze_tick < 0:
        raise ValueError("Invalid exact freeze-end tick")
    if not isinstance(phase, str) or phase not in PHASES:
        raise ValueError("Unrecognized verified round phase")
    if not isinstance(rows, (list, tuple)) or not isinstance(roster, (list, tuple)):
        raise ValueError("Expected exact snapshot rows and historical roster arrays")
    ids = defaultdict(list)
    malformed_roster = False
    for actor in roster:
        if not isinstance(actor, dict):
            malformed_roster = True
            continue
        side, player_id = actor.get("side"), _id(actor.get("id"))
        if side not in ("T", "CT") or player_id is None:
            malformed_roster = True
            continue
        ids[player_id].append(side)
    by_side = {side: {p for p, values in ids.items() if side in values} for side in _TEAM_NUM}
    ambiguous_ids = {p for p, appearances in ids.items() if len(appearances) != 1}
    observed = defaultdict(list)
    extras = set()
    for record in rows:
        if not isinstance(record, dict) or type(record.get("tick")) is not int or record["tick"] != freeze_tick:
            continue
        native_side = next((s for s, value in _TEAM_NUM.items() if _int(record.get("team_num")) == value), None)
        player_id = _id(record.get("steamid"))
        if player_id in ids:
            observed[player_id].append((native_side, record))
            if native_side is not None and native_side not in ids[player_id]:
                extras.add(native_side)
        elif native_side is not None:
            extras.add(native_side)

    output = {
        "ruleset": RULESET, "source": _SOURCE, "phase": phase, "sampleTick": freeze_tick,
        "tickClock": "demo", "intentInferred": False, "sides": {},
    }
    for side in _TEAM_NUM:
        actors = by_side[side]
        players, unavailable = [], []
        for player_id in sorted(actors, key=int):
            samples = observed[player_id]
            if player_id in ambiguous_ids or len(samples) != 1 or samples[0][0] != side:
                unavailable.append(player_id)
                continue
            facts = _player(player_id, samples[0][1], side)
            players.append(facts)
            if not facts["complete"]:
                unavailable.append(player_id)
        complete = (not malformed_roster and side not in extras and len(actors) == 5
                    and not unavailable and len(players) == 5)
        counts = {
            "rosterPlayers": len(actors), "observedPlayers": len(players),
            "completePlayers": sum(p["complete"] for p in players),
            "armoredRiflesOrHeavySnipers": sum(
                bool(p["rifleOrHeavySniper"]) and (p["armor"] or 0) > 0 for p in players
            ) if complete else None,
            "grenades": sum(p["grenades"] for p in players) if complete else None,
        }
        if phase in ("regulation_pistol", "overtime"):
            classification, reason = "not_applicable", "This phase is excluded by the v1 loadout rule."
        elif phase == "unknown":
            classification, reason = "unknown", "The played round phase was not independently verified."
        elif not complete:
            classification, reason = "unknown", "Five matching, live, complete freeze-end kits are required."
        else:
            classification, reason = _loadout(players, side), None
        output["sides"][side] = {
            "side": side, "classification": classification, "reason": reason,
            "coverage": "complete" if complete else "incomplete",
            "counts": counts, "players": players, "unavailablePlayerIds": unavailable,
        }
    return output


def extract_economy(parser, roster, *, freeze_tick, phase="unknown"):
    """Query one exact tick with the installed parser; optional, not a report API."""
    if type(freeze_tick) is not int or freeze_tick < 0:
        raise ValueError("Invalid exact freeze-end tick")
    if not isinstance(phase, str) or phase not in PHASES:
        raise ValueError("Unrecognized verified round phase")
    try:
        samples = parser.parse_ticks(list(FIELDS), ticks=[freeze_tick]).to_dict("records")
        if not isinstance(samples, (list, tuple)):
            raise ValueError("Native snapshot is not a row sequence")
    except BaseException as exc:
        if not isinstance(exc, Exception) and type(exc).__name__ != "PanicException":
            raise
        result = classify_economy([], roster, freeze_tick=freeze_tick, phase=phase)
        result["snapshotStatus"] = "unavailable"
        return result
    result = classify_economy(samples, roster, freeze_tick=freeze_tick, phase=phase)
    result["snapshotStatus"] = "read" if samples else "unavailable"
    return result


def compact_round_economy(result):
    """Project one classified round to scoped coverage and kit counts only.

    Used by the default regulation report. Do not expose player identifiers,
    item IDs, cash fields, or arbitrary raw diagnostics through this view.
    The versioned class describes exact freeze-end composition, never intent.
    """
    labels = {
        "full": "Rifle-heavy",
        "strict_eco": "Minimal kit",
        "mixed": "Mixed kit",
        "unknown": "Unknown",
        "not_applicable": "Not applicable",
    }
    if (not isinstance(result, dict) or result.get("ruleset") != RULESET
            or result.get("tickClock") != "demo"
            or type(result.get("sampleTick")) is not int or result["sampleTick"] < 0
            or not isinstance(result.get("phase"), str) or result["phase"] not in PHASES
            or not isinstance(result.get("sides"), dict)):
        raise ValueError("Expected a classified native freeze-end economy round")
    phase = result["phase"]
    snapshot = result.get("snapshotStatus")
    compact = {
        "ruleset": RULESET, "source": _SOURCE, "phase": phase, "sampleTick": result["sampleTick"],
        "tickClock": "demo", "intentInferred": False, "sides": {},
    }
    if snapshot in ("read", "unavailable"):
        compact["snapshotStatus"] = snapshot
    for side in _TEAM_NUM:
        data = result["sides"].get(side)
        if (not isinstance(data, dict) or data.get("side") != side
                or data.get("coverage") not in ("complete", "incomplete")
                or not isinstance(data.get("classification"), str) or data["classification"] not in labels
                or not isinstance(data.get("counts"), dict)):
            raise ValueError("The classified freeze-end round lacks one side's coverage")
        coverage, classification = data["coverage"], data["classification"]
        complete = coverage == "complete"
        if classification in ("full", "strict_eco", "mixed") and (
            phase != "regulation_buy" or not complete or snapshot == "unavailable"
        ):
            raise ValueError("A loadout class requires complete verified regulation-buy evidence")
        counts = {
            key: _int(data["counts"].get(key))
            for key in ("rosterPlayers", "observedPlayers", "completePlayers")
        }
        # A "0" in an incomplete side would mean all players were reviewed; do
        # not display it as a guess or as a partial denominator.
        counts.update({
            key: _int(data["counts"].get(key)) if complete else None
            for key in ("armoredRiflesOrHeavySnipers", "grenades")
        })
        player_facts = data.get("players")
        if complete and (
            counts["completePlayers"] != 5 or not isinstance(player_facts, list)
            or len(player_facts) != 5 or any(
                not isinstance(player, dict) or player.get("complete") is not True
                or _int(player.get("armor"), 100) is None
                or _bool(player.get("hasHelmet")) is None
                or _bool(player.get("hasDefuser")) is None
                for player in player_facts
            )
        ):
            raise ValueError("Complete freeze-end coverage requires five verified kits")
        counts.update({
            "armorPlayers": sum(p["armor"] > 0 for p in player_facts) if complete else None,
            "helmetPlayers": sum(p["hasHelmet"] for p in player_facts) if complete else None,
            "kitPlayers": sum(p["hasDefuser"] for p in player_facts) if complete else None,
        })
        if classification == "not_applicable":
            reason = "This phase is not assigned a loadout label."
        elif classification == "unknown":
            if phase == "unknown":
                reason = "The played round phase was not independently verified."
            elif snapshot == "unavailable":
                reason = "The exact freeze-end inventory sample was unavailable."
            else:
                reason = "Five matching, live, complete freeze-end kits are required."
        else:
            reason = None
        compact["sides"][side] = {
            "side": side, "classification": classification, "displayLabel": labels[classification],
            "coverage": coverage, "reason": reason, "counts": counts,
        }
    return compact
