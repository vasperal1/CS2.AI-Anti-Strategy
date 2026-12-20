"""Shared deterministic Scout concepts. No demo decoder, database, or runtime I/O.

These helpers are additive: the 5.3.1 presentation and its existing rule
thresholds do not change. Use round_evidence_v2 to project a saved envelope.
"""

from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from math import isfinite

from .scout_core_trades import link_trades
from .scout_zones import approach_site, get_zone

__all__ = ("classify_buy", "find_commitment_tick", "get_zone", "link_trades", "round_evidence_v2")

_RIFLES = frozenset({7,8,9,10,11,13,16,38,39,60})
_LIGHT_PRIMARY = frozenset({17,19,23,24,26,33,34})  # SMGs only.
_OTHER_PRIMARY = frozenset({14,25,27,28,29,35,40})
_PISTOLS = frozenset({1,2,3,4,30,32,36,61,63,64})
_DEFAULT_PISTOLS = {"T":frozenset({4}),"CT":frozenset({32,61})}
_GRENADES = frozenset({43,44,45,46,47,48})
_OTHER_KIT = frozenset({31,49,41,42,59,500,503,505,506,507,508,509,512,514,515,
                        516,517,518,519,520,521,522,523,525,526})
_ALL_ITEMS = _RIFLES | _LIGHT_PRIMARY | _OTHER_PRIMARY | _PISTOLS | _GRENADES | _OTHER_KIT
_FULL_AVERAGE = {"T":3800,"CT":4200}
_SIDES = {2:"T",3:"CT","T":"T","CT":"CT"}


def _rows(value):
    return value if isinstance(value,(list,tuple)) else ()


def _int(value):
    if type(value) is int and 0<=value<2**53:
        return value
    if type(value) is float and isfinite(value) and 0<=value<2**53 and value.is_integer():
        return int(value)
    return None


def _tick(value):
    return value if type(value) is int and 0<=value<2**53 else None


def _id(value):
    return str(value) if ((type(value) is int and value>0)
                          or isinstance(value,str) and 0<len(value.strip())<=128 and value not in ("0","None")) else None


def _side(value):
    return _SIDES.get(value) if type(value) in (int,str) else None


def _kit(value, *, side):
    if not isinstance(value,Mapping):
        return _int(value),None
    if "side" in value and value["side"]!=side:
        return None,None
    ids=value.get("inventoryItemIds",value.get("inventory_as_ids"))
    ids=tuple(_int(n) for n in ids) if isinstance(ids,(tuple,list)) and 0<len(ids)<=64 else ()
    valid_ids=ids if ids and all(i in _ALL_ITEMS for i in ids) else None
    armor=_int(value.get("armorValue",value.get("armor_value")))
    return _int(value.get("equipmentValue",value.get("equipment_value"))), (
        (valid_ids,armor,value.get("hasDefuser",value.get("has_defuser"))) if valid_ids is not None else None)


def classify_buy(equip_values, round_number, side, *, coverage=None):
    """Classify exact freeze-end holdings, not an intent to spend or save.

    Accept a five-player value list, a player-ID mapping of values/kits, or
    native.economy from round_evidence_v2 (both sides), using only proved inputs.
    Higher-level scope can explicitly mark coverage partial/unknown; it cannot
    turn missing equipment into complete evidence. Missing totals stay null.
    """
    out={"tier":"unknown","team_value":None,"avg_value":None,"coverage":"unknown","rule_version":"buy-v1"}
    if type(round_number) is not int or not 1<=round_number<=24 or side not in ("T","CT"):
        return out
    pistol=round_number in (1,13)
    out["tier"]="pistol" if pistol else "unknown"
    malformed=False
    if isinstance(equip_values,Mapping) and "players" in equip_values:
        scope=equip_values
        if scope.get("status") not in ("observed","partial","complete"):
            return out
        raw=[p for p in _rows(scope["players"]) if isinstance(p,Mapping) and p.get("side")==side]
        identities=[_id(p.get("steamId",p.get("playerId"))) for p in raw]
        malformed=None in identities or len(set(identities))!=len(identities)
        # Global snapshot "partial" can describe the *other* side. Decide
        # this side from its exact verified five rows, not that aggregate.
        at=_tick(scope.get("sampleTick"))
        if at is None or any(_tick(p.get("tick",p.get("sampleTick")))!=at for p in raw):
            malformed=True
    elif isinstance(equip_values,Mapping):
        raw=list(equip_values.values())
    elif isinstance(equip_values,Sequence) and not isinstance(equip_values,(str,bytes,bytearray)):
        raw=list(equip_values)
        identities=[_id(p.get("steamId",p.get("playerId"))) for p in raw if isinstance(p,Mapping)
                    and ("steamId" in p or "playerId" in p)]
        malformed=None in identities or len(set(identities))!=len(identities)
    else:
        raw=[]
    values=[]; kits=[]
    for row in raw:
        value,kit=_kit(row,side=side)
        values.append(value)
        kits.append(kit)
    has_any=any(v is not None for v in values)
    if not (coverage is None or coverage is True or coverage in ("complete","observed")):
        out["coverage"]="partial" if (coverage=="partial" or coverage is False) and has_any else "unknown"
        return out
    if malformed or len(values)!=5 or any(v is None for v in values):
        out["coverage"]="partial" if has_any else "unknown"
        return out
    total=sum(values)
    average=total / 5
    out.update(team_value=total,avg_value=average,coverage="complete")
    if pistol:
        return out
    observed=[k for k in kits if k is not None]
    rifle_count=sum(bool(_RIFLES.intersection(k[0])) for k in observed)
    armored=sum(bool(_RIFLES.intersection(items)) and armor is not None and armor>0
                for items,armor,_ in observed)
    if armored>=4 or average>=_FULL_AVERAGE[side]:
        out["tier"]="full_buy"
    elif len(observed)==5 and 2<=rifle_count<=3 and all(
            _RIFLES.intersection(items) or (
                not _OTHER_PRIMARY.intersection(items) and (_LIGHT_PRIMARY|_PISTOLS).intersection(items))
            for items,_,_ in observed):
        out["tier"]="half_buy"
    elif average<1500 or (len(observed)==5 and all(
            len([i for i in items if i in _PISTOLS])==1 and bool(_DEFAULT_PISTOLS[side].intersection(items))
            and not (_RIFLES|_LIGHT_PRIMARY|_OTHER_PRIMARY|{31}).intersection(items)
            and armor==0 and defuser is not True for items,armor,defuser in observed
            ) and sum(sum(i in _GRENADES for i in items) for items,_,_ in observed)<=1):
        out["tier"]="eco"
    elif 1500<=average<=3200 and len(observed)==5 and any(
            (_RIFLES|_LIGHT_PRIMARY|_OTHER_PRIMARY|_GRENADES|(_PISTOLS-_DEFAULT_PISTOLS[side])).intersection(items)
            or (armor is not None and armor>0) or defuser is True for items,armor,defuser in observed):
        out["tier"]="force"
    return out


def round_evidence_v2(evidence, round_number):
    """Return the exact version-2 round recipe, without rebuilding its findings.

    Native groups/packed frames are already saved; return simple references for
    read-only consumers. No raw file path, parser, or data rewrite is involved.
    """
    if not isinstance(evidence,Mapping) or evidence.get("evidenceVersion")!=2 or type(round_number) is not int:
        return None
    try:
        report=evidence["report"]
        found=[r for r in _rows(report["rounds"]) if type(r.get("round")) is int and r["round"]==round_number]
        if len(found)!=1:
            return None
        row=found[0]
        source=row["source"]
        digest=report["demoSha256"]
        if (source["demoSha256"]!=digest or report["recording"]["sha256"]!=digest
                or row["id"]!=f"{digest}:r{round_number}" or source["tickClock"]!="demo"):
            return None
        recipe=evidence["inputs"]["rounds"][row["id"]]
        native=recipe["native"]
        if (native["schemaVersion"]!=2 or native["tickClock"]!="demo" or
                any(native["window"][k]!=source[k] for k in ("roundStartTick","freezeEndTick","roundEndTick","tickRate"))
                or report["mapKey"]!=source["mapName"]):
            return None
        return {"native":native,"frames":recipe.get("frames",[]),"moments":row["moments"],
                "roster":row["roster"],"round_number":round_number,"map_name":source["mapName"]}
    except (AttributeError,KeyError,TypeError):
        return None


def _frame_data(frame):
    """Normalized and persisted compact native frame shapes."""
    if isinstance(frame,Mapping):
        return _tick(frame.get("tick")),_rows(frame.get("players"))
    if isinstance(frame,(list,tuple)) and len(frame)==2:
        return _tick(frame[0]),_rows(frame[1])
    return None,()


def _actor_data(row, tick):
    if isinstance(row,Mapping):
        if "tick" in row and _tick(row["tick"])!=tick:
            return None,None,None,None
        return (_id(row.get("steamId",row.get("id"))),_side(row.get("side")),row.get("isAlive"),
                row.get("lastPlaceName",row.get("nativeCallout",row.get("last_place_name"))))
    if isinstance(row,(list,tuple)) and len(row) in (9,10) and row[1] is True and row[2] is True:
        return _id(row[0]),_side(row[3]),row[4],row[5]
    return None,None,None,None


def _moment_at(moments,tick):
    key=f"tick-{tick}"
    relevant=[m for m in _rows(moments) if isinstance(m,Mapping)
              and (m.get("id")==key or _tick(m.get("tick"))==tick)]
    return key if len(relevant)==1 and relevant[0].get("id")==key and _tick(relevant[0].get("tick"))==tick else None


def _site_at(map_name,raw):
    zone=get_zone(map_name,raw)
    return zone["macro_lane"] if zone["is_site"] is True and zone["macro_lane"] in ("A","B") else None


def _qualified_plant(bomb, freeze, end):
    if not isinstance(bomb,Mapping):
        return None
    plant,coverage=bomb.get("plant"),bomb.get("plantCoverage")
    if (not isinstance(plant,Mapping) or not isinstance(coverage,Mapping)
            or coverage.get("status")!="observed" or plant.get("site") not in ("A","B")):
        return None
    tick=_tick(plant.get("tick"))
    return (tick,plant["site"]) if tick is not None and freeze<tick<end else None


_LEGACY_CONTACT = object()


def find_commitment_tick(round_evidence, map_name, *, qualifying_contact_tick=_LEGACY_CONTACT):
    """Earliest exact T pack/contact, falling back to a verified in-round plant.

    Clean training exports supply the qualified first-contact tick (or None to
    disable contact-based timing). Historical replay callers keep legacy behavior."""
    def none(confidence="unknown"):
        return {"tick":None,"moment_id":None,"site":None,"basis":"none","confidence":confidence}
    if not isinstance(round_evidence,Mapping) or not isinstance(map_name,str) or (
            "map_name" in round_evidence and map_name!=round_evidence["map_name"]):
        return none()
    native=round_evidence.get("native")
    if not isinstance(native,Mapping) or native.get("schemaVersion")!=2 or native.get("tickClock")!="demo":
        return none()
    window=native.get("window")
    if not isinstance(window,Mapping):
        return none()
    freeze,end=(_tick(window.get(k)) for k in ("freezeEndTick","roundEndTick"))
    if freeze is None or end is None or freeze>=end:
        return none()
    plant=_qualified_plant(native.get("bomb"),freeze,end)
    def inside(t):
        return t is not None and freeze<t<end and (plant is None or t<=plant[0])
    roster=_rows(round_evidence.get("roster"))
    roster_rows=[(_id(r.get("id")),_side(r.get("side"))) for r in roster if isinstance(r,Mapping)]
    roster_counts=Counter(pid for pid,_ in roster_rows)
    roster_sides={pid:side for pid,side in roster_rows if pid and side and roster_counts[pid]==1}
    def scoped(pid,side):
        return bool(pid and side and (not roster or roster_sides.get(pid)==side))
    frames=defaultdict(list)
    for frame in _rows(round_evidence.get("frames")):
        t,actors=_frame_data(frame)
        if inside(t):
            frames[t].append(actors)
    occupancy={}
    candidates=defaultdict(lambda:defaultdict(set))
    usable=False
    for t,coincident in frames.items():
        if len(coincident)!=1:
            continue                   # No union of competing exact-tick snapshots.
        actors=[_actor_data(r,t) for r in coincident[0]]
        identities=Counter(p for p,_,_,_ in actors if p is not None)
        sides=Counter(approach_site(map_name,native_callout) for pid,side,alive,native_callout in actors
                      if scoped(pid,side) and side=="T" and alive is True and identities[pid]==1)
        counts={site:sides[site] for site in ("A","B")}
        occupancy[t]=counts
        usable|=bool(counts["A"] or counts["B"])
        for site,count in counts.items():
            if count>=3:
                candidates[t][site].add("pack_entry")
    combat=native.get("combat")
    if qualifying_contact_tick is not _LEGACY_CONTACT:
        from .training_native_contacts import gun_event_kind
    if isinstance(combat,Mapping):
        for name in ("player_hurt","player_death"):
            stream=combat.get(name)
            if not isinstance(stream,Mapping) or stream.get("status") not in ("observed","partial","none_observed"):
                continue
            for item in _rows(stream.get("rows")):
                if not isinstance(item,Mapping) or item.get("isWarmup") is not False:
                    continue
                t=_tick(item.get("tick"))
                if not inside(t) or (qualifying_contact_tick is not _LEGACY_CONTACT and t != qualifying_contact_tick):
                    continue
                roles=(item.get("attacker"),item.get("victim"))
                if not all(isinstance(a,Mapping) for a in roles):
                    continue
                a,b=roles
                sa,sb=(_side(role.get("side")) for role in roles)
                pa,pb=(_id(role.get("steamId")) for role in roles)
                if not scoped(pa,sa) or not scoped(pb,sb) or pa==pb or sa==sb:
                    continue
                if qualifying_contact_tick is not _LEGACY_CONTACT:
                    if not gun_event_kind(item,death=name=="player_death"):
                        continue
                elif name=="player_hurt" and not any(
                        (_int(item.get(k)) or 0)>0 for k in ("damageHealth","damageArmor")):
                    continue
                sites={site for role in roles if (site:=_site_at(map_name,role.get("lastPlaceName")))}
                for site in sites:
                    if occupancy.get(t,{}).get(site,0)>=2:
                        candidates[t][site].add("site_contact")
    for t,sites in sorted(candidates.items()):
        if len(sites)!=1:
            continue
        site,bases=next(iter(sites.items()))
        basis="pack_entry" if "pack_entry" in bases else "site_contact"
        return {"tick":t,"moment_id":_moment_at(round_evidence.get("moments"),t),
                "site":site,"basis":basis,"confidence":"observed"}
    if plant:
        t,site=plant
        return {"tick":t,"moment_id":_moment_at(round_evidence.get("moments"),t),
                "site":site,"basis":"plant","confidence":"observed"}
    return none("partial" if usable else "unknown")
