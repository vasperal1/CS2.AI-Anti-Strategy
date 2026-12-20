"""Bounded evidence v2 facts. This module never opens a demo or applies tactics."""

from bisect import bisect_left, bisect_right
from math import isfinite

COMBAT = ("player_death", "player_hurt")
BOMB = ("bomb_planted", "bomb_dropped", "bomb_pickup", "bomb_defused", "bomb_exploded")
UTILITY = ("smokegrenade_detonate", "smokegrenade_expired", "flashbang_detonate", "player_blind",
           "hegrenade_detonate", "inferno_startburn", "molotov_detonate", "incgrenade_detonate")
NATIVE_STREAMS = (*COMBAT, *BOMB, *UTILITY)
TERMINALS = ("bomb_defused", "bomb_exploded")
MAX_STREAM_ROWS = 16000
MAX_CAPTURED_EVENTS = 18000
_SIDES = {2:"T",3:"CT","T":"T","CT":"CT"}
_COORDS = ("x","y","z")


def _number(value):
    return value if type(value) in (int,float) and isfinite(value) else None


def _int(value):
    measured=_number(value)
    if measured is not None and (type(measured) is int or measured.is_integer()) and abs(measured)<2**53:
        return int(measured)
    return None


def _tick(value):
    return value if type(value) is int and 0<=value<2**53 else None


def _text(value):
    return value if isinstance(value,str) and 0<len(value)<=512 and value.strip() else None


def _sid(value):
    text=str(value) if type(value) is int else value
    return (text if isinstance(text,str) and 0<len(text)<=20 and text.isascii() and text.isdecimal()
            and 0<int(text)<2**64 else None)


def _side(value):
    return _SIDES.get(value) if type(value) in (int,float,str) else None


def _truth(value):
    return value if type(value) is bool else None


def _world(row, prefix=""):
    keys=_COORDS if not prefix else tuple(f"{prefix}_{axis.upper()}" for axis in _COORDS)
    coords=[_number(row.get(k)) for k in keys]
    return dict(zip(_COORDS,coords)) if any(v is not None for v in coords) else None


def _actor(row, role):
    pid=_sid(row.get(role+"_steamid"))
    return {"steamId":pid,"side":_side(row.get(role+"_team_num")),
            "isAlive":_truth(row.get(role+"_is_alive")),
            "lastPlaceName":_text(row.get(role+"_last_place_name")) if pid else None,
            "world":_world(row,role) if pid else None,
            "positionSource":"native_event_actor" if pid and _world(row,role) else None}


def _event(name,ordinal,row):
    out={"tick":row["tick"],"sourceOrdinal":ordinal,
         "nativeEventId":_text(row.get("source_event_id")) or _text(row.get("event_id"))
                         or _int(row.get("source_event_id")) or _int(row.get("event_id")),
         "completedRounds":_int(row.get("total_rounds_played")),
         "isWarmup":_truth(row.get("is_warmup_period"))}
    if name in COMBAT:
        out.update(attacker=_actor(row,"attacker"),victim=_actor(row,"user"),
                   weapon=_text(row.get("weapon")),damageHealth=_int(row.get("dmg_health")),
                   damageArmor=_int(row.get("dmg_armor")),remainingHealth=_int(row.get("health")),
                   remainingArmor=_int(row.get("armor")))
        if name=="player_death":
            out.update(assister=_actor(row,"assister"),assistedFlash=_truth(row.get("assistedflash")),
                       headshot=_truth(row.get("headshot")))
    elif name in BOMB:
        # When native only reports actor X/Y/Z, don't imply C4 XYZ.
        out.update(actor=_actor(row,"user"),bombNativeRef=_int(row.get("c4")),
                   nativeSiteRef=_int(row.get("site")),entityId=_int(row.get("entindex")),
                   eventWorld=_world(row),positionSource="native_event_xyz" if _world(row) else None)
    else:
        out.update(thrower=_actor(row,"attacker" if name=="player_blind" else "user"),
                   entityId=_int(row.get("entityid")),effectWorld=_world(row),
                   positionSource="native_effect_xyz" if _world(row) else None)
        if name=="player_blind":
            out.update(victim=_actor(row,"user"),blindDurationSeconds=_number(row.get("blind_duration")))
    return out


def _valid_bounds(window):
    start=window.get("roundStartTick")
    freeze=window.get("freezeEndTick")
    end=window.get("roundEndTick")
    return all(_tick(t) is not None for t in (start,freeze,end)) and start<=freeze<end


def _packet(state, rows=(), reason=None):
    status=state or ("observed" if rows else "none_observed")
    return {"status":status,"rows":list(rows),"reason":reason}


class CapturedNativeEvents:
    """Index native stream ordinals once, then slice by real round clock."""
    def __init__(self, streams):
        self.tables={}
        self.remaining=MAX_CAPTURED_EVENTS
        for name in NATIVE_STREAMS:
            stream=streams.get(name)
            if not isinstance(stream,(list,tuple)):
                self.tables[name]=("unavailable",(),())
                continue
            if len(stream)>MAX_STREAM_ROWS:
                self.tables[name]=("limit_exceeded",(),())
                continue
            rows=[]
            malformed=False
            for ordinal,row in enumerate(stream):
                if not isinstance(row,dict) or _tick(row.get("tick")) is None:
                    malformed=True
                elif row.get("is_warmup_period") is not True:
                    rows.append((row["tick"],ordinal,row))
            rows.sort(key=lambda r:(r[0],r[1]))
            self.tables[name]=("partial" if malformed else None,[r[0] for r in rows],rows)

    def round(self, window):
        if not _valid_bounds(window):
            return {name:_packet("unavailable",reason="round_window_unverified") for name in NATIVE_STREAMS}
        start,end=window["roundStartTick"],window["roundEndTick"]
        result={}
        for name,(status,ticks,decoded) in self.tables.items():
            begin,finish=bisect_left(ticks,start),bisect_right(ticks,end)
            count=finish-begin
            if count>(1024 if name in COMBAT else 256) or count>self.remaining:
                result[name]=_packet("limit_exceeded",reason="native_event_budget")
                continue
            eligible=decoded[begin:finish]
            self.remaining-=count
            if any(row.get("is_warmup_period") is not False or row.get("is_match_started") is False
                   for _,_,row in eligible):
                status="partial"
            reason=("malformed_or_unverified_native_rows" if status=="partial" else
                    "native_stream_unavailable" if status=="unavailable" else
                    "native_stream_budget" if status=="limit_exceeded" else None)
            result[name]=_packet(status,[_event(name,ordinal,row) for _,ordinal,row in eligible],reason)
        return result


def bomb_terminal(events,window,plant):
    """Require one same-round terminal for the exact native placed C4."""
    unknown={"status":"unknown","tick":None,"kind":None}
    if not _valid_bounds(window) or not isinstance(plant,dict):
        return unknown
    freeze,end=window["freezeEndTick"],window["roundEndTick"]
    number=window.get("roundNumber")
    score=window.get("scoreEndTick",end)
    if type(number) is not int or type(score) is not int or not freeze<=score<=end:
        return unknown
    def verified(rows):
        found=[]
        if not isinstance(rows,(list,tuple)) or len(rows)>MAX_STREAM_ROWS:
            return None
        for row in rows:
            if not isinstance(row,dict) or _tick(row.get("tick")) is None:
                return None
            if freeze<=row["tick"]<=score and row.get("is_warmup_period") is not True:
                if (row.get("is_warmup_period") is not False or row.get("is_match_started") is False
                        or _int(row.get("total_rounds_played")) not in (
                            number-1,number if row["tick"]==score else number-1)):
                    return None
                found.append(row)
        return found

    source=verified(events.get("bomb_planted"))
    if not source or len(source)!=1 or source[0]["tick"]!=plant.get("tick"):
        return unknown
    bomb_id=_int(source[0].get("c4"))
    if not bomb_id:
        return unknown
    candidates=[]
    covered=[]
    for kind in TERMINALS:
        rows=events.get(kind)
        rows=verified(rows)
        covered.append(rows is not None)
        if rows is None:
            # Missing stream is not proof of absence. A *present* malformed
            # stream also prevents us choosing a conflicting terminal.
            if events.get(kind) is not None:
                return unknown
            continue
        candidates.extend((kind,row) for row in rows)
    if not candidates and all(covered):
        return {**unknown,"status":"none_observed"}
    if len(candidates)!=1:
        return unknown
    kind,row=candidates[0]
    site,placed_site=(_int(row.get("site")),_int(source[0].get("site")))
    if (row["tick"]<=plant["tick"] or _int(row.get("c4"))!=bomb_id
            or (site is not None and placed_site is not None and site!=placed_site)
            or _side(row.get("user_team_num")) not in (None,"CT" if kind=="bomb_defused" else "T")):
        return unknown
    return {"status":"observed","tick":row["tick"],"kind":kind}


def freeze_economy(rows,roster,tick):
    """Freeze equipment/weapon/utility facts; no buy labels or price inference."""
    expected={p["id"]:p["side"] for p in roster if isinstance(p,dict) and p.get("id") and p.get("side") in ("CT","T")}
    by_id={}
    for row in rows or ():
        if not isinstance(row,dict) or _tick(row.get("tick"))!=tick:
            continue
        pid=_sid(row.get("steamid"))
        if expected.get(pid)!=_side(row.get("team_num")) or pid not in expected:
            continue
        by_id[pid]=None if pid in by_id else row
    out=[]
    for pid,row in sorted(by_id.items()):
        if not row:
            continue
        numbers=row.get("inventory_as_ids")
        names=row.get("inventory")
        ids=[_int(v) for v in numbers] if isinstance(numbers,(list,tuple)) and len(numbers)<=64 else None
        weapons=[_text(v) for v in names] if isinstance(names,(list,tuple)) and len(names)<=64 else None
        value=_int(row.get("current_equip_value"))
        out.append({"steamId":pid,"side":expected[pid],"tick":tick,
                    "equipmentValue":value if value is not None and value>=0 else None,
                    "inventoryItemIds":ids if ids is not None and all(v and v>0 for v in ids) else None,
                    "inventoryNames":weapons if weapons is not None and None not in weapons else None,
                    "armorValue":_int(row.get("armor_value")),"hasHelmet":_truth(row.get("has_helmet")),
                    "hasDefuser":_truth(row.get("has_defuser")),"isAlive":_truth(row.get("is_alive"))})
    complete=(len(out)==len(expected)==10 and
              all(r["inventoryItemIds"] is not None and r["equipmentValue"] is not None for r in out))
    return {"status":"observed" if complete else "partial" if out else "unavailable",
            "sampleTick":tick,"source":"demoparser2.parse_ticks","players":out}


def build_round_native(context,report,freeze_rows,terminal):
    source=report["source"]
    streams=context.round(source)
    return {"schemaVersion":2,"tickClock":"demo",
            "window":{k:source[k] for k in ("roundStartTick","freezeEndTick","roundEndTick","tickRate")},
            "economy":freeze_economy(freeze_rows,report["roster"],source["freezeEndTick"]),
            "bomb":{**{k:streams[k] for k in BOMB},"terminal":terminal,
                    "plant":report.get("plant"),"plantCoverage":report.get("plantEvidenceCoverage")},
            "utility":{k:streams[k] for k in UTILITY},
            "combat":{k:streams[k] for k in COMBAT}}
