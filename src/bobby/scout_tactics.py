"""Derive tactical observations from exact sampled callouts without guessing intent."""
from collections import Counter, defaultdict
from collections.abc import Mapping

from .scout_zones import lane_table, settled_bucket

RULESET = "bobby-tactics-v1"

_MIRAGE_CT_A_EXITS = {"Ticket", "BombsiteA", "Jungle", "Stairs"}

# Distinct approach chains. Broad allocation buckets do not prove a route.
# key: (display name, sustained approach, required terminal, allowed bridge)
_APPROACH = {
    "de_dust2": {
        "A": {"A_SHORT": ("Short", "Catwalk ShortStairs Short", "", "APlatform"),
              "A_LONG": ("Long", "LongA ExtendedA Pit", "", "ARamp UnderA")},
        "B": {"TUNS": ("Tunnels", "UpperTunnel", "", ""),
              "MID": ("Mid", "MidDoors CTMid", "BDoors Window Hole", "")},
    },
    "de_mirage": {
        "A": {"A_RAMP": ("Ramp", "TRamp", "", ""),
              "A_PALACE": ("Palace", "PalaceInterior", "", "Scaffolding"),
              "A_CONNECTOR": ("Connector", "Connector", "", "Stairs Jungle")},
        "B": {"B_APPS": ("Apartments", "Apartments", "", ""),
              "B_SHORT": ("Short", "Catwalk", "", "")},
    },
}
_PUSH = {
    "de_dust2": {"UpperTunnel": "Upper Tunnel", "LongDoors": "Long Doors",
                 "OutsideLong": "Outside Long", "TopofMid": "Top Mid", "Suicide": "Suicide"},
    "de_mirage": {"Apartments": "Apartments", "TRamp": "T Ramp", "PalaceInterior": "Palace",
                  "TopofMid": "Top Mid"},
}
_SITE = {"BombsiteA": "A", "BombsiteB": "B"}
_SPAWN = {"T_SPAWN", "CT_SPAWN"}
_DEAD = object()


def _object(value):
    return value if isinstance(value, Mapping) else {}


def _rows(value):
    return value if isinstance(value, (list, tuple)) else ()


def _name(value):
    return value.strip() if isinstance(value, str) and len(value) <= 120 else ""


def _clock(tick, freeze, rate):
    return f"+{(tick - freeze) / rate:.2f}".rstrip("0").rstrip(".") + " s"


def _empty(side, reason):
    return {"ruleset": RULESET, "side": side, "primaryLabel": "Tactics unverified",
            "detail": reason, "tempo": None, "targetSite": None, "laneCounts": {},
            "earlyAggression": [], "anchorTick": None, "anchorMoment": None,
            "confidence": "unknown", "evidence": [], "routeCoverage": {"state": "unknown"},
            "dwellCoverage": {"state": "unknown"}, "formationSnapshot": None}


def _pin(tick, kind, players=(), lane=None):
    item = {"kind": kind, "tick": tick, "moment": None}
    if players:
        item["playerIds"] = sorted(players)
    if lane:
        item["lane"] = lane
    return item


def bind_tactics(tactics, retained_moments):
    """Only bind a target if the final timeline retained that exact native tick."""
    result, moments = dict(tactics), _object(retained_moments)

    def at(tick):
        return f"tick-{tick}" if type(tick) is int and moments.get(tick) == f"tick-{tick}" else None

    result["anchorMoment"] = at(result["anchorTick"])
    result["evidence"] = [{**item, "moment": at(item["tick"])} for item in result["evidence"]]
    result["earlyAggression"] = [{**item, "moment": at(item["startTick"])} for item in result["earlyAggression"]]
    if result["formationSnapshot"]:
        snap = result["formationSnapshot"]
        result["formationSnapshot"] = {**snap, "moment": at(snap["tick"])}
    return result


def _finish(result, label, detail, counts, tick, evidence, *, tempo=None, target=None, confidence="observed"):
    result.update(primaryLabel=label, detail=detail, laneCounts=dict(counts),
                  anchorTick=tick, evidence=evidence, tempo=tempo, targetSite=target, confidence=confidence)
    return result


def _event(contacts, kind, field, freeze, end):
    coverage = _object(contacts.get("coverage")).get(kind)
    rows = [_object(row).get("tick") for row in _rows(contacts.get(field))]
    if coverage == "none_observed":
        return None, not rows
    if (coverage != "observed" or not rows or
            any(type(tick) is not int or not freeze <= tick <= end or tick != rows[0] for tick in rows)):
        return None, False
    return rows[0], True


def _site_kill(contacts, tick):
    if tick is None:
        return None
    sites = set()
    for row in _rows(contacts.get("firstKill")):
        for role in ("attackerPosition", "victimPosition"):
            point = _object(_object(row).get(role))
            native = _name(point.get("nativeCallout"))
            if (point.get("side") == "T" and point.get("positionSource") == "parse_ticks_exact"
                    and point.get("positionSampleTick") == tick and native in _SITE):
                sites.add(_SITE[native])
    return next(iter(sites)) if len(sites) == 1 else None


def _plant(plant, freeze, end):
    tick = plant.get("tick")
    if type(tick) is not int or not freeze <= tick <= end:
        return None, None
    site = _SITE.get(_name(plant.get("nativeCallout")))
    if _object(plant.get("evidence")).get("source") != "bomb_planted":
        return None, None
    return tick, site if plant.get("site") == site else None


def _observations(frames, actors, times, lanes):
    result = {}
    valid = set(times)
    if len(_rows(frames)) > 2500:
        return result
    for frame in map(_object, _rows(frames)):
        tick, players = frame.get("tick"), _rows(frame.get("players"))
        if type(tick) is not int or tick not in valid:
            continue
        if tick in result or len(players) > 20:
            result[tick] = {}  # ambiguous actor/time rows do not prove any census
            continue
        found = {}
        for player in map(_object, players):
            who = _name(player.get("id"))
            if who not in actors:
                continue
            native = _name(player.get("nativeCallout"))
            if who in found or player.get("side") != actors[who]["side"]:
                found[who] = None
            elif player.get("isAlive") is False:
                found[who] = _DEAD
            else:
                found[who] = native if player.get("isAlive") is True and native in lanes else None
        result[tick] = found
    return result


def _coverage(actors, times, frames, lanes, rate, freeze, stop, step):
    expected = [tick for tick in times if tick <= stop]
    complete = present = dwell = 0
    known_players, ongoing = set(), {}
    for tick in expected:
        sample = frames.get(tick, {})
        if len(actors) == 5 and all(sample.get(pid) is not None for pid in actors):
            complete += 1
        if any(value is not None for value in sample.values()):
            present += 1
        for pid in actors:
            lane = lanes.get(sample.get(pid))
            if not lane or lane in _SPAWN:
                ongoing.pop(pid, None)
                continue
            known_players.add(pid)
            prev_lane, start, counted = ongoing.get(pid, (None, tick, False))
            if prev_lane != lane:
                start, counted = tick, False
            if not counted and tick - start >= rate:
                dwell += 1
                counted = True
            ongoing[pid] = (lane, start, counted)
    return (
        {"state": "complete" if expected and complete == len(expected) else "partial" if present else "unknown",
         "expectedFrames": len(expected), "completeFrames": complete, "observedFrames": present,
         "observedPlayers": len(known_players), "historicalRoster": len(actors), "sampleStepTicks": step,
         "windowStartTick": freeze, "windowEndTick": stop},
        {"state": "observed" if dwell else "insufficient" if present else "unknown", "minimumSeconds": 1,
         "sustainedLaneRuns": dwell},
    )


def _count_label(counts):
    return " - ".join(str(counts[lane]) + ("Mid" if lane == "MID" else lane)
                      for lane in ("A", "MID", "B") if counts.get(lane))


def _pushes(actors, times, frames, zones, lanes, freeze, rate):
    groups, previous = {}, {}
    for tick in times:
        if tick <= freeze or tick > freeze + 18 * rate:
            if tick <= freeze:
                previous = frames.get(tick, {})
            continue
        row = frames.get(tick, {})
        for pid in actors:
            place, before = row.get(pid), previous.get(pid)
            if place not in zones or before not in lanes or lanes[before] in _SPAWN or place == before:
                continue
            group = groups.setdefault(place, {"label": zones[place] + " Push", "zone": place,
                "players": [], "playerIds": [], "entries": [], "startTick": tick,
                "time": _clock(tick, freeze, rate), "moment": None})
            if tick - group["startTick"] > 2 * rate or pid in group["playerIds"]:
                continue
            group["players"].append(_name(actors[pid].get("label")) or "Unidentified player")
            group["playerIds"].append(pid)
            group["entries"].append({"playerId": pid, "tick": tick})
        previous = row
    return sorted(groups.values(), key=lambda row: (row["startTick"], row["zone"]))[:3]


def _ct_contact(contacts, freeze, end):
    contacts = _object(contacts)
    reasons = _object(contacts.get("coverageReason"))
    damage, damage_known = ((None, False) if reasons.get("damage") is not None else
                            _event(contacts, "damage", "firstDamage", freeze, end))
    kill, kill_known = ((None, False) if reasons.get("kill") is not None else
                        _event(contacts, "kill", "firstKill", freeze, end))
    first = min((t for t in (damage, kill) if t is not None), default=None)
    complete = damage_known and kill_known and not (damage is not None and kill is not None and kill < damage)
    return first, complete


def _ct_snapshot_target(freeze, end, rate, first):
    upper = freeze + 15 * rate
    tick = max(freeze + 8 * rate, min(upper, first - 2 * rate if first is not None else upper))
    return tick if tick < end else None


def ct_settle_tick(window, contacts):
    """Exact optional sample target; no nearest-tick snap or position query."""
    source = _object(window)
    freeze, end, rate = (source.get(k) for k in ("freezeEndTick", "roundEndTick", "tickRate"))
    if (not all(type(n) is int for n in (freeze, end, rate)) or not 0 <= freeze < end
            or rate not in {32, 64, 128} or end - freeze > 600 * rate):
        return None
    map_name = _name(source.get("mapName"))
    if map_name and not lane_table(map_name):
        return None
    first, _ = _ct_contact(contacts, freeze, end)
    return _ct_snapshot_target(freeze, end, rate, first)


def _mirage_spawn_to_a(pid, tick, times, frames, freeze, end, rate, step, first):
    # This evidence says the same player left spawn toward A. Do not infer
    # direction from a teammate, from a gap, or from a much later movement.
    deadline = min(tick + 3 * rate, freeze + 18 * rate, end - 1,
                   first - 1 if first is not None else end - 1)
    last, entered = tick, None
    for follow in times:
        if follow <= tick:
            continue
        if follow > deadline or follow - last > step:
            return None
        last = follow
        place = frames.get(follow, {}).get(pid)
        if entered is None:
            if place == "CTSpawn":
                continue
            if place not in _MIRAGE_CT_A_EXITS:
                return None
            entered = follow
        elif settled_bucket("de_mirage", place) != "A":
            return None
        if entered is not None and follow - entered >= rate // 2:
            return {"playerId":pid,"entryTick":entered,"confirmTick":follow}
    return None


def _ct(result, actors, times, frames, lanes, map_name, freeze, end, rate, step, contacts):
    first, contact_known = _ct_contact(contacts, freeze, end)
    tick = _ct_snapshot_target(freeze, end, rate, first)
    result["earlyAggression"] = pushes = _pushes(actors, times, frames, _PUSH.get(map_name, {}),
                                                 lane_table(map_name), freeze, rate)
    if tick is not None:
        row = frames.get(tick, {})
        rotation = []
        groups = {pid:settled_bucket(map_name, row.get(pid)) for pid in actors}
        if map_name == "de_mirage":
            if len(actors) == 5 and not all(row.get(pid) == "CTSpawn" for pid in actors):
                for pid in sorted(actors):
                    if row.get(pid) != "CTSpawn":
                        continue
                    traced = _mirage_spawn_to_a(pid, tick, times, frames, freeze, end, rate, step, first)
                    if traced:
                        groups[pid] = "A"
                        rotation.append(traced)
        contradiction = any(prior < tick and sample.get(pid) is _DEAD
                            for prior, sample in frames.items() for pid in actors)
        if len(groups) == 5 and all(groups.values()) and not contradiction:
            if first is not None and first <= tick:
                relation, context = "at_or_after_recorded_contact", "at or after recorded contact"
            elif contact_known and first is not None:
                relation, context = "before_first_contact", "before first recorded contact"
            elif contact_known:
                relation, context = "none_observed", "no opposing contact observed"
            else:
                relation, context = "unknown", "first-contact timing unverified"
            counts = Counter(groups.values())
            snapshot = {"tick":tick,"moment":None,"label":_count_label(counts),"laneCounts":dict(counts),
                        "method":"single-exact-ct-lanes-v2","contactRelation":relation,
                        "preContactVerified":relation in {"before_first_contact", "none_observed"},
                        "spawnRotationsToA":rotation}
            result["formationSnapshot"] = snapshot
            detail = "Five living CTs sampled at " + _clock(tick, freeze, rate) + " · " + context
            evidence = [_pin(tick,"formed",actors)]
            if rotation:
                detail += f" · {len(rotation)} CTSpawn → A by adjacent route samples"
                for actor in rotation:
                    evidence.extend((_pin(actor["entryTick"],"ct-spawn-a-entry",[actor["playerId"]],"A"),
                                     _pin(actor["confirmTick"],"ct-spawn-a-confirm",[actor["playerId"]],"A")))
            return _finish(result, snapshot["label"], detail, counts, tick, evidence)
    if pushes:
        item = pushes[0]
        name, tick = _PUSH[map_name][item["zone"]], item["startTick"]
        pids = item["playerIds"]
        plural = "CTs" if len(pids) != 1 else "CT"
        return _finish(result, "Early Aggression: " + name, f"{len(pids)} {plural} observed entering {name} · Starts " + item["time"],
                       {lanes[item["zone"]]:len(pids)}, tick, [], tempo="Aggressive")
    result["detail"] = ("No complete five-player CT lane snapshot at " + _clock(tick, freeze, rate) + "."
                        if tick is not None else "The round ended before the CT snapshot window.")
    return result


def _branch(trace, arrival, chains, rate):
    matches = []
    for lane, (display, approach, terminal, bridge) in chains.items():
        approach, terminal, bridge = (set(value.split()) for value in (approach, terminal, bridge))
        path = []
        for tick, native in reversed(trace):
            if arrival - tick > 12 * rate or native not in approach | terminal | bridge:
                break
            path.append((tick, native))
        path.reverse()
        if not path or (terminal and path[-1][1] not in terminal):
            continue
        first_terminal = next((t for t, place in path if place in terminal), arrival)
        dwell = [t for t, place in path if place in approach and t < first_terminal]
        if not dwell or dwell[-1] - dwell[0] < rate:
            continue
        if any(place not in approach for t, place in path if t <= dwell[-1]):
            continue  # no broken or re-entered dwell
        if arrival - dwell[-1] > (4 if terminal else 3) * rate:
            continue
        matches.append((lane, display, dwell[0]))
    return matches[0] if len(matches) == 1 else None


def _spread_window(actors, times, frames, lanes, freeze, rate, together):
    """Verify a long, sampled spread; do not imply a caller's planned default."""
    if len(actors) != 5 or together < freeze + 35 * rate:
        return None
    current, begin, verified = None, None, None
    for tick in times:
        if tick > together - 6 * rate:
            # Require uninterrupted usable rows from the spread to the contact.
            return verified if all(frames.get(t, {}).get(pid) is not None
                                   for t in times if verified and verified[1] <= t <= together
                                   for pid in actors) else None
        row = frames.get(tick, {})
        familiar = tuple(lanes.get(row.get(pid)) for pid in actors)
        if (len(set(familiar)) < 3 or any(not lane or lane in _SPAWN or lane.endswith("_SITE") for lane in familiar)
                or any(row.get(pid) in _SITE for pid in actors)):
            current, begin = None, None
            continue
        if familiar != current:
            current, begin = familiar, tick
        if tick - begin >= 20 * rate:
            verified = begin, tick
    return None


def _lane_observations(actors, times, frames, lanes, rate, cutoff):
    """Return only one-second observed runs, without counting isolated sightings."""
    by_lane, ongoing, anchor, here = defaultdict(set), {}, None, ()
    for tick in times:
        if tick > cutoff:
            break
        row = frames.get(tick,{})
        added = []
        for pid in actors:
            lane = lanes.get(row.get(pid))
            if not lane or lane in _SPAWN:
                ongoing.pop(pid,None)
                continue
            previous,start = ongoing.get(pid,(None,tick))
            if previous != lane:
                start = tick
            ongoing[pid] = lane,start
            if tick - start >= rate and pid not in by_lane[lane]:
                by_lane[lane].add(pid)
                added.append(pid)
        if added:
            anchor, here = tick, added
    return {lane:len(players) for lane,players in sorted(by_lane.items())}, anchor, here


def _t(result, actors, times, frames, lanes, map_name, freeze, end, rate, contacts, plant, plant_coverage):
    kill, _ = _event(contacts, "kill", "firstKill", freeze, end)
    plant_tick, plant_site = _plant(plant, freeze, end)
    plant_known = ((plant_coverage == "observed" and plant_tick is not None)
                   or (plant_coverage == "none_observed" and not plant))
    deadline = min(freeze + 25 * rate, (kill - 1 if kill is not None else end - 1),
                   (plant_tick - 1 if plant_tick is not None else end - 1))
    four = None
    for tick in times:
        if not freeze < tick <= deadline:
            continue
        row = frames.get(tick, {})
        here = [pid for pid in actors if lanes.get(row.get(pid)) == "MID"]
        if len(here) == 5:
            suffix = "" if plant_known else " · Opening phase not verified"
            label = "5 up Mid" if plant_known else "5 Ts observed in Mid"
            return _finish(result, label, "5 living Ts observed together in Mid · " + _clock(tick, freeze, rate) + suffix,
                           {"MID":5}, tick, [_pin(tick, "mid-census", here, "MID")],
                           confidence="observed" if plant_known else "partial")
        if len(here) == 4 and four is None:
            four = (tick, here, len(actors) == 5 and all(row.get(pid) is not None for pid in actors))
    if four:
        tick, here, full = four
        return _finish(result, "Heavy Mid", "4 living Ts observed together in Mid · " + _clock(tick, freeze, rate)
                       + (" · Full lineup sampled" if full else " · Fifth position unverified")
                       + ("" if plant_known else " · Opening phase not verified"),
                       {"MID":4}, tick, [_pin(tick, "mid-census", here, "MID")],
                       confidence="observed" if full and plant_known else "partial")

    kill_site = _site_kill(contacts, kill)
    cutoff = min(end - 1, plant_tick - 1 if plant_tick is not None else end - 1,
                 kill + 6 * rate if kill_site is not None else end - 1)
    trace = defaultdict(list)
    occupants, maximum = {}, {}
    flags = {}
    for tick in times:
        if tick > cutoff:
            break
        row = frames.get(tick, {})
        sites = defaultdict(dict)
        for pid in actors:
            native = row.get(pid)
            site = _SITE.get(native)
            if not isinstance(native, str):
                trace[pid].clear()
                occupants.pop(pid,None)
                continue
            if site:
                existing = occupants.get(pid)
                if not existing or existing[0] != site:
                    branch = _branch(trace[pid], tick, _APPROACH.get(map_name, {}).get(site, {}), rate)
                    existing = occupants[pid] = (site, tick, branch)
                sites[site][pid] = existing[1:]
            else:
                occupants.pop(pid, None)
            trace[pid].append((tick,native))
        for site, people in sites.items():
            if site not in maximum or len(people) > len(maximum[site][1]):
                maximum[site] = (tick, people)
            groups = defaultdict(list)
            for pid, (arrival, branch) in people.items():
                if branch and tick - arrival <= 6 * rate:
                    lane, display, start = branch
                    groups[(lane,display)].append((pid,arrival,start))
            main = sorted(groups.items(), key=lambda item: (-len(item[1]), item[0]))
            split = len(main) >= 2 and len(main[0][1]) >= 2 and len(main[1][1]) >= 2
            fast = bool(main and len(main[0][1]) >= 4 and tick <= freeze + 30 * rate)
            if split or fast:
                score = (split,sum(map(len,groups.values())))
                if site not in flags or score > flags[site][0]:
                    flags[site] = (score,tick,main)
    options = sorted(maximum, key=lambda s: (-len(maximum[s][1]), s))
    for site in options:
        if (not plant_known or len(actors) != 5 or site not in flags or (plant_site and plant_site != site) or
                (kill_site and kill_site != site) or any(s != site and len(maximum[s][1]) >= 2 for s in options)):
            continue
        (split,_), tick, groups = flags[site]
        tally = {lane:len(group) for (lane,_),group in groups}
        text = " / ".join(str(len(group)) + " " + display for (_,display),group in groups)
        membership = [pid for _, group in groups for pid, _, _ in group]
        proof = [_pin(tick, "site-convergence", membership)]
        for (lane,_), group in groups:
            for pid, arrival, start in group:
                proof.extend((_pin(start, "approach", [pid], lane), _pin(arrival, "site-arrival", [pid], lane)))
        if plant_site == site and plant_tick is not None:
            proof.append(_pin(plant_tick,"plant"))
        label = site + " Split" if split else "Fast A " + groups[0][0][1] if site == "A" else "Fast B hit"
        return _finish(result, label, text + " · Together at " + site + " by " + _clock(tick,freeze,rate),
                       tally, tick, proof, target=site, tempo=None if split else "Fast")
    for site in options:
        tick, people = maximum[site]
        if (not plant_known or len(people) < 4 or (plant_site and plant_site != site)
                or (kill_site and kill_site != site) or any(s != site and len(maximum[s][1]) >= 2 for s in options)
                or any(tick - arrival > 6 * rate for arrival, _ in people.values())):
            continue
        spread = _spread_window(actors,times,frames,lanes,freeze,rate,tick)
        if not spread:
            continue
        starts, ends = spread
        detail = "Five Ts sampled across at least 3 lanes for 20 s, then " + str(len(people))
        detail += " sampled together at " + site + " · " + _clock(tick,freeze,rate)
        return _finish(result, "Spread → late " + site, detail, {site + "_SITE":len(people)}, tick,
                       [_pin(starts,"spread-start",actors),_pin(ends,"spread-end",actors),_pin(tick,"site-convergence",people)],
                       tempo="Late",target=site)
    if plant_site and (not options or options[0] != plant_site):
        return _finish(result, "Plant at " + plant_site, "Recorded plant; converging route to site not verified",
                       {}, plant_tick, [_pin(plant_tick,"plant")], target=plant_site, confidence="partial")
    if options:
        site = options[0]
        tick, people = maximum[site]
        label = "Observed " + site + " positions"
        return _finish(result,label,f"{len(people)} living Ts sampled at {site} · " + _clock(tick,freeze,rate)
                       + " · Converging route not verified", {site + "_SITE":len(people)}, tick,
                       [_pin(tick,"site-census",people)], confidence="partial")
    counts, tick, players = _lane_observations(actors,times,frames,lanes,rate,cutoff)
    if counts:
        summary = " / ".join(str(n) + " " + lane.replace("_"," ").title() for lane,n in counts.items())
        return _finish(result,"Lane presence observed",summary + " · Players can appear in multiple lanes; no convergence verified",
                       counts,tick,[_pin(tick,"lane-observation",players)],confidence="partial")
    result["detail"] = "No sustained non-spawn lane observations."
    return result


def classify_round(*, side, roster, frames, routes, contacts, plant, window, retained_moments=None):
    """Classify exact physical samples; never expand compressed display routes."""
    del routes  # explicitly independent of the lossy browser display segments
    window = _object(window)
    map_name = _name(window.get("mapName"))
    result = _empty(side, "Tactical evidence unavailable for this side or map.")
    if side not in {"T","CT"} or not lane_table(map_name):
        return result
    freeze, end, rate, step = (window.get(k) for k in ("freezeEndTick","roundEndTick","tickRate","positionSampleStepTicks"))
    if (not all(type(v) is int for v in (freeze,end,rate,step)) or not 0 <= freeze < end
            or rate not in {32,64,128} or not rate // 4 <= step <= rate or end - freeze > 600 * rate):
        result["detail"] = "The native demo clock or route sampling cadence was not verified."
        return result
    actors, seen, duplicate = {}, set(), set()
    for item in map(_object,_rows(roster)):
        pid = _name(item.get("id"))
        if not pid:
            continue
        if pid in seen:
            duplicate.add(pid)
        seen.add(pid)
        if item.get("side") == side:
            actors[pid] = item
    if not 1 <= len(actors) <= 5 or duplicate.intersection(actors):
        result["detail"] = "The historical side roster was not verified."
        return result
    times = sorted(set(range(freeze,end,step)) | {end})
    lanes = lane_table(map_name)
    exact = times
    if side == "CT":
        target = ct_settle_tick(window, contacts)
        if target is not None and target not in times:
            exact = sorted([*times, target])
        # CT can recognize its additional audited labels without
        # reinterpreting the historical T approach names.
        lanes = lane_table(map_name, context="ct_settled")
    frames = _observations(frames,actors,exact,lanes)
    stop = min(end - 1, freeze + 18 * rate) if side == "CT" else end - 1
    result["routeCoverage"], result["dwellCoverage"] = _coverage(actors,times,frames,lanes,rate,freeze,stop,step)
    if side == "CT":
        result = _ct(result,actors,times,frames,lanes,map_name,freeze,end,rate,step,_object(contacts))
        result["evidence"].extend(_pin(entry["tick"], "ct-entry", [entry["playerId"]], lanes[group["zone"]])
                                  for group in result["earlyAggression"] for entry in group["entries"])
    else:
        result = _t(result,actors,times,frames,lanes,map_name,freeze,end,rate,_object(contacts),_object(plant),
                    _object(window.get("plantEvidenceCoverage")).get("status"))
    return bind_tactics(result,retained_moments) if retained_moments is not None else result
