"""Sparse, exact-tick replay annotations; no model, inferred timing, or new pins."""
from collections import Counter, defaultdict
from math import isfinite
import re

RULE = "bobby-replay-overlay-v1"
SMOKE, EXPIRE, FLASH, BLIND = ("smokegrenade_detonate", "smokegrenade_expired", "flashbang_detonate", "player_blind")
NATIVE_CAP = 16_000  # optional stream only; never grow the established wire/position budgets
ROUND_CAP = 512
SIDES = {2: "T", 3: "CT"}


def _int(v, cap=2**31 - 1):
    if type(v) is int and 0 <= v <= cap:
        return v
    if type(v) is float and isfinite(v) and 0 <= v <= cap and v.is_integer():
        return int(v)
    return None


def _steam(v):
    if type(v) is int and 0 < v < 2**64:
        return str(v)
    if isinstance(v, str) and 0 < len(v) <= 20 and v.isascii() and v.isdecimal() and not v.startswith("0") and int(v) < 2**64:
        return v
    return None


def _number(v, cap):
    return type(v) in (float, int) and abs(v) <= cap and isfinite(v)


def _xyz(row):
    coords = tuple(row.get(k) for k in "xyz")
    return coords if all(_number(v, 1_000_000) for v in coords) and any(coords) else None


def _belong(row, source, name):
    return (row.get("is_warmup_period") is False
            and _int(row.get("total_rounds_played"), 24) == source["roundNumber"] - 1
            and row.get("is_match_started", True) is True
            and row.get("demo_sha256", source["demoSha256"]) == source["demoSha256"]
            and row.get("match_epoch_tick", source["liveMatchStartTick"]) == source["liveMatchStartTick"]
            and row.get("tick_clock", "demo") == "demo"
            and row.get("event_name", name) == name)


def _rows(raw, start, end):
    if type(raw) is not list or len(raw) > NATIVE_CAP:
        return []
    rows = []
    for ordinal, row in enumerate(raw):
        if type(row) is not dict:
            continue
        tick = _int(row.get("tick"))
        if tick is not None and start <= tick < end:
            rows.append((ordinal, tick, row))
    return rows if len(rows) <= ROUND_CAP else []


def _unclocked(raw, s, name, field, normalize):
    """A row of uncertain time can disprove uniqueness, never prove presence."""
    if type(raw) is not list or len(raw)>NATIVE_CAP:
        return set()
    bad=set()
    for r in raw:
        if type(r) is not dict or _int(r.get("tick")) is not None:
            continue
        # Rows that affirmatively belong elsewhere cannot dispute this round.
        n=_int(r.get("total_rounds_played"), 2**31-1)
        if (r.get("is_warmup_period") is True or r.get("is_match_started") is False
                or n is not None and n != s["roundNumber"]-1
                or r.get("demo_sha256",s["demoSha256"])!=s["demoSha256"]
                or r.get("match_epoch_tick",s["liveMatchStartTick"])!=s["liveMatchStartTick"]
                or r.get("event_name",name)!=name):
            continue
        if (key:=normalize(r.get(field))) is not None:
            bad.add(key)
    return bad


def _snapshot_players(m, roster):
    people = m.get("players")
    if type(people) is not list:
        return {}
    counts = Counter(_steam(p.get("id")) for p in people if type(p) is dict)
    return {pid: p for p in people if type(p) is dict and (pid := _steam(p.get("id"))) and counts[pid] == 1
            and roster.get(pid) == p.get("side") and p.get("isAlive") is True
            and all(_number(p.get(k), 100) and p[k] >= 0 for k in ("x", "y"))}


def with_replay_overlays(report, streams, project):
    """Return new moment list; all earlier evidence/pins/actor rows remain untouched.

    Smoke is active only inside its recorded, unambiguous event pair; otherwise only
    show the detonation at its precise tick. Flash icons are instantaneous. A player
    timer is the last unambiguous linked native blind duration less elapsed demo time.
    """
    original = report.get("moments")
    s = report.get("source") or {}
    n,rate,freeze,end,epoch = (s.get(k) for k in ("roundNumber","tickRate","freezeEndTick","roundEndTick","liveMatchStartTick"))
    dg = s.get("demoSha256")
    if (type(original) is not list or not re.fullmatch(r"[0-9a-f]{64}", dg if type(dg) is str else "")
            or s.get("tickClock") != "demo" or s.get("parser") != "demoparser2"
            or type(rate) is not int or rate not in (64,128)
            or type(n) is not int or not 1 <= n <= 24 or n != report.get("round")
            or not all(type(v) is int and 0 <= v <= 2**31-1 for v in (epoch,freeze,end))
            or not epoch <= freeze < end or end-freeze > 600*rate
            or (s.get("scoreEndTick", end) != end)):
        return original
    members = report.get("roster")
    if type(members) is not list or not (1 <= len(members) <= 16):
        return original
    counts = Counter(_steam(p.get("id")) for p in members if type(p) is dict)
    roster = {pid:p["side"] for p in members if type(p) is dict and (pid := _steam(p.get("id"))) and counts[pid] == 1
              and p.get("side") in ("CT","T")}
    def actor(row, role="user"):
        pid = _steam(row.get(role+"_steamid"))
        side = SIDES.get(_int(row.get(role+"_team_num")))
        return (pid,side) if side and roster.get(pid) == side else (None,None)

    smoke_dets = _rows(streams.get(SMOKE), freeze, end)
    flash_dets = _rows(streams.get(FLASH), freeze, end)
    expires = defaultdict(list)
    for i,t,r in _rows(streams.get(EXPIRE), freeze, end):
        if (e := _int(r.get("entityid"), 65535)):
            expires[e].append((i,t,r))
    unknown_expiry = _unclocked(streams.get(EXPIRE), s, EXPIRE, "entityid", lambda v:_int(v,65535))
    unknown_smoke = _unclocked(streams.get(SMOKE), s, SMOKE, "entityid", lambda v:_int(v,65535))
    unknown_flash = _unclocked(streams.get(FLASH), s, FLASH, "entityid", lambda v:_int(v,65535))
    unknown_blind = _unclocked(streams.get(BLIND), s, BLIND, "user_steamid", _steam)
    smoke_entities = Counter(_int(r.get("entityid"),65535) for _,_,r in smoke_dets)
    flash_keys, effects, blinds = {}, [], defaultdict(list)
    for name, rows in ((SMOKE,smoke_dets),(FLASH,flash_dets)):
        # Even a malformed twin poisons that native tick/entity identity.
        keys = Counter((t,_int(r.get("entityid"),65535)) for _,t,r in rows)
        for i,t,r in rows:
            entity = _int(r.get("entityid"),65535)
            pid,side = actor(r)
            if not pid or not entity or keys[t,entity] != 1 or not _belong(r,s,name):
                continue
            rid = f"{name}:{i}"
            if name == FLASH and entity not in unknown_flash:
                flash_keys[t,entity,pid] = rid
            world = _xyz(r)
            if world is None:
                continue
            point = project(dict(zip("XYZ",world,strict=True)),s.get("mapName"),s.get("patchVersion"))
            if not point or not all(_number(point.get(k), 100) and point[k]>=0 for k in ("x","y")):
                continue
            expiry, expiry_ordinal = None, None
            if (name == SMOKE and entity not in unknown_expiry and entity not in unknown_smoke
                    and smoke_entities[entity] == 1 and len(expires.get(entity,())) == 1):
                ei,et,er = expires[entity][0]
                if t < et and actor(er)==(pid,side) and _belong(er,s,EXPIRE) and _xyz(er)==world:
                    expiry, expiry_ordinal=et, ei
            effects.append({"id":rid,"kind":"smoke" if name==SMOKE else "flash","source":name,
                            "sourceOrdinal":i,"entityId":entity,"throwerId":pid,"tick":t,"side":side,**point,"coordinateSource":"native_effect_xyz",
                            "expireTick":expiry,"expirySourceOrdinal":expiry_ordinal,"expirySource":EXPIRE if expiry is not None else None})
    # Keep ambiguous/newer records as stop marks: don't replay an old timer
    # through an unresolved reflash. No blind is inferred from proximity.
    raw_blinds=streams.get(BLIND)
    if type(raw_blinds) is list and len(raw_blinds)<=NATIVE_CAP:
        for i,t,r in _rows(raw_blinds, freeze, end):
            victim = _steam(r.get("user_steamid"))
            if not victim or victim not in roster or victim in unknown_blind:
                continue
            entity=_int(r.get("entityid"),65535)
            thrower,_=actor(r,"attacker")
            effect_id=flash_keys.get((t,entity,thrower))
            duration=r.get("blind_duration")
            good=(effect_id and actor(r)[0]==victim and _belong(r,s,BLIND)
                  and _number(duration,60) and duration>0)
            blinds[victim].append((t, (i,duration,effect_id) if good else None))
    if not effects and not blinds:
        return original
    result=[]
    emitted=0
    tick_count=Counter(m.get("tick") for m in original if type(m) is dict and type(m.get("tick")) is int)
    for m in original:
        t=m.get("tick") if type(m) is dict else None
        if type(t) is not int or tick_count[t]!=1 or m.get("id")!=f"tick-{t}" or not freeze<=t<end:
            result.append(m);continue
        current=[e for e in effects if e["tick"]==t or
                 e["expireTick"] is not None and e["tick"]<t<e["expireTick"]]
        timers=[]
        for victim in _snapshot_players(m,roster):
            prior=[(start,rec) for start,rec in blinds.get(victim,()) if start <= t]
            if not prior:
                continue
            start=max(start for start,_ in prior)
            latest=[rec for tick,rec in prior if tick==start]
            if len(latest)!=1 or latest[0] is None:
                continue
            i,duration,eid=latest[0]
            remain=duration-(t-start)/rate
            if remain>0:
                timers.append({"playerId":victim,"source":BLIND,"sourceOrdinal":i,"startTick":start,
                               "durationSeconds":duration,"remainingSeconds":remain,"effectId":eid})
        if not current and not timers:
            result.append(m);continue
        emitted+=len(current)+len(timers)
        if len(current)>64 or emitted>768:
            return original  # Never evict earlier evidence or emit a misleading partial frame.
        result.append({**m,"replayOverlay":{"ruleset":RULE,"tick":t,"roundNumber":n,"demoSha256":dg,
                                             "effects":current,"flashes":timers}})
    return result
