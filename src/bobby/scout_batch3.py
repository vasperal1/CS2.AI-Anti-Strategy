"""Batch 3. Verified early Mirage smoke facts, not intent, routes, or forecasts.

Event lowercase world XYZ is the smoke effect. Attached thrower coordinates,
in-game player callout names and radar pixels are never landing inputs.
"""
from dataclasses import dataclass
from math import isfinite
from numbers import Real
from re import fullmatch

from .scout_batch1 import _actors, _at, _dict, _list, _name
from .scout_tactics import _plant

RULESET = "bobby-scout-batch3-v1"
WINDOW_ZONE = "WINDOW"
SOURCE = "smokegrenade_detonate"
WORLD_SOURCE = "native_effect_xyz"
DEFAULT_WINDOW_SECONDS = 25
SPAWN_WINDOW_SECONDS = 12
_MAX_DTO = 12
_MAX_EVENT_ROWS = 64
_EPSILON = 1e-4  # strict boundaries never become votes


def _scalar(v):
    # The conservative world bound also guards overflow in Python's float conversion.
    return float(v) if isinstance(v,Real) and not isinstance(v,bool) and abs(v)<=1_000_000 and isfinite(v) else None


def _bounds(value):
    if type(value) is not tuple or len(value)!=6:
        return None
    xyz=tuple(map(_scalar,value))
    if None in xyz or any(xyz[i]>=xyz[i+1] for i in range(0,6,2)):
        return None
    return xyz


@dataclass(frozen=True, slots=True)
class WindowLandingProfile:
    """Trusted local artifact, not accepted from a demo or a browser packet.

    The reviewed interior certifies positives. The reviewed larger envelope
    contains every potentially Window landing whose scope is claimed; only a
    point strictly outside can establish absence. The buffer, overlaps, exact
    boundaries and other builds must remain unresolved. An audited production
    profile needs both named volume geometry and reviewed floor/Z bounds.
    """
    profile_id: str
    builds: tuple | frozenset
    interior: tuple
    envelope: tuple

    def __post_init__(self):
        inner, outer = _bounds(self.interior),_bounds(self.envelope)
        if (type(self.profile_id) is not str or not fullmatch(r"[A-Za-z0-9_.:-]{1,80}",self.profile_id)
                or type(self.builds) not in (tuple,frozenset) or not 1<=len(self.builds)<=24
                or any(type(v) is not str or not fullmatch(r"[0-9]{1,12}",v) for v in self.builds)
                or inner is None or outer is None
                or any(not outer[i]+_EPSILON < inner[i] or not inner[i+1] < outer[i+1]-_EPSILON
                       for i in range(0,6,2))):
            raise ValueError("An audited Mirage Window profile needs exact builds and nested XYZ bounds.")
        object.__setattr__(self,"interior",inner)
        object.__setattr__(self,"envelope",outer)
        object.__setattr__(self,"builds",frozenset(self.builds))

    def classify(self, point):
        xyz=tuple(_scalar(_dict(point).get(c)) for c in ("x","y","z"))
        if None in xyz:
            return "unresolved"
        if all(self.interior[2*i]+_EPSILON < p < self.interior[2*i+1]-_EPSILON for i,p in enumerate(xyz)):
            return "verified"
        if any(p<self.envelope[2*i]-_EPSILON or p>self.envelope[2*i+1]+_EPSILON for i,p in enumerate(xyz)):
            return "outside_profile"
        return "unresolved"


# Keep this empty until a build-matched named volume and competing floors have
# been independently audited. A minimap, one point cluster, or nearby nav-area
# centroid does not justify a Window label. Raw effects are useful in the interim.
_AUDITED_PROFILES = ()


def _profile_for(window, supplied):
    build = window.get("patchVersion")
    if type(build) is not str:
        return None
    allowed = (supplied,) if type(supplied) is WindowLandingProfile else _AUDITED_PROFILES
    options = [p for p in allowed if build in p.builds]
    return options[0] if len(options)==1 else None


def _outcome(plant, window, freeze, end):
    attestation = _dict(window.get("plantEvidenceCoverage"))
    if attestation.get("source") != "bomb_planted":
        return "unknown",None
    state = attestation.get("status")
    if state == "none_observed" and not plant:
        return "no_plant",None
    if state == "observed" and attestation.get("reason") is None:
        tick,site=_plant(plant,freeze,end)
        if tick is None or tick>=end:
            return "unknown",None  # a score-tied event does not certify a prior site outcome
        return site if site in {"A","B"} else "unknown",tick
    return "unknown",None


def _held_landings(landings, people, start, stop, profile):
    """Strict evidence rows: one retained reading per native event identity."""
    observed, claims, ids_by_ordinal, conflicts, poisoned_ordinals = {},{},{},set(),set()
    candidates=_list(landings)
    damaged = len(candidates)>_MAX_EVENT_ROWS
    for raw in candidates[:_MAX_EVENT_ROWS]:
        row=_dict(raw)
        tick=row.get("tick")
        actor, native_id, event_id = row.get("actorId"),row.get("sourceOrdinal"),row.get("id")
        known_id = type(event_id) is str and fullmatch(r"[A-Za-z0-9_.:-]{1,96}",event_id)
        known_ord = type(native_id) is int and native_id>=0
        xyz = {c:_scalar(_dict(row.get("world")).get(c)) for c in ("x","y","z")}
        signature=(tick,actor,row.get("side"),row.get("kind"),row.get("source"),row.get("coordinateSource"),
                   native_id,tuple(xyz.values()))
        if known_id:
            if event_id in claims and claims[event_id]!=signature:
                conflicts.add(event_id)
            claims.setdefault(event_id,signature)
        if known_ord:
            if native_id in ids_by_ordinal and ids_by_ordinal[native_id]!=(event_id,signature):
                poisoned_ordinals.add(native_id)
            ids_by_ordinal.setdefault(native_id,(event_id,signature))
        if type(tick) is not int:
            damaged=True
            continue
        if not start<=tick<=stop:
            continue
        sides = people.get(actor,{}) if isinstance(actor,str) else {}
        side=row.get("side")
        if (row.get("source")!=SOURCE or row.get("kind")!="smoke" or row.get("coordinateSource")!=WORLD_SOURCE
                or side not in ("CT","T") or sides.get("side")!=side or not known_id or not known_ord):
            damaged=True
            continue
        if None in xyz.values():
            damaged=True
            continue
        facts = {"id":event_id,"source":SOURCE,"sourceOrdinal":native_id,"kind":"smoke","tick":tick,"actorId":actor,
                 "side":side,"world":xyz,"coordinateSource":WORLD_SOURCE}
        # Deduplicate explicitly identical records, but any revision sharing
        # an event ID or native source ordinal invalidates that identity.
        if event_id in observed and observed[event_id]!=facts:
            conflicts.add(event_id)
        observed.setdefault(event_id,facts)
    conflicts.update(eid for eid,facts in observed.items() if facts["sourceOrdinal"] in poisoned_ordinals)
    damaged |= bool(conflicts)
    output=[]
    for eid,facts in sorted(observed.items(),key=lambda pair:(pair[1]["tick"],pair[1]["sourceOrdinal"],pair[0])):
        if eid in conflicts or facts["side"]!="T":
            continue
        status=profile.classify(facts["world"]) if profile else "unresolved"
        output.append({**facts,"zone":WINDOW_ZONE if status=="verified" else None,"zoneStatus":status,"moment":None})
    return output,damaged


def bind_batch3(fields,retained_moments):
    """Existing exact same-tick cursor only. Never project to a nearby replay frame."""
    retained=_dict(retained_moments)
    with_moment=lambda row:{**row,"moment":_at(row.get("tick"),retained)}
    return {**fields,"observedLandings":[with_moment(a) for a in fields["observedLandings"]],
            "tokens":[with_moment(t) for t in fields["tokens"]]}


def derive_batch3(*,side,roster,frames,landings,coverage,plant,window,tactics,retained_moments=None,
                  profile=None,window_seconds=DEFAULT_WINDOW_SECONDS):
    """Optional pure T Opening Utility observations over existing native rows.

    Complete smoke coverage means the exact selected opening window was read,
    not truncated by score/plant, and all held T landings are conclusively
    inside or outside this one reviewed zone. It says nothing about other
    grenade types, lineup origins, calls, or actual site commitments.
    """
    del frames  # never derive grenade coordinates from player frames
    info,plant,coverage,tactics=map(_dict,(window,plant,coverage,tactics))
    exact_window=type(window_seconds) is int and 1<=window_seconds<=DEFAULT_WINDOW_SECONDS
    seconds=window_seconds if exact_window else DEFAULT_WINDOW_SECONDS
    loadout=tactics.get("loadoutTier")
    result={"ruleset":RULESET,"eligible":False,"windowSeconds":seconds,
            "spawnWindowSeconds":min(seconds,SPAWN_WINDOW_SECONDS),"loadoutTier":_name(loadout) or "unknown",
            "landingProfile":None,"smokeCoverage":"unknown","coverageReason":"unsupported_scope","plantOutcome":"unknown",
            "tokens":[],"observedLandings":[],"observedLandingCount":0,"windowStartTick":None,"windowEndTick":None}
    freeze,end,rate=(info.get(k) for k in ("freezeEndTick","roundEndTick","tickRate"))
    rn=info.get("roundNumber")
    people=_actors(roster)
    t=[p for p in people.values() if p["side"]=="T"]
    teams={_name(p.get("team")) for p in t}
    if (not exact_window or side!="T" or len(people)!=10 or len(t)!=5 or len(teams)!=1 or "" in teams
            or (len(_list(roster))!=len(people)) or info.get("mapName")!="de_mirage" or info.get("roundPhase")!="regulation_buy"
            or type(rn) is not int or not 2<=rn<=24 or rn==13 or not all(type(v) is int for v in (freeze,end,rate))
            or not 0<=freeze<end or end-freeze>600*rate or rate not in {32,64,128}
            or type(info.get("scoreEndTick")) is not int or info["scoreEndTick"]!=end):
        return result
    scope_limit=freeze+seconds*rate
    outcome,plant_tick=_outcome(plant,info,freeze,end)
    stop=min(scope_limit,end-1,plant_tick-1 if plant_tick is not None else end-1)
    result.update(eligible=loadout in ("full","mixed"),plantOutcome=outcome,windowStartTick=freeze,windowEndTick=stop)
    reviewed=_profile_for(info,profile)
    events,invalid=_held_landings(landings,people,freeze,stop,reviewed)
    first=next((e for e in events if e["zone"]==WINDOW_ZONE),None)
    if first:
        result["tokens"]=[{"kind":"smoke","zone":WINDOW_ZONE,"tick":first["tick"],"moment":None,
                           "landingId":first["id"],"inSpawnWindow":first["tick"]<=freeze+result["spawnWindowSeconds"]*rate}]
    result["observedLandingCount"]=len(events)
    result["observedLandings"]=events[:_MAX_DTO]
    # Keep the supporting native receipt if an unusually long accepted stream
    # put the only reviewed token past the compact wire evidence allowance.
    if first and first not in result["observedLandings"]:
        result["observedLandings"][-1]=first
    if not reviewed:
        result["coverageReason"]="reviewed_window_geometry_unavailable"
    else:
        result["landingProfile"]=reviewed.profile_id
        observed_through = coverage.get("windowEndTick")
        covers = (coverage.get("source")==SOURCE and coverage.get("status")=="complete"
                  and coverage.get("reason") is None and coverage.get("windowStartTick")==freeze
                  and type(observed_through) is int and scope_limit<=observed_through<end)
        if stop<scope_limit:
            result.update(smokeCoverage="partial",coverageReason="opening_window_truncated")
        elif not covers or invalid:
            result.update(smokeCoverage="partial" if events or invalid or coverage.get("status")=="partial" else "unknown",
                          coverageReason="native_window_not_fully_verified")
        elif any(e["zoneStatus"]=="unresolved" for e in events):
            result.update(smokeCoverage="partial",coverageReason="unresolved_landing_geometry")
        else:
            result.update(smokeCoverage="observed",coverageReason=None)
    return bind_batch3(result,retained_moments) if retained_moments is not None else result
