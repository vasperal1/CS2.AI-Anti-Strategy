"""Positive evidence for grenade purchases, exact inventory, and opening events.

The caller must resolve the live pistol window and historical side and player IDs.
This module projects demoparser2 output only; import does not require that
optional parser. Each row describes a player and grenade type, not a linked
physical grenade, so parallel positive stages cannot prove a purchase fed
the observed release. Missing action events are unknown, never false.

Upstream parser and property reference: https://github.com/LaihoE/demoparser
"""

from collections import Counter, defaultdict
from numbers import Integral


_ITEMS = {
    "decoy": ("Decoy", "decoy", "decoygrenade"),
    "flash": ("Flashbang", "flashbang"),
    "he": ("HE grenade", "hegrenade", "highexplosivegrenade"),
    "incendiary": ("Incendiary", "incgrenade", "incendiary", "incendiarygrenade"),
    "molotov": ("Molotov", "molotov"),
    "smoke": ("Smoke", "smoke", "smokegrenade"),
}
_ITEM_KEYS = {alias: key for key, aliases in _ITEMS.items() for alias in aliases[1:]}
_EFFECT_EVENTS = {
    "flashbang_detonate": "flash",
    "hegrenade_detonate": "he",
    "smokegrenade_detonate": "smoke",
}
# inferno_startburn does not by itself establish Molotov vs Incendiary.
# Do not attribute that event to either grenade without an entity linkage.


def _item(value):
    if isinstance(value, str):
        slug = "".join(c for c in value.lower().removeprefix("weapon_") if c.isalnum())
        return _ITEM_KEYS.get(slug)
    return None


def _tick(value):
    if isinstance(value, Integral) and not isinstance(value, bool) and value >= 0:
        return int(value)
    return None


def _player(value):
    if isinstance(value, Integral) and not isinstance(value, bool) and 0 < value < 2**64:
        return str(int(value))
    if isinstance(value, str) and len(value) <= 20 and value.isascii() and value.isdecimal():
        # Keep Steam IDs lossless; reject scientific notation and float values.
        return str(int(value)) if 0 < int(value) < 2**64 else None
    return None


def _rows(value):
    if hasattr(value, "to_dict"):
        value = value.to_dict("records")
    if not isinstance(value, list):
        return []
    return [row for row in value if isinstance(row, dict)]


def _try(fn):
    try:
        return fn()
    except BaseException as exc:
        # Optional streams and a Rust decoder panic are not evidence of
        # absence. Never intercept process exits or keyboard interrupts.
        if not isinstance(exc, Exception) and type(exc).__name__ != "PanicException":
            raise
        return None


def extract_utility(
    parser, *, start_tick, freeze_tick, opening_end_tick, player_ids, sample_tick=None, side="CT"
):
    """Return display rows with exact ticks for verified utility observations.

    Purchase actions (not net purchases after returns) are recorded inside
    [round start, freeze end], releases and
    effects inside [freeze end, opening end]. An exact living player's inventory
    sample can support both presence and absence at that tick only. No rows
    means no positively supported findings, not proof no grenade was used.
    """
    if sample_tick is None:
        sample_tick = freeze_tick
    if side not in ("T", "CT"):
        raise ValueError("Expected side T or CT")
    team_num = 3 if side == "CT" else 2
    ticks = tuple(_tick(t) for t in (start_tick, freeze_tick, sample_tick, opening_end_tick))
    if any(t is None for t in ticks) or ticks != tuple(sorted(ticks)):
        raise ValueError("Expected start <= freeze <= inventory sample <= opening end")
    start_tick, freeze_tick, sample_tick, opening_end_tick = ticks
    players = {_player(key): value for key, value in player_ids.items()}
    players.pop(None, None)
    if not players:
        return []

    purchases = defaultdict(list)
    throws = defaultdict(list)
    effects = defaultdict(list)

    requested = ["item_purchase", "weapon_fire", *_EFFECT_EVENTS]
    batch = _try(lambda: parser.parse_events(requested))
    frames = {}
    batch_ok = isinstance(batch, (list, tuple))
    if batch_ok:
        for result in batch:
            if (isinstance(result, (list, tuple)) and len(result) == 2
                    and result[0] in requested):
                frames[result[0]] = result[1]
    if "item_purchase" not in frames:
        # The installed decoder may expose this derived stream only singly.
        frames["item_purchase"] = _try(lambda: parser.parse_event("item_purchase"))
    for name in requested[1:]:
        # If a successful multi-event query doesn't return an optional event,
        # it is not worth a second full-demo parse merely to ask again.
        if not batch_ok:
            frames[name] = _try(lambda: parser.parse_event(name))

    for row in _rows(frames.get("item_purchase")):
        tick, sid, key = _tick(row.get("tick")), _player(row.get("steamid")), _item(row.get("item_name"))
        if tick is not None and start_tick <= tick <= freeze_tick and sid in players and key:
            purchases[sid, key].append(tick)

    for row in _rows(frames.get("weapon_fire")):
        tick, sid, key = _tick(row.get("tick")), _player(row.get("user_steamid")), _item(row.get("weapon"))
        if tick is not None and freeze_tick <= tick <= opening_end_tick and sid in players and key:
            throws[sid, key].append(tick)

    for event, key in _EFFECT_EVENTS.items():
        for row in _rows(frames.get(event)):
            tick, sid = _tick(row.get("tick")), _player(row.get("user_steamid"))
            if tick is not None and freeze_tick <= tick <= opening_end_tick and sid in players:
                effects[sid, key].append((event, tick))

    inv = _try(lambda: parser.parse_ticks(
        ["inventory", "team_num", "is_alive"],
        ticks=[sample_tick],
        players=[int(sid) for sid in players],
    ))
    samples = defaultdict(list)
    for row in _rows(inv):
        sid = _player(row.get("steamid"))
        items = row.get("inventory")
        if (_tick(row.get("tick")) == sample_tick and sid in players
                and row.get("team_num") == team_num and row.get("is_alive") is True
                and isinstance(items, (list, tuple)) and items
                and all(isinstance(item, str) and item.strip() for item in items)):
            samples[sid].append(Counter(key for item in items if (key := _item(item))))
    # Conflicting inventories from a duplicated sample are unknown.
    inventories = {
        sid: seen[0] for sid, seen in samples.items() if all(counts == seen[0] for counts in seen)
    }
    found = set(purchases) | set(throws) | set(effects)
    found.update((sid, key) for sid, items in inventories.items() for key in items)

    result = []
    for sid, key in sorted(found, key=lambda k: (str(players[k[0]]).casefold(), k[0], k[1])):
        buy_ticks = sorted(purchases.get((sid, key), []))
        throw_ticks = sorted(throws.get((sid, key), []))
        detonation = sorted(effects.get((sid, key), []), key=lambda event: (event[1], event[0]))
        carry_count = inventories[sid][key] if sid in inventories else None
        result.append({
            "player_id": sid,
            "player": str(players[sid] or sid),
            "position": "Role unverified",
            "item": _ITEMS[key][0],
            "bought": True if buy_ticks else None,
            "carried": carry_count > 0 if carry_count is not None else None,
            "thrown": True if throw_ticks else None,
            "detonated": True if detonation else None,
            "moment": None,
            "purchaseTick": buy_ticks[0] if buy_ticks else None,
            "carryTick": sample_tick if carry_count else None,
            "throwTick": throw_ticks[0] if throw_ticks else None,
            "detonationTick": detonation[0][1] if detonation else None,
            "evidence": {
                "purchase": {"source": "item_purchase", "ticks": buy_ticks} if buy_ticks else None,
                "inventory": {"source": "inventory", "tick": sample_tick, "count": carry_count}
                if carry_count is not None else None,
                "throw": {"source": "weapon_fire", "ticks": throw_ticks} if throw_ticks else None,
                "effect": [{"source": event, "tick": tick} for event, tick in detonation],
            },
        })
    return result
