"""Versioned signals derived from already extracted CS2 demo evidence.

This is presentation-neutral. It never reparses a demo, expands compressed
routes, uses projected radar coordinates, or treats missing rows as negatives.
"""
from collections import Counter
from collections.abc import Mapping
from math import hypot, isfinite

from .scout_tactics import _clock, _plant
from .scout_zones import lane_table

RULESET = "bobby-scout-batch1-v1"
BATCH1_FIELDS = frozenset({
    "batch1Ruleset","loadoutTier","awpCoverage","awpPositions","tempoBucket","commitTick","commitMoment",
    "commitSeconds","commitBasis","lurk","lurkCoverage","lurkCandidates","openingDuel",
})
_SITES = {"BombsiteA":"A", "BombsiteB":"B"}
_TIERS = {"full", "strict_eco", "mixed"}
_LURK_DISTANCE = 1500.0
_SPAWN = {"CT_SPAWN", "T_SPAWN"}
_PACK_LANES = {
    "de_dust2":{"A":{"A_SITE","A_LONG","A_SHORT"},"B":{"B_SITE","TUNS"}},
    "de_mirage":{"A":{"A_SITE","A_RAMP","A_PALACE"},"B":{"B_SITE","B_APPS"}},
    "de_ancient":{"A":{"A_SITE"},"B":{"B_SITE"}},
}


def _dict(value):
    return value if isinstance(value, Mapping) else {}


def _list(value):
    return value if isinstance(value, (list,tuple)) else ()


def _name(value):
    return value.strip() if isinstance(value, str) and len(value) <= 120 else ""


def _at(tick, moments):
    if type(tick) is int and moments.get(tick) == f"tick-{tick}":
        return f"tick-{tick}"
    return None


def _actors(roster):
    people = [_dict(actor) for actor in _list(roster)]
    ids = Counter(_name(actor.get("id")) for actor in people)
    return {_name(actor.get("id")):actor for actor in people
            if _name(actor.get("id")) and ids[_name(actor.get("id"))] == 1 and actor.get("side") in {"CT","T"}}


def _frames(frames, people, freeze, end):
    by_tick = {}
    for raw in _list(frames) if len(_list(frames)) <= 2650 else ():
        frame = _dict(raw)
        tick, rows = frame.get("tick"), _list(frame.get("players"))
        if type(tick) is not int or not freeze <= tick <= end:
            continue
        if tick in by_tick or len(rows) > 20:
            by_tick[tick] = {}  # all actor assertions at a conflicting frame abstain
            continue
        seen = {}
        for player in map(_dict,rows):
            pid = _name(player.get("id"))
            if pid not in people:
                continue
            if pid in seen or player.get("side") != people[pid]["side"] or type(player.get("isAlive")) is not bool:
                seen[pid] = None
            else:
                seen[pid] = player
        by_tick[tick] = {pid:player for pid,player in seen.items() if player is not None}
    return by_tick


def _empty_opening():
    return {"firstContactPlayerId":None,"firstContactPlayer":None,"firstContactLane":None,"firstContactRole":None,
            "firstKillAttackerId":None,"firstKillAttacker":None,"firstKillVictimId":None,"firstKillVictim":None,
            "firstKillLane":None,"teamGotFirstKill":None,"moment":None,"contactTick":None,"contactMoment":None,
            "killTick":None,"killMoment":None,"contactCoverage":"unknown","killCoverage":"unknown"}


def _event(contacts, stream, window, people):
    freeze, end = window
    field, source = ("firstDamage","player_hurt") if stream == "damage" else ("firstKill","player_death")
    coverage = _dict(contacts.get("coverage")).get(stream)
    if _dict(contacts.get("coverageReason")).get(stream) is not None:
        return "unknown",None
    rows = tuple(map(_dict,_list(contacts.get(field))))
    if coverage == "none_observed":
        return ("none_observed" if not rows else "unknown"), None
    if coverage != "observed" or not rows:
        return "unknown", None
    tick = rows[0].get("tick")
    for event in rows:
        a, v = (_name(event.get(role + "Id")) for role in ("attacker","victim"))
        sa, sv = (people.get(pid,{}).get("side") for pid in (a,v))
        if (type(event.get("tick")) is not int or not freeze <= event["tick"] <= end
                or event["tick"] != tick or event.get("tickClock") != "demo"
                or event.get("kind") != stream or event.get("source") != source
                or event.get("attackerId") != a or event.get("victimId") != v or sa not in {"CT","T"} or sv not in {"CT","T"} or sa == sv
                or event.get("attackerSide") != sa or event.get("victimSide") != sv):
            return "unknown",None
    if len(rows) != 1:
        return "tied",None
    return "observed",rows[0]


def _event_lane(event, role, lanes):
    position = _dict(event.get(role+"Position"))
    timely = (position.get("positionSource") == "parse_ticks_exact" and position.get("positionSampleTick") == event["tick"]
              and position.get("id") == event[role+"Id"] and position.get("side") == event[role+"Side"])
    native = _name(position.get("nativeCallout")) if timely else ""
    event_native = _name(event.get(role+"EventNativeCallout"))
    if native and event_native and native != event_native:
        return None
    return lanes.get(native or event_native)


def _opening(contacts, side, people, window, lanes):
    out = _empty_opening()
    for stream in ("damage","kill"):
        status,event = _event(contacts,stream,window,people)
        out["contactCoverage" if stream == "damage" else "killCoverage"] = status
        if event is None:
            continue
        role = "attacker" if event["attackerSide"] == side else "victim"
        if stream == "damage":
            pid = event[role+"Id"]
            out.update(firstContactPlayerId=pid,firstContactPlayer=_name(people[pid].get("label")) or "Unidentified player",
                       firstContactRole=role,firstContactLane=_event_lane(event,role,lanes),contactTick=event["tick"])
        else:
            a,v = event["attackerId"],event["victimId"]
            out.update(firstKillAttackerId=a,firstKillAttacker=_name(people[a].get("label")) or "Unidentified player",
                       firstKillVictimId=v,firstKillVictim=_name(people[v].get("label")) or "Unidentified player",
                       teamGotFirstKill=role=="attacker",firstKillLane=_event_lane(event,role,lanes),killTick=event["tick"])
    return out


def _economy(economy, side, freeze, phase):
    econ = _dict(economy)
    if (econ.get("ruleset") != "freeze-loadout-v1" or econ.get("sampleTick") != freeze
            or econ.get("tickClock") != "demo" or econ.get("phase") != phase
            or econ.get("snapshotStatus") == "unavailable"):
        return {}
    return _dict(_dict(econ.get("sides")).get(side))


def _inventory(proven, kits, own, side, freeze):
    if isinstance(proven,Mapping) and side in proven:
        found = proven[side]
        if found is None:
            return None, "partial" if kits.get("coverage") == "incomplete" else "unknown"
        if (kits and kits.get("coverage") != "complete"):
            return None,"partial"
        if (not isinstance(found,(list,tuple)) or len(found) > 5 or len(own) != 5 or
                any(not isinstance(pid,str) or pid not in own for pid in found) or len(set(found)) != len(found)):
            return None,"partial"
        return list(found),"observed"

    # The extractor normally passes the compact trusted assertion above. A
    # caller retaining the full local classification may use the exact kits.
    rows = list(map(_dict,_list(kits.get("players"))))
    if len(rows) != 5 or len(own) != 5 or kits.get("coverage") != "complete":
        return None, "partial" if kits.get("coverage") == "incomplete" else "unknown"
    seen, awps = set(),[]
    for kit in rows:
        pid, ids = _name(kit.get("playerId")),_list(kit.get("inventoryItemIds"))
        if (pid not in own or pid in seen or kit.get("side") != side or kit.get("sampleTick") != freeze
                or kit.get("complete") is not True or not ids or any(type(x) is not int or x < 1 for x in ids)):
            return None,"partial"
        seen.add(pid)
        if 9 in ids:
            awps.append(pid)
    return awps,"observed"


def _awp_positions(awps, own, frames, lanes, freeze, end, rate, step):
    result = []
    for pid in sorted(awps or ()):
        early = freeze + 12*rate
        settle = freeze + 20*rate
        lane_at = lambda t: lanes.get(_name(frames[t][pid].get("nativeCallout")))
        player_at = lambda t: _dict(frames.get(t,{}).get(pid))
        # A tracked death and later tracked live row conflict with this round's
        # one-life assumption. Do not publish either position on that evidence.
        live_after_death, dead, seen_death = False, False, None
        for t in sorted(frames):
            alive = player_at(t).get("isAlive")
            if alive is False:
                dead = True
                if seen_death is None:
                    seen_death = t
            if alive is True and dead:
                live_after_death = True
                break
        early_lane = settle_lane = None
        early_tick = settle_tick = None
        early_basis = None
        if not live_after_death:
            if early < end and player_at(early).get("isAlive") is True:
                early_lane = lane_at(early)
                if early_lane:
                    early_tick,early_basis = early,"exact"
            elif seen_death is not None and seen_death <= early and seen_death < end:
                # Only use the last verified live frame adjacent to the first
                # observed dead frame. An unobserved gap could hide a rotation.
                prior = max((t for t in frames if t < seen_death and player_at(t).get("isAlive") is True),default=None)
                if prior is not None and seen_death - prior <= step and lane_at(prior):
                    early_lane,early_tick,early_basis = lane_at(prior),prior,"pre_death"
            if settle < end and player_at(settle).get("isAlive") is True:
                settle_lane = lane_at(settle)
                if settle_lane:
                    settle_tick = settle
        result.append({"playerId":pid,"player":_name(own[pid].get("label")) or "Unidentified player",
                       "earlyLane":early_lane,"earlyTick":early_tick,"earlyMoment":None,"earlyBasis":early_basis,
                       "settleLane":settle_lane,"settleTick":settle_tick,"settleMoment":None})
    return result


def _site_commit(own, frames, grid, lanes, end):
    # A transient sample is not a commit. Require a stable group of at least
    # three historical living Ts inside the same native site for adjacent grid samples.
    if len(own) != 5:
        return None,None,False
    previous, seen_at_site, complete, possible_earlier = {}, False, True, False
    grid_set = set(grid)
    off_grid = set()
    for tick,players in frames.items():
        if tick in grid_set:
            continue
        sites = Counter(_SITES.get(_name(p.get("nativeCallout"))) for pid,p in players.items()
                        if pid in own and p.get("isAlive") is True)
        seen_at_site |= bool(sites.get("A") or sites.get("B"))
        if max(sites.get("A",0),sites.get("B",0)) >= 3:
            off_grid.add(tick)
    last_tick = None
    for tick in grid:
        sample = frames.get(tick,{})
        mapped = {pid:_dict(sample.get(pid)) for pid in own}
        complete &= all(p.get("isAlive") is False or
                        (p.get("isAlive") is True and _name(p.get("nativeCallout")) in lanes) for p in mapped.values())
        local = {site:{pid for pid,p in mapped.items() if p.get("isAlive") is True and _name(p.get("nativeCallout")) == native}
                 for native,site in _SITES.items()}
        seen_at_site |= any(local.values())
        for site in ("A","B"):
            if (tick < end and complete and not possible_earlier and len(local[site] & previous.get(site,set())) >= 3
                    and not any(other < last_tick for other in off_grid)):
                # The next sample confirms the earlier observed occupancy;
                # it is not an extra second of elapsed commit time.
                return last_tick,site,False
        if any(len(previous.get(site,set())) >= 3 and len(previous[site] & local[site]) < 3 for site in ("A","B")):
            possible_earlier = True  # an earlier single sample might be the first commit
        previous = local
        last_tick = tick
    return None,None,bool(complete and not seen_at_site)


def _xy(player):
    row = _dict(player.get("world"))
    x,y = row.get("x"),row.get("y")
    if all(type(a) in (int,float) and abs(a) <= 1_000_000 and isfinite(a) for a in (x,y)):
        return x,y
    return None


def _lurk(own, frames, lanes, pack_lanes, site, tick, freeze, rate, tactics):
    if len(own) != 5 or not site or type(tick) is not int or not pack_lanes:
        return None,"unknown",[]
    sample = frames.get(tick,{})
    if any(pid not in sample for pid in own):
        return None, "partial" if sample else "unknown", []
    living = {pid:sample[pid] for pid in own if sample[pid]["isAlive"] is True}
    if any(_dict(rows.get(pid)).get("isAlive") is False
           for observed_tick,rows in frames.items() if observed_tick < tick for pid in living):
        return None,"partial",[]  # a contradictory alive-after-death row cannot prove isolation
    if len(living) < 4:
        return None,"unknown",[]
    mapped = {pid:lanes.get(_name(row.get("nativeCallout"))) for pid,row in living.items()}
    if any(lane is None for lane in mapped.values()):
        return None,"partial",[]
    direct = set(pack_lanes[site])
    mid_count = _dict(tactics.get("laneCounts")).get("MID")
    if (site == "B" and tactics.get("primaryLabel") == "B Split" and tactics.get("confidence") == "observed"
            and tactics.get("targetSite") == "B" and type(mid_count) is int and mid_count >= 2):
        direct.add("MID")
    pack = {pid for pid,lane in mapped.items() if lane in direct}
    if len(pack) < 3:
        return None,"partial",[]
    opposite = pack_lanes["B" if site=="A" else "A"]
    # A player on a flank or in spawn is not automatically the lurker. Only
    # an independently recognized opposite-half lane can enter this filter.
    candidates = [pid for pid,lane in mapped.items() if pid not in pack and lane in opposite and lane not in _SPAWN]
    pack_xy = [_xy(living[pid]) for pid in sorted(pack)]
    centroid = (tuple(sum(p[i] for p in pack_xy)/len(pack_xy) for i in (0,1))
                if all(p is not None for p in pack_xy) else None)
    results = []
    for pid in sorted(candidates):
        point = _xy(living[pid])
        known = centroid is not None and point is not None
        distance = hypot(point[0]-centroid[0],point[1]-centroid[1]) if known else None
        if known and distance < _LURK_DISTANCE:
            continue
        player = living[pid]
        results.append({"playerId":pid,"player":_name(own[pid].get("label")) or "Unidentified player",
                        "lane":mapped[pid],"callout":_name(player.get("nativeCallout")) or None,
                        "targetSite":site,"tick":tick,"time":_clock(tick,freeze,rate),"moment":None,
                        "distanceVerified":known,"distanceUnits":round(distance,1) if known else None})
    if len(results) > 1:
        return None,"partial",results  # do not nominate a single best guess or count this as an absence
    if results:
        return results[0],"observed" if results[0]["distanceVerified"] else "partial",results
    return None,"observed",[]


def batch1_anchor_ticks(fields):
    """Ordered unique optional exact sampled pins; contacts already carry pins."""
    ticks = [fields.get("commitTick")]
    for key in ("earlyTick","settleTick"):
        ticks.extend(p.get(key) for p in fields.get("awpPositions", ()))
    return tuple(dict.fromkeys(t for t in ticks if type(t) is int))


def bind_batch1(fields, retained_moments):
    moments = _dict(retained_moments)
    opening = {**fields["openingDuel"]}
    opening["contactMoment"] = _at(opening["contactTick"],moments)
    opening["killMoment"] = _at(opening["killTick"],moments)
    opening["moment"] = opening["contactMoment"] or opening["killMoment"]
    lut = lambda row:{**row, "moment":_at(row["tick"],moments)} if row else None
    return {**fields, "commitMoment":_at(fields["commitTick"],moments),
            "awpPositions":[{**p,"earlyMoment":_at(p["earlyTick"],moments),
                              "settleMoment":_at(p["settleTick"],moments)} for p in fields["awpPositions"]],
            "lurk":lut(fields["lurk"]),"lurkCandidates":[lut(row) for row in fields["lurkCandidates"]],
            "openingDuel":opening}


def derive_batch1(*,side,roster,frames,routes,contacts,plant,window,tactics,economy=None,
                  awp_player_ids_by_side=None,retained_moments=None):
    """Build additive per-side signals. Only exact indexed samples are consumed."""
    del routes
    out = {"batch1Ruleset":RULESET,"loadoutTier":"unknown","awpCoverage":"unknown","awpPositions":[],
           "tempoBucket":None,"commitTick":None,"commitMoment":None,"commitSeconds":None,"commitBasis":None,
           "lurk":None,"lurkCoverage":"unknown","lurkCandidates":[],"openingDuel":_empty_opening()}
    source = _dict(window)
    freeze,end,rate,step = (source.get(k) for k in ("freezeEndTick","roundEndTick","tickRate","positionSampleStepTicks"))
    if (side not in ("CT","T") or not all(type(x) is int for x in (freeze,end,rate,step)) or not 0 <= freeze < end
            or rate not in {32,64,128} or step not in {rate//4,rate} or end-freeze > 600*rate):
        return out
    people = _actors(roster)
    own = {pid:actor for pid,actor in people.items() if actor["side"] == side}
    frames = _frames(frames,people,freeze,end)
    phase = _name(source.get("roundPhase"))
    map_name = _name(source.get("mapName"))
    lanes = lane_table(map_name)
    kit = _economy(economy,side,freeze,phase)
    if phase == "regulation_pistol":
        out["loadoutTier"] = "pistol"
    elif (phase == "regulation_buy" and kit.get("coverage") == "complete" and _name(kit.get("classification")) in _TIERS):
        out["loadoutTier"] = kit["classification"]
    awps,out["awpCoverage"] = _inventory(awp_player_ids_by_side,kit,own,side,freeze)
    out["awpPositions"] = _awp_positions(awps,own,frames,lanes,freeze,end,rate,step)
    out["openingDuel"] = _opening(_dict(contacts),side,people,(freeze,end),lanes)
    if side == "T":
        plant = _dict(plant)
        ticks = sorted(set(range(freeze,end,step)) | {end})
        coverage = _dict(source.get("plantEvidenceCoverage")).get("status")
        tick = site = basis = None
        if coverage == "observed":
            tick,site = _plant(plant,freeze,end)
            basis = "plant" if tick is not None else None
        elif coverage == "none_observed" and not plant and lanes:
            tick,site,clean = _site_commit(own,frames,ticks,lanes,end)
            basis = "site" if tick is not None else None
            if tick is None and clean:
                out["tempoBucket"] = "uncommitted"
        if tick is not None:
            elapsed = (tick-freeze)/rate
            out.update(commitSeconds=elapsed,commitTick=tick,commitBasis=basis,
                       tempoBucket="fast" if tick-freeze < 35*rate else "mid" if tick-freeze <= 75*rate else "late")
            out["lurk"],out["lurkCoverage"],out["lurkCandidates"] = _lurk(
                own,frames,lanes,_PACK_LANES.get(map_name),site,tick,freeze,rate,_dict(tactics))
    return bind_batch1(out,retained_moments) if retained_moments is not None else out
