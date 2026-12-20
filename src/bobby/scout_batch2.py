"""Batch 2: sampled anchor/rotation/plant observations, never player intent.

Consumes bounded, existing native samples and event projections. A selected
opening contact or a positive-only trade packet cannot establish a negative.
"""
from collections import Counter, defaultdict
from math import hypot

from .scout_batch1 import _actors, _at, _dict, _frames, _list, _name, _xy
from .scout_tactics import _clock, _plant
from .scout_zones import get_zone, lane_table

RULESET = "bobby-scout-batch2-v1"
_SITE_CALL = {"BombsiteA":"A", "BombsiteB":"B"}
_TRADE_RULE = "bobby.trade.same_round.strictly_later.5s.v1"
_T_SIDE, _CT_SIDE = "T", "CT"


def _native(row):
    return _name(_dict(row).get("nativeCallout"))


def _is_alive(frame, pid):
    return _dict(frame.get(pid)).get("isAlive")


def _scope(roster):
    people = _actors(roster)
    return people, {side:{pid for pid,p in people.items() if p["side"]==side} for side in (_CT_SIDE,_T_SIDE)}


def _bucket(native, map_name):
    return get_zone(map_name,native,context="ct_settled")["macro_lane"]


def _macro(native, map_name):
    return lane_table(map_name).get(native) or _bucket(native,map_name)


def _samples(frames, grid, start, end):
    return sorted({t for t in frames if start <= t <= end} | {t for t in grid if start <= t <= end} | {start,end})


def _event_call(event, role, frames):
    # A native event callout and an actual same-tick actor row must not
    # disagree. Coordinate-only/nearest views are not event location proof.
    sampled = _native(frames.get(event["tick"],{}).get(event[role+"Id"]))
    event_native = _name(event.get(role+"NativeCallout") or event.get(role+"EventNativeCallout"))
    if sampled and event_native and sampled != event_native:
        return ""
    return event_native or sampled


def _stream(combat, contacts, field, people, freeze, end):
    selected = "firstDamage" if field == "damage" else "firstKill"
    rows = _list(combat.get(field))
    mode = _dict(combat.get("coverage")).get(field)
    bad = [t if type(t) is int else None for t in _list(_dict(combat.get("uncertainTicks")).get(field))]
    if len(rows) > (1024 if field == "damage" else 128):
        rows, mode, bad = (), "unavailable", [None]
    accepted = {}
    for event in map(_dict,rows):
        t, a, v = event.get("tick"),event.get("attackerId"),event.get("victimId")
        if type(t) is not int or not freeze <= t <= end:
            bad.append(None if type(t) is not int else t)
            continue
        if (not isinstance(a,str) or not isinstance(v,str) or a not in people or v not in people or a==v
                or people[a]["side"]==people[v]["side"]
                or event.get("attackerSide")!=people[a]["side"] or event.get("victimSide")!=people[v]["side"]):
            bad.append(t)
            continue
        key = (t,a,v)
        if key in accepted and field == "kill":
            bad.append(t)
        accepted.setdefault(key,event)
    # Preserve exact positive facts from the existing narrow summary if the
    # full optional projection was unavailable. This cannot prove absence.
    if mode != "complete" and _dict(contacts.get("coverage")).get(field) == "observed" and _dict(contacts.get("coverageReason")).get(field) is None:
        for e in map(_dict,_list(contacts.get(selected))):
            t,a,v = e.get("tick"),e.get("attackerId"),e.get("victimId")
            if (type(t) is int and freeze <= t <= end and isinstance(a,str) and isinstance(v,str)
                    and a in people and v in people and people[a]["side"]==e.get("attackerSide")
                    and people[v]["side"]==e.get("victimSide") and e.get("attackerSide")!=e.get("victimSide")
                    and e.get("kind")==field and e.get("tickClock")=="demo"
                    and e.get("source")==("player_hurt" if field=="damage" else "player_death")):
                accepted.setdefault((t,a,v),e)
    if field == "kill":
        by_victim = Counter(e["victimId"] for e in accepted.values())
        bad.extend(e["tick"] for e in accepted.values() if by_victim[e["victimId"]] > 1)
    return sorted(accepted.values(),key=lambda e:(e["tick"],e["attackerId"],e["victimId"])), mode=="complete", bad


def _clear(stream, start, end):
    return not any(v is None or start <= v <= end for v in stream[2])


def _covered(stream, start, end):
    return start <= end and stream[1] and _clear(stream,start,end)


def _trade(death, kills, packet, frames, people, freeze, end, rate, score_attested):
    start, killer, fallen = death["tick"],death["attackerId"],death["victimId"]
    stop = min(end,start+5*rate)
    if not _clear(kills,start,start):
        return None,None
    candidates = [e for e in kills[0] if start <= e["tick"] <= stop and e["victimId"]==killer
                  and e["attackerSide"]==death["victimSide"] and e["attackerId"]!=fallen]
    if any(e["tick"]==start for e in candidates) or len(candidates)>1:
        return None,None
    if candidates:
        response = candidates[0]
        actor,t = response["attackerId"],response["tick"]
        alive = response.get("attackerAliveAtEvent")
        if (alive is not False and (alive is True or _is_alive(frames.get(t,{}),actor) is True)
                and _clear(kills,start,t) and not any(e["victimId"]==actor and e["tick"]<=t for e in kills[0])):
            return False,t
    if (packet.get("rule")==_TRADE_RULE and packet.get("tickClock")=="demo"
            and packet.get("freezeEndTick")==freeze and packet.get("scoreEndTick")==end and packet.get("tickRate")==rate):
        matched = []
        for pair in map(_dict,_list(packet.get("evidence"))):
            i,r = (_dict(pair.get(k)) for k in ("initial","response"))
            ie,re = (_dict(item.get("receipt")) for item in (i,r))
            a,t = re.get("attackerId"),re.get("tick")
            if (ie.get("tick")==start==i.get("tick") and ie.get("attackerId")==killer and ie.get("victimId")==fallen
                    and isinstance(a,str) and a in people and a!=fallen and people[a]["side"]==death["victimSide"]
                    and re.get("attackerSide")==death["victimSide"] and re.get("victimSide")==death["attackerSide"]
                    and re.get("victimId")==killer and re.get("attackerAliveAtEvent") is True
                    and type(t) is int and start<t<=stop and r.get("tick")==t
                    and pair.get("elapsedTicks")==t-start and _clear(kills,start,t)):
                matched.append(t)
        if len(matched)==1 and (not candidates or candidates[0]["tick"]==matched[0]):
            return False,matched[0]
    if candidates or start+5*rate>end or not score_attested or not _covered(kills,start,stop):
        return None,None
    return (True,None) if start<end else (None,None)


def _solo(own, frames, grid, tactics, kills, packet, people, map_name, freeze, end, rate, score_attested):
    unknown = {"A":"unknown","B":"unknown"}
    snap = _dict(tactics.get("formationSnapshot"))
    tick = snap.get("tick")
    if (tactics.get("side")!="CT" or snap.get("method")!="single-exact-ct-lanes-v2"
            or tactics.get("confidence")!="observed" or tactics.get("anchorTick")!=tick
            or type(tick) is not int or not freeze<=tick<end or len(own)!=5):
        return "unknown",unknown,[]
    frame = frames.get(tick,{})
    if any(_is_alive(frame,pid) is not True for pid in own):
        return "unknown",unknown,[]
    groups = {pid:_bucket(_native(frame.get(pid)),map_name) for pid in own}
    rotated = set()
    for traced in map(_dict,_list(snap.get("spawnRotationsToA"))):
        pid = traced.get("playerId")
        if isinstance(pid,str) and pid in own and groups[pid]=="CT_SPAWN":
            groups[pid]="A"
            rotated.add(pid)
    if (any(g not in {"A","B","MID"} for g in groups.values()) or
            dict(Counter(groups.values()))!=snap.get("laneCounts")):
        return "unknown",unknown,[]
    visibility, results = {"A":"observed","B":"observed"},[]
    for site in ("A","B"):
        here = [pid for pid in own if groups[pid]==site]
        if len(here)!=1:
            continue
        pid = here[0]
        if pid in rotated:  # right site allocation, not physically a solo site occupant
            visibility[site]="unknown"
            continue
        deaths = [e for e in kills[0] if e["victimId"]==pid and e["tick"]>=tick]
        death = deaths[0] if len(deaths)==1 and deaths[0]["tick"]>tick and _clear(kills,tick,deaths[0]["tick"]) else None
        before = untraded = trade_tick = support_tick = None
        death_status = "unknown"
        if death:
            at = death["tick"]
            death_status = "observed"
            death_site = _bucket(_event_call(death,"victim",frames),map_name)
            if death_site and death_site!=site:
                before=False
            elif death_site==site:
                covered = True
                stayed = True
                for t in _samples(frames,grid,tick,at):
                    current = frames.get(t,{})
                    if t<at:
                        anchor = _dict(current.get(pid))
                        place = _bucket(_native(anchor),map_name)
                        covered &= anchor.get("isAlive") is True and place is not None
                        if place and place!=site:
                            stayed=False
                    other_group = [_bucket(_native(current.get(other)),map_name) for other in own
                                   if other!=pid and _is_alive(current,other) is True]
                    if site in other_group and t<at:
                        support_tick=t
                        before=False
                        break
                    # A sample showing two CTs at the death tick cannot order
                    # the second player's arrival against the kill.
                    covered &= (t<at or site not in other_group) and all(
                        _is_alive(current,other) is False or (_is_alive(current,other) is True
                        and _bucket(_native(current.get(other)),map_name) is not None)
                        for other in own if other!=pid)
                if before is None and stayed and covered and _covered(kills,tick,at):
                    before=True
            untraded,trade_tick = _trade(death,kills,packet,frames,people,freeze,end,rate,score_attested)
        elif not deaths and score_attested and _covered(kills,tick,end) and _is_alive(frames.get(end,{}),pid) is True:
            before,death_status = False,"none_observed"
        results.append({"site":site,"playerId":pid,"player":_name(people[pid].get("label")) or "Unidentified player",
                        "settleTick":tick,"settleMoment":None,"deathTick":death["tick"] if death else None,
                        "deathMoment":None,"deathCoverage":death_status,"diedBeforeSupport":before,
                        "supportTick":support_tick,"untraded":untraded,
                        "tradeCoverage":"observed" if untraded is not None else "unknown",
                        "tradeTick":trade_tick,"tradeMoment":None,"moment":None})
    return ("observed" if all(v=="observed" for v in visibility.values()) else "partial"),visibility,results


def _pressure(damage,kills,utility,frames,map_name,lower,upper,rate):
    triggers, contested, unlocated = [],set(),set()
    for stream in (damage,kills):
        for e in stream[0]:
            t=e["tick"]
            if not lower<=t<upper:
                continue
            buckets={_bucket(_event_call(e,role,frames),map_name) for role in ("attacker","victim")}
            sites=buckets & {"A","B"}
            if None in buckets and not sites:
                unlocated.add(t)
            if len(sites)>1:
                contested.add(t)
            elif sites:
                triggers.append((t,next(iter(sites)),"combat"))
    recent = defaultdict(list)
    seen = set()
    for e in sorted(map(_dict,_list(utility)[:128]),key=lambda v:v.get("tick") if type(v.get("tick")) is int else -1):
        native,t,uid = _name(e.get("nativeCallout")),e.get("tick"),_name(e.get("id"))
        site = _bucket(native,map_name)
        if (type(t) is not int or not lower-6*rate<=t<upper or site not in {"A","B"} or e.get("side")!="T"
                or e.get("locationSource")!="native_effect_callout" or not uid or uid in seen):
            continue
        entries=recent[site]
        if t>=lower and any(t-6*rate<=prior<=t for prior in entries):
            triggers.append((t,site,"utility"))
        entries.append(t)
        seen.add(uid)
    if not triggers:
        return None
    first=min(v[0] for v in triggers)
    at=[(site,kind) for t,site,kind in triggers if t==first]
    if any(t<=first for t in contested) or len({site for site,_ in at})!=1:
        return None
    site=at[0][0]
    return first,site,"combat" if any(v[1]=="combat" for v in at) else "utility",not any(t<=first for t in unlocated)


def _track_rotation(pid, tick, source, opposite, frames, grid, map_name, upper, rate):
    horizon=min(tick+15*rate,upper-1)
    expected=sorted({t for t in grid if tick<t<=horizon} | {t for t in frames if tick<t<=horizon})
    complete12 = tick+12*rate < upper
    clear_through = tick
    for t in expected:
        row=frames.get(t,{})
        alive=_is_alive(row,pid)
        g=_bucket(_native(row.get(pid)),map_name)
        if alive is True and (g == source or g in ("MID","CT_SPAWN",opposite)):
            clear_through=t
            if g!=source:
                return True,t,clear_through
        else:
            break  # unknown, death, or out-of-scope exit cannot prove a measured first transition
    if complete12 and clear_through>=tick+12*rate:
        return False,None,clear_through
    return None,None,clear_through


def _rotation(own,frames,grid,damage,kills,utility,people,map_name,freeze,end,rate,upper,score_attested):
    if upper is None or upper<=freeze+8*rate:
        return None
    acquired=_pressure(damage,kills,utility,frames,map_name,freeze+8*rate,upper,rate)
    if not acquired:
        return None
    tick,site,kind,locations_known=acquired
    if not (_clear(damage,freeze+8*rate,tick) and _clear(kills,freeze+8*rate,tick)):
        return None
    trigger_quality=("observed" if locations_known and _covered(damage,freeze+8*rate,tick)
                     and _covered(kills,freeze+8*rate,tick) else "partial")
    result={"triggerSite":site,"triggerKind":kind,"triggerTick":tick,"triggerMoment":None,
            "triggerCoverage":trigger_quality,"classification":"unknown","fastestLeaveSeconds":None,
            "fastestObservedLeaveSeconds":None,"timingCoverage":"unknown",
            "rotators":[],"positionCoverage":"unknown"}
    frame=frames.get(tick,{})
    if len(own)!=5 or any(_is_alive(frame,pid) is not False and
            (_is_alive(frame,pid) is not True or _bucket(_native(frame.get(pid)),map_name) is None) for pid in own):
        return result
    result["positionCoverage"]="observed"
    source="B" if site=="A" else "A"
    entrants=sorted(pid for pid in own if _is_alive(frame,pid) is True and
                   _bucket(_native(frame.get(pid)),map_name)==source)
    if not entrants:
        return result
    clear, exits = [],[]
    for pid in entrants:
        left, leave, thru=_track_rotation(pid,tick,source,site,frames,grid,map_name,upper,rate)
        row={"playerId":pid,"player":_name(people[pid].get("label")) or "Unidentified player",
             "leftSite":left,"leaveDelaySeconds":round((leave-tick)/rate,1) if leave is not None else None,
             "leaveTick":leave,"leaveMoment":None}
        result["rotators"].append(row)
        clear.append(thru)
        if leave is not None:
            exits.append(leave)
    fastest=min(exits,default=None)
    timing_known=fastest is not None and min(clear)>=fastest
    if fastest is not None:
        delay=round((fastest-tick)/rate,1)
        result.update(fastestObservedLeaveSeconds=delay,timingCoverage="observed" if timing_known else "partial")
        if timing_known:
            result["fastestLeaveSeconds"]=delay
    if timing_known and fastest-tick<=5*rate:
        result["classification"]="fast"
    elif timing_known and fastest-tick<=12*rate:
        result["classification"]="standard"
    elif (trigger_quality=="observed" and score_attested and tick+12*rate<upper and min(clear)>=tick+12*rate and
          _covered(damage,tick,tick+12*rate) and _covered(kills,tick,tick+12*rate)):
        result["classification"]="held"
        if fastest is None:
            result["timingCoverage"]="observed"
    return result


def _census(frame, people):
    if len(people)!=5 or any(_is_alive(frame,pid) is None for pid in people):
        return None
    return {pid for pid in people if _is_alive(frame,pid) is True}


def _posture_frame(tick, stop, rate, frames, t_side, alive_at_plant, map_name):
    # Check the exact +8.0 frame first. If it cannot establish posture,
    # take the earliest usable native frame in the remaining inclusive band.
    # A terminal event at the same tick already ends the posture window.
    for at in sorted(t for t in frames if tick + 8*rate <= t <= tick + 9*rate and t < stop):
        frame = frames[at]
        living = _census(frame,t_side)
        if not living or (alive_at_plant is not None and not living <= alive_at_plant):
            continue
        if any(_is_alive(before,pid) is False for sample_tick,before in frames.items()
               if sample_tick < at for pid in living):
            continue
        if all(_macro(_native(frame[pid]),map_name) for pid in living):
            return at,living
    return None,None


def _postplant(plant,site,tick,players,frames,grid,damage,kills,map_name,freeze,end,rate,score_attested,bomb_terminal):
    plant_frame=frames.get(tick,{})
    ct, t = (_census(plant_frame,players[s]) for s in ("CT","T"))
    planter=plant.get("planterId")
    contradictory_plant = t is not None and (not isinstance(planter,str) or planter not in t)
    terminal = _dict(bomb_terminal)
    terminal_tick = terminal.get("tick")
    stop = (terminal_tick if terminal.get("status")=="observed"
            and terminal.get("kind") in ("bomb_defused", "bomb_exploded")
            and type(terminal_tick) is int and tick < terminal_tick <= end else end)
    post,surviving_t = ((None,None) if contradictory_plant else
                         _posture_frame(tick,stop,rate,frames,players["T"],t,map_name))
    value={"site":site,"plantTick":tick,"plantMoment":None,
           "ctAliveAtPlant":len(ct) if ct is not None and not contradictory_plant else None,
           "tAliveAtPlant":len(t) if t is not None and not contradictory_plant else None,
           "ctDownPlayers":len(ct)<len(t) if ct is not None and t is not None and not contradictory_plant else None,
           "tPosture":"unknown","topOffSiteLanes":[],"onSiteCount":None,"offSiteCount":None,
           "postureTick":post,"postureMoment":None,
           "postureSeconds":(post-tick)/rate if post is not None else None,
           "postureTime":_clock(post,tick,rate) if post is not None else None,
           "ctDecision":"unknown","ctDecisionCoverage":"unknown",
           "ctDecisionBasis":None,"decisionTick":None,"decisionMoment":None,"postPlantCombat":"unknown"}
    if post is not None:
        post_frame=frames[post]
        on=sum(_SITE_CALL.get(_native(post_frame[p]))==site for p in surviving_t)
        off=len(surviving_t)-on
        lanes=Counter(_macro(_native(post_frame[p]),map_name) for p in surviving_t if _SITE_CALL.get(_native(post_frame[p]))!=site)
        value.update(tPosture="on_site" if on>off else "off_site" if off>on else "split",
                     onSiteCount=on,offSiteCount=off,postureTick=post,
                     topOffSiteLanes=[name for name,_ in sorted(lanes.items(),key=lambda item:(-item[1],item[0]))[:3]])
    combat=[e for stream in (damage,kills) for e in stream[0] if tick<e["tick"]<=end]
    clear=score_attested and all(_covered(stream,tick+1,end) for stream in (damage,kills))
    value["postPlantCombat"]="observed" if combat else "none_observed" if clear else "unknown"
    local = []
    for e in combat:
        places = {_SITE_CALL.get(_event_call(e,role,frames)) for role in ("attacker","victim")} - {None}
        actor_alive = e.get("attackerAliveAtEvent")
        posthumous = e["attackerSide"]=="CT" and (actor_alive is False or
            (actor_alive is not True and _is_alive(frames.get(e["tick"],{}),e["attackerId"]) is False))
        if ct != set() and not contradictory_plant and not posthumous and places=={site} and _clear(damage,e["tick"],e["tick"]) and _clear(kills,e["tick"],e["tick"]):
            local.append(e["tick"])
    if local:
        value.update(ctDecision="retake",ctDecisionCoverage="observed",
                     ctDecisionBasis="site_contact",decisionTick=min(local))
        return value
    if not ct or contradictory_plant:
        return value
    point=_dict(plant_frame.get(planter)) if isinstance(planter,str) and t and planter in t else {}
    plant_xy=_xy(point) if _SITE_CALL.get(_native(point))==site else None
    distance=lambda row: hypot(*[v-z for v,z in zip(_xy(row),plant_xy,strict=True)]) if plant_xy and _xy(row) is not None else None
    started={pid:distance(plant_frame[pid]) for pid in ct}
    distances={pid:[] if started[pid] is None else [started[pid]] for pid in ct}
    has_site={pid:_SITE_CALL.get(_native(plant_frame[pid]))==site for pid in ct}
    entries,approachers,dead=set(),set(),set()
    route_complete=all(_bucket(_native(plant_frame[pid]),map_name) is not None for pid in ct)
    required=(len(ct)+1)//2
    for at in _samples(frames,grid,tick+1,end):
        if at == tick+1 and at not in frames and at not in grid:
            continue
        row=frames.get(at,{})
        for pid in sorted(ct):
            actor=_dict(row.get(pid))
            alive=actor.get("isAlive")
            if alive is False:
                dead.add(pid)
                continue
            if alive is not True or pid in dead:
                route_complete=False
                continue
            native=_native(actor)
            route_complete &= _bucket(native,map_name) is not None
            here=_SITE_CALL.get(native)==site
            if here:
                if not has_site[pid] and at<end:
                    entries.add(pid)
                has_site[pid]=True
            d=distance(actor)
            distances[pid].append(d)
            if d is not None and started[pid] is not None and at<end and at<=tick+12*rate and started[pid]-d>=350:
                approachers.add(pid)
        if len(entries)>=required or len(approachers)>=required:
            value.update(ctDecision="retake",ctDecisionCoverage="observed",
                         ctDecisionBasis="site_entry" if len(entries)>=required else "distance_approach",decisionTick=at)
            return value
    surviving=_census(frames.get(end,{}),players["CT"])
    if clear and not combat and route_complete and surviving and surviving<=ct and not entries and not any(has_site.values()):
        def apart(pid):
            track=distances[pid]
            return (len(track)>1 and started[pid] is not None and all(d is not None for d in track)
                   and (all(d>=1600 for d in track) or (track[-1]>track[0] and min(track)>=track[0])))
        if all(apart(pid) for pid in surviving):
            value.update(ctDecision="save",ctDecisionCoverage="observed",ctDecisionBasis="disengagement",decisionTick=end)
    return value


def batch2_anchor_ticks(fields):
    """Exact event/sample candidates in importance order, not a parse request."""
    rotation=_dict(fields.get("rotationResponse"))
    post=_dict(fields.get("postPlant"))
    ticks=[post.get("plantTick"),rotation.get("triggerTick"),post.get("postureTick"),post.get("decisionTick")]
    ticks.extend(row.get("deathTick") for row in _list(fields.get("soloAnchors")))
    ticks.extend(row.get("leaveTick") for row in _list(rotation.get("rotators")))
    return tuple(dict.fromkeys(tick for tick in ticks if type(tick) is int))


def bind_batch2(fields,retained_moments):
    retained=_dict(retained_moments)
    at=lambda tick:_at(tick,retained)
    anchors=[]
    for a in fields["soloAnchors"]:
        anchors.append({**a,"settleMoment":at(a["settleTick"]),"deathMoment":at(a["deathTick"]),
                        "tradeMoment":at(a["tradeTick"]),"moment":at(a["deathTick"] if a["deathTick"] is not None else a["settleTick"])})
    post=fields["postPlant"]
    if post:
        post={**post,"plantMoment":at(post["plantTick"]),"decisionMoment":at(post["decisionTick"]),
              "postureMoment":at(post["postureTick"])}
    rotation=fields["rotationResponse"]
    if rotation:
        rotation={**rotation,"triggerMoment":at(rotation["triggerTick"]),
                  "rotators":[{**r,"leaveMoment":at(r["leaveTick"])} for r in rotation["rotators"]]}
    return {**fields,"soloAnchors":anchors,"postPlant":post,"rotationResponse":rotation}


def derive_batch2(*,side,roster,frames,routes,contacts,plant,utility,trade_evidence,tactics,window,combat,bomb_terminal=None,retained_moments=None):
    """Pure per-historical-side observations from native evidence already read."""
    del routes  # collapsed display segments cannot prove frame-by-frame coverage
    result={"ruleset":RULESET,"soloCoverage":"unknown","soloSiteCoverage":{"A":"unknown","B":"unknown"},
            "soloAnchors":[],"rotationResponse":None,"postPlant":None}
    window,contacts,plant,combat=map(_dict,(window,contacts,plant,combat))
    freeze,end,rate,step=(window.get(k) for k in ("freezeEndTick","roundEndTick","tickRate","positionSampleStepTicks"))
    map_name=_name(window.get("mapName"))
    if (side not in {"CT","T"} or not lane_table(map_name) or not all(type(v) is int for v in (freeze,end,rate,step))
            or not 0<=freeze<end or rate not in {32,64,128} or step not in {rate//4,rate} or end-freeze>600*rate
            or ("scoreEndTick" in window and window["scoreEndTick"]!=end)):
        return result
    score_attested=type(window.get("scoreEndTick")) is int and window["scoreEndTick"]==end
    people,player_sides=_scope(roster)
    index=_frames(frames,people,freeze,end)
    grid=sorted(set(range(freeze,end,step))|{end})
    damage,kills=(_stream(combat,contacts,key,people,freeze,end) for key in ("damage","kill"))
    plant_coverage=_dict(window.get("plantEvidenceCoverage")).get("status")
    plant_tick,plant_site=_plant(plant,freeze,end) if plant_coverage=="observed" else (None,None)
    if side=="CT":
        result["soloCoverage"],result["soloSiteCoverage"],result["soloAnchors"]=_solo(
            player_sides["CT"],index,grid,_dict(tactics),kills,_dict(trade_evidence),people,map_name,freeze,end,rate,score_attested)
        upper=plant_tick if plant_tick is not None else end if plant_coverage=="none_observed" and not plant else None
        result["rotationResponse"]=_rotation(player_sides["CT"],index,grid,damage,kills,utility,people,map_name,freeze,end,rate,upper,score_attested)
    if plant_site in {"A","B"} and type(plant_tick) is int and freeze<=plant_tick<end:
        result["postPlant"]=_postplant(plant,plant_site,plant_tick,player_sides,index,grid,damage,kills,map_name,freeze,end,rate,score_attested,bomb_terminal)
    return bind_batch2(result,retained_moments) if retained_moments is not None else result
