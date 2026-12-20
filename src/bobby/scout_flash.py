"""Native CS2 flash detonation evidence; observations, not intent or assists.

Valve build event schema:
https://github.com/SteamTracking/GameTracking-CS2/blob/master/game/csgo/pak01_dir/resource/mod.gameevents
"""

from collections import Counter, defaultdict
from copy import deepcopy
from dataclasses import dataclass
from math import isfinite
import re


RULE = "native-flash-impact-v1"
_HASH = re.compile(r"[0-9a-f]{64}\Z")
_TYPES = ("enemy", "teammate", "self")
_TEAM = {2: "T", 3: "CT"}


@dataclass(frozen=True)
class Scope:
    demo_sha256: str
    match_epoch_tick: int
    round_number: int
    freeze_tick: int
    score_tick: int
    tick_clock: str = "demo"
    opening_end_tick: int | None = None


@dataclass(frozen=True)
class NativeStream:
    name: str
    demo_sha256: str
    match_epoch_tick: int
    tick_clock: str
    rows: tuple | list | None


def _int(value):
    return value if type(value) is int and value >= 0 else None


def _steam(value):
    if type(value) is int:
        value = str(value)
    if (not isinstance(value, str) or len(value) > 20 or not value.isascii()
            or not value.isdecimal() or not 0 < int(value) < 2**64):
        return None
    return str(int(value))


def _entity(value):
    return value if type(value) is int and 0 < value <= 65535 else None


def _side(value):
    return _TEAM.get(value) if type(value) in (int, float) else None


def _reported_seconds(value):
    if type(value) not in (int, float) or value <= 0:
        return None
    try:
        return float(value) if isfinite(value) else None
    except OverflowError:
        return None


def _stream_state(stream, name, scope):
    if stream is None:
        return "unavailable"
    if (not isinstance(stream, NativeStream) or stream.name != name
            or (stream.demo_sha256, stream.match_epoch_tick, stream.tick_clock) != (
                scope.demo_sha256, scope.match_epoch_tick, scope.tick_clock)):
        return "scope_mismatch"
    if not isinstance(stream.rows, (list, tuple)):
        return "unavailable"
    return "read" if stream.rows else "empty"


def _belongs(row, stream):
    # Optional row tags are not silently overwritten by a broader envelope.
    return (
        row.get("demo_sha256", stream.demo_sha256) == stream.demo_sha256
        and row.get("match_epoch_tick", stream.match_epoch_tick) == stream.match_epoch_tick
        and row.get("tick_clock", stream.tick_clock) == stream.tick_clock
        and row.get("event_name", stream.name) == stream.name
        and row.get("is_warmup_period") is False
    )


def _verified_roster(roster):
    history = defaultdict(list)
    for row in roster:
        if isinstance(row, dict) and (pid := _steam(row.get("id"))) is not None:
            history[pid].append(row.get("side"))
    return {pid: sides[0] for pid, sides in history.items()
            if len(sides) == 1 and sides[0] in ("T", "CT")}


def reduce_flash_impact(scope, roster, detonations, blinds):
    """Project only native event-linked effects within a caller-verified round.

    Stream metadata may only be asserted when the same parser recording and
    live epoch are independently known. Numeric round captions and timestamp
    proximity are deliberately not a join. End tick is inclusive; no order
    within a tick or relationship to subsequent damage/deaths is claimed.
    """
    if (not isinstance(scope, Scope) or not isinstance(scope.demo_sha256, str)
            or not _HASH.fullmatch(scope.demo_sha256) or scope.tick_clock != "demo"
            or any(_int(v) is None for v in (scope.match_epoch_tick, scope.round_number,
                                             scope.freeze_tick, scope.score_tick))
            or scope.round_number == 0
            or not scope.match_epoch_tick <= scope.freeze_tick <= scope.score_tick
            or (scope.opening_end_tick is not None and (
                _int(scope.opening_end_tick) is None
                or not scope.freeze_tick <= scope.opening_end_tick <= scope.score_tick))):
        raise ValueError("Expected an exact, verified native demo round window")
    end = scope.opening_end_tick if scope.opening_end_tick is not None else scope.score_tick
    det_state = _stream_state(detonations, "flashbang_detonate", scope)
    blind_state = _stream_state(blinds, "player_blind", scope)
    roster = _verified_roster(roster)
    result = {
        "ruleset": RULE, "demoSha256": scope.demo_sha256,
        "roundNumber": scope.round_number, "tickClock": scope.tick_clock,
        "matchEpochStartTick": scope.match_epoch_tick,
        "window": {"startTick": scope.freeze_tick, "endTick": end},
        "detonationStream": det_state, "blindStream": blind_state, "flashes": [],
        "unlinkedBlindRows": 0, "unverifiedDetonationRows": 0,
    }
    if det_state != "read":
        if blind_state == "read":
            result["unlinkedBlindRows"] = sum(
                isinstance(row, dict) and _belongs(row, blinds)
                and (tick := _int(row.get("tick"))) is not None
                and scope.freeze_tick <= tick <= end
                for row in blinds.rows
            )
        return result

    effects, by_tick = defaultdict(list), defaultdict(set)
    for i, row in enumerate(detonations.rows):
        if not isinstance(row, dict):
            result["unverifiedDetonationRows"] += 1
            continue
        tick = _int(row.get("tick"))
        if tick is None:
            result["unverifiedDetonationRows"] += 1
            continue
        if not scope.freeze_tick <= tick <= end or row.get("is_warmup_period") is True:
            continue
        entity, thrower = _entity(row.get("entityid")), _steam(row.get("user_steamid"))
        side = _side(row.get("user_team_num"))
        if (not _belongs(row, detonations) or entity is None or thrower is None
                or side is None or roster.get(thrower) != side):
            result["unverifiedDetonationRows"] += 1
            continue
        key = tick, entity, thrower
        effects[key].append((i, row))
        by_tick[tick].add(key)

    recipients, disputed = defaultdict(lambda: defaultdict(list)), defaultdict(set)

    def unresolved(tick, entity, thrower, source_ordinal):
        result["unlinkedBlindRows"] += 1
        # Partial joins may only downgrade, never create a positive. If all
        # fields are present but disagree, prefer an entity match to flag the
        # suspected conflict without affecting unrelated same-tick grenades.
        options = by_tick.get(tick, ())
        if entity is not None:
            candidates = [key for key in options if key[1] == entity]
        elif thrower is not None:
            candidates = [key for key in options if key[2] == thrower]
        else:
            candidates = options
        for candidate in candidates:
            disputed[candidate].add(source_ordinal)

    if blind_state == "read":
        for i, row in enumerate(blinds.rows):
            if not isinstance(row, dict):
                result["unlinkedBlindRows"] += 1
                continue
            tick = _int(row.get("tick"))
            if tick is None:
                result["unlinkedBlindRows"] += 1
                continue
            if not scope.freeze_tick <= tick <= end or row.get("is_warmup_period") is True:
                continue
            entity = _entity(row.get("entityid"))
            thrower, recipient = _steam(row.get("attacker_steamid")), _steam(row.get("user_steamid"))
            a_side, v_side = _side(row.get("attacker_team_num")), _side(row.get("user_team_num"))
            seconds = _reported_seconds(row.get("blind_duration"))
            key = tick, entity, thrower
            if (not _belongs(row, blinds) or entity is None or thrower is None or recipient is None
                    or len(effects.get(key, ())) != 1 or seconds is None
                    or a_side is None or v_side is None
                    or roster.get(thrower) != a_side or roster.get(recipient) != v_side):
                unresolved(tick, entity, thrower, i)
                continue
            relation = "self" if thrower == recipient else "teammate" if a_side == v_side else "enemy"
            recipients[key][recipient].append((i, relation, seconds))

    for key, matched in sorted(effects.items()):
        tick, entity, thrower = key
        duplicate = len(matched) != 1
        people = []
        for pid, rows in sorted(recipients[key].items()):
            relations = {r for _, r, _ in rows}
            values = {seconds for _, _, seconds in rows}
            if len(relations) != 1:
                disputed[key].update(i for i, _, _ in rows)
                continue
            if len(values) != 1:
                disputed[key].update(i for i, _, _ in rows)
            people.append({
                "victimId": pid, "relation": next(iter(relations)),
                "reportedDurationSeconds": next(iter(values)) if len(values) == 1 else None,
                "blindSourceOrdinals": [i for i, _, _ in rows],
            })
        status = ("ambiguous" if duplicate else "unknown" if not people else
                  "partial" if disputed[key] else "observed")
        reason = ("duplicate_detonation_key" if duplicate else
                  "native_blind_stream_" + blind_state if blind_state != "read" else
                  "no_attested_blind_rows" if not people else
                  "conflicting_or_incomplete_blind_rows" if disputed[key] else None)
        result["flashes"].append({
            "id": "flashbang_detonate:" + str(matched[0][0]), "detonationTick": tick,
            "entityId": entity, "throwerId": thrower, "throwerSide": roster[thrower],
            "detonationSourceOrdinals": [i for i, _ in matched],
            "status": status, "reason": reason, "recipients": people,
            "unresolvedBlindOrdinals": sorted(disputed[key]),
            "confirmedCounts": {
                r: sum(p["relation"] == r for p in people) if people else None for r in _TYPES
            },
        })
    return result


@dataclass(frozen=True)
class NativeFlashTag:
    recording_scope: tuple
    tick: int
    entity: int
    thrower: str

    @property
    def key(self):
        return self.tick, self.entity, self.thrower


def _identity(scope):
    return scope.demo_sha256, scope.match_epoch_tick, scope.tick_clock, scope.round_number


def _cutoff(scope):
    return scope.opening_end_tick if scope.opening_end_tick is not None else scope.score_tick


def native_flash_tags(scope, stream):
    """Stand-in for a parser-internal sidecar collected before DTO projection."""
    if (not isinstance(scope, Scope) or not isinstance(stream, NativeStream)
            or stream.name != "flashbang_detonate"
            or (stream.demo_sha256, stream.match_epoch_tick, stream.tick_clock) != _identity(scope)[:3]
            or not isinstance(stream.rows, (list, tuple))):
        return ()
    tags = []
    for row in stream.rows:
        if not isinstance(row, dict) or row.get("is_warmup_period") is not False:
            continue
        if ((row.get("demo_sha256", scope.demo_sha256),
             row.get("match_epoch_tick", scope.match_epoch_tick),
             row.get("tick_clock", scope.tick_clock)) != _identity(scope)[:3]
                or row.get("event_name", stream.name) != stream.name):
            continue
        tick, entity, thrower = row.get("tick"), row.get("entityid"), _steam(row.get("user_steamid"))
        if (type(tick) is int and scope.freeze_tick <= tick <= _cutoff(scope)
                and type(entity) is int and 0 < entity <= 65535 and thrower is not None):
            tags.append(NativeFlashTag(_identity(scope), tick, entity, thrower))
    return tuple(tags)


def _context(round_dto, impact, scope):
    source = round_dto.get("source", {})
    return (
        isinstance(scope, Scope) and isinstance(source, dict) and isinstance(impact, dict)
        and impact.get("ruleset") == RULE
        and (impact.get("demoSha256"), impact.get("matchEpochStartTick"),
             impact.get("tickClock"), impact.get("roundNumber")) == _identity(scope)
        and (source.get("demoSha256"), source.get("liveMatchStartTick"),
             source.get("tickClock"), round_dto.get("round")) == _identity(scope)
        and source.get("freezeEndTick") == scope.freeze_tick
        and source.get("roundEndTick") == scope.score_tick
        and source.get("openingEndTick") == _cutoff(scope)
        and impact.get("window") == {"startTick": scope.freeze_tick, "endTick": _cutoff(scope)}
    )


def _is_flash(item):
    return (isinstance(item, dict) and item.get("item") == "Flashbang"
            and item.get("detonated") is True and item.get("side") in ("T", "CT")
            and _steam(item.get("player_id")) is not None)


def _has_effect_at(item, tick):
    evidence = item.get("evidence")
    effects = evidence.get("effect") if isinstance(evidence, dict) else None
    return isinstance(effects, list) and any(
        isinstance(effect, dict) and effect.get("source") == "flashbang_detonate"
        and type(effect.get("tick")) is int and effect["tick"] == tick for effect in effects
    )


def _exact_pin(round_dto, tick):
    matches = [row for row in round_dto.get("moments", [])
               if isinstance(row, dict) and (row.get("tick") == tick or row.get("id") == f"tick-{tick}")]
    return (f"tick-{tick}" if len(matches) == 1 and type(matches[0].get("tick")) is int
            and matches[0]["tick"] == tick and matches[0].get("id") == f"tick-{tick}" else None)


def _public_projection(impact, effect_ref, round_dto):
    status = impact.get("status")
    if status not in ("observed", "partial", "unknown"):
        return None
    counts = impact.get("confirmedCounts")
    if not isinstance(counts, dict):
        return None
    relations = ("enemy", "teammate", "self")
    normalized = {r: counts.get(r) for r in relations}
    if any((v is not None and (type(v) is not int or v < 0)) for v in normalized.values()):
        return None
    if status == "unknown" and any(v is not None for v in normalized.values()):
        return None
    durations = defaultdict(list)
    for person in impact.get("recipients", []):
        if isinstance(person, dict) and (name := person.get("relation")) in relations:
            value = person.get("reportedDurationSeconds")
            if type(value) in (int, float) and isfinite(value) and value > 0:
                durations[name].append(value)
    # Public refs are round-local slots, not hash/entity/Steam identifiers.
    tick = impact["detonationTick"]
    reason = impact.get("reason")
    reasons = (
        "native_blind_stream_empty", "native_blind_stream_unavailable",
        "native_blind_stream_scope_mismatch", "no_attested_blind_rows",
        "conflicting_or_incomplete_blind_rows",
    )
    if status == "observed":
        reason = None
    elif reason not in reasons:
        reason = "native_effect_coverage_unverified"
    return {
        "effectRef": effect_ref, "detonationTick": tick, "moment": _exact_pin(round_dto, tick),
        "status": status, "reason": reason, "confirmedCounts": normalized,
        "reportedDurationsSeconds": {r: sorted(durations[r]) for r in relations},
        "coverage": "native_effects_not_guaranteed_complete",
    }


def bridge_flash_impacts(round_dto, scope, impact_report, native_tags=None):
    """Return an unchanged legacy DTO + optional sanitized flashImpacts per item.

    Tags are private, out of band, independently collected from native rows.
    Within a legacy item, distinguishing effects derives from those IDs, NOT
    list order, nearest tick, or weapon fire. No tag means no new attribution.
    """
    projected = deepcopy(round_dto)
    # This call never trusts unverified/stale extras already in the base DTO.
    views = [projected.get("utility", [])]
    views.extend(opt.get("utility", []) for opt in projected.get("teamOptions", [])
                 if isinstance(opt, dict))
    for items in views:
        if isinstance(items, list):
            for item in items:
                if isinstance(item, dict):
                    item.pop("flashImpacts", None)
    if not _context(round_dto, impact_report, scope):
        projected["flashImpactCoverage"] = {"status": "unavailable", "reason": "scope_mismatch"}
        return projected
    tag_counts = Counter(tag.key for tag in (native_tags or ())
                         if isinstance(tag, NativeFlashTag) and tag.recording_scope == _identity(scope))
    if not tag_counts:
        projected["flashImpactCoverage"] = {"status": "unavailable", "reason": "no_native_entity_tags"}
        return projected

    reported = defaultdict(list)
    for effect in impact_report.get("flashes", []):
        if not isinstance(effect, dict):
            continue
        tick, entity = effect.get("detonationTick"), effect.get("entityId")
        thrower = _steam(effect.get("throwerId"))
        if (type(tick) is not int or not scope.freeze_tick <= tick <= _cutoff(scope)
                or type(entity) is not int or thrower is None):
            continue
        reported[(tick, entity, thrower)].append(effect)
    duplicate_keys = sum(n > 1 or len(reported[key]) > 1 for key, n in tag_counts.items())
    ready = []
    for key in sorted(tag_counts):
        if tag_counts[key] == 1 and len(reported[key]) == 1:
            effect = reported[key][0]
            public = _public_projection(effect, f"flash-effect-{len(ready) + 1}", round_dto)
            if public is not None:
                ready.append((key, effect.get("throwerSide"), public))

    # Both lists are read by the existing app. Their match requirement is the
    # native thrower's verified item/side and *a recorded detonation tick*;
    # this doesn't convert an old item’s effect slot into a resolved grenade.
    attached = set()
    duplicate_bindings = 0
    for key, side, public in ready:
        tick, _, thrower = key
        matched_views = [
            [item for item in items if _is_flash(item) and item["side"] == side
             and _steam(item["player_id"]) == thrower and _has_effect_at(item, tick)]
            for items in views if isinstance(items, list)
        ]
        if any(len(matches) > 1 for matches in matched_views):
            duplicate_bindings += 1
            continue
        for matches in matched_views:
            if len(matches) == 1:
                targets = matches[0].setdefault("flashImpacts", [])
                if not any(x["effectRef"] == public["effectRef"] for x in targets):
                    targets.append(deepcopy(public))
                    attached.add(public["effectRef"])
    projected["flashImpactCoverage"] = {
        "status": "observed_or_unknown" if attached else "unavailable",
        "boundEffectEntries": len(attached),
        "duplicateOccurrenceKeys": duplicate_keys,
        "duplicateUtilityBindings": duplicate_bindings,
        "reason": None if attached else "no_uniquely_attested_effects_in_utility_window",
    }
    return projected


def plan_opening_flashes(events, roster, window, digest, utility_by_side):
    """Return sanitized utility groups, coverage, and strictly supported tick pins.

    No native parse here. The authoritative streams must come from the same
    core parser pass/epoch as the verified round window, not a recovered or
    replay-nearest substitute. The old utility DTO is only rendering context.
    """
    freeze, score, rate = (window.get(k) for k in ("freezeEndTick", "roundEndTick", "tickRate"))
    if any(type(v) is not int for v in (freeze, score, rate)) or rate <= 0:
        return utility_by_side, {"status": "unavailable", "reason": "unverified_window"}, {}
    opening_end = min(score, freeze + 10 * rate)
    epoch, number = window.get("liveMatchStartTick"), window.get("roundNumber")
    scope = Scope(digest, epoch, number, freeze, score, opening_end_tick=opening_end)
    det = NativeStream("flashbang_detonate", digest, epoch, "demo", events.get("flashbang_detonate"))
    blind = NativeStream("player_blind", digest, epoch, "demo", events.get("player_blind"))
    try:
        impact = reduce_flash_impact(scope, roster, det, blind)
    except (TypeError, ValueError):
        return utility_by_side, {"status": "unavailable", "reason": "unverified_window"}, {}
    dto = {
        "round": number,
        "source": {"demoSha256": digest, "liveMatchStartTick": epoch, "tickClock": "demo",
                   "freezeEndTick": freeze, "roundEndTick": score, "openingEndTick": opening_end},
        "teamOptions": [
            {"side": side, "utility": utility_by_side.get(side, [])} for side in ("CT", "T")
        ],
        "moments": [],
    }
    projected = bridge_flash_impacts(dto, scope, impact, native_flash_tags(scope, det))
    utility = {view["side"]: view["utility"] for view in projected["teamOptions"]}
    timings = Counter(
        effect["detonationTick"]
        for items in utility.values() for item in items for effect in item.get("flashImpacts", ())
        if _positive_effect(effect)
    )
    pins = {
        tick: "Recorded flash detonation" if n == 1 else
        f"{n} recorded flash detonations at one tick; order unknown"
        for tick, n in timings.items()
    }
    return utility, projected["flashImpactCoverage"], pins


def _positive_effect(impact):
    return (impact.get("status") in ("observed", "partial")
            and any(type(v) is int and v > 0 for v in impact.get("confirmedCounts", {}).values()))


def bind_opening_flash_moments(utility_by_side, sampled_moments, pins):
    """Attach only real, exact position-cluster pins; otherwise keep moment null."""
    for items in utility_by_side.values():
        for item in items:
            for impact in item.get("flashImpacts", ()):
                tick = impact["detonationTick"]
                impact["moment"] = (
                    f"tick-{tick}" if _positive_effect(impact) and tick in pins
                    and bool(sampled_moments.get(tick)) else None
                )
