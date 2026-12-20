"""Tactical Studio: exact cached replay annotations and local training exports."""

from collections import Counter, OrderedDict, defaultdict
from collections.abc import Mapping
from math import isfinite
import re
import unicodedata

from .scout_core import classify_buy, find_commitment_tick, get_zone, round_evidence_v2
from .scout_saved_rules import join_report
from .scout_matchups import SavedTeamNames, saved_team_names
from .scout_studio_codebook import (STUDIO_CODEBOOK, add_exported_custom_tags, new_codebook, tags_for,
                                    canonical_annotation_tags, canonical_tag)
from .scout_studio_evidence import evidence_flags
from .training_native_contacts import derive_contacts
from .training_pack_revision import compact_player_states,project_pack
from .scout_zones import has_zone_timings
from .scout_storage import (LibraryError, STUDIO_BEATS, STUDIO_DEFAULT_VISIBILITY_SEC, STUDIO_EXCLUSIONS,
                            STUDIO_MAX_CUSTOM_TAGS, STUDIO_MAX_NOTE, STUDIO_STROKE_TOOLS, studio_custom_text)

STUDIO_ROUTES = frozenset({"studio-catalog","studio-open","studio-list","studio-save","studio-delete",
                           "studio-export","studio-verdict-save","studio-codebook","studio-sprint"})
STUDIO_MAX_BODY = 128 * 1024
MAX_CATALOG = 160
MAX_LIST = 200
MAX_EXPORT_ROUNDS = 128
MAX_EXPORT_ANNOTATIONS = 1000
MAX_EXPORT_POINTS = 100_000
MAX_PINNED_PLAYERS = 10
MAX_PLAYER_REQUESTS = 32
_PLAYER_REFERENCE = re.compile(r"(?<![\w-])(?:Player-|P)(?:10|[1-9])(?![\w-])",re.IGNORECASE)
T_LABELS = tags_for("t")
CT_LABELS = tags_for("ct")
_POST_PLANT_LABELS = tags_for("post_plant")
_POST_PLANT_BEATS = ("post_plant","retake")
_MAX_SPRINT_META = 1024
_LABELS = {"T":T_LABELS,"CT":CT_LABELS,"BOTH":T_LABELS|CT_LABELS}
_HASH = re.compile(r"[0-9a-f]{64}\Z")
_COVERAGE = re.compile(r"(pistols|regulation)(?::overlay:[0-9a-f]{64})?\Z")
_PLAYER = re.compile(r"[A-Za-z0-9_.:-]{1,128}\Z")
_MAPS = frozenset({"de_mirage","de_ancient","de_dust2","de_anubis","de_cache"})
_SIDES = {2:"T",3:"CT"}

# Apply to free text only. Structured export has a positive field whitelist.
_ID_TEXT = re.compile(
    r"[a-f0-9]{64,}|(?<!\d)\d{15,20}(?!\d)|"
    r"(?<![\w])(?:STEAM_[0-5]:[01]:\d+|\[U:1:\d+\])|"
    r"\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b", re.IGNORECASE)
_PATH_TEXT = re.compile(
    r'https?://[^\s<>"\x27]+|["\x27][^"\x27\r\n]*(?:[A-Za-z]:[\\/]|[\\/][^"\x27\r\n]*[\\/])[^"\x27\r\n]*["\x27]|'
    r'(?<!\w)(?:[A-Za-z]:[\\/]|\\\\|~[\\/]|(?<![\w/])/)[^\r\n,;!<>|]+|'
    r'(?<!\w)(?:[\w.~-]{2,}[\\/])+[\w.~-]+|'
    r'(?<!\w)[\w.~-]+\.(?:dem(?:\.zst)?|sqlite3?|zip)(?!\w)', re.IGNORECASE)


def _obj(value):
    return value if isinstance(value,Mapping) else {}


def _rows(value):
    return value if isinstance(value,(list,tuple)) else ()


def _integer(value, low=0, high=2**53-1):
    return type(value) is int and low<=value<=high


def _round_number(value):
    return _integer(value,1,24)


def _hash(value):
    return isinstance(value,str) and _HASH.fullmatch(value) is not None


def _coverage(value):
    return isinstance(value,str) and _COVERAGE.fullmatch(value) is not None


def _annotation_labels(side,beat):
    normal=_LABELS.get(side,())
    return normal|_POST_PLANT_LABELS if normal and beat in _POST_PLANT_BEATS else normal


def _studio_note(note):
    return note is None or (isinstance(note,str) and len(note)<=STUDIO_MAX_NOTE
                            and all(unicodedata.category(c) not in ("Cc","Cs","Zl","Zp") for c in note))


def _structured_annotation(args):
    beat=args.get("beat")
    exclusions=args.get("exclusions",[])
    custom=args.get("custom_tags",[])
    if (beat is not None and (type(beat) is not str or beat not in STUDIO_BEATS)
            or not isinstance(exclusions,list) or len(exclusions)>len(STUDIO_EXCLUSIONS)
            or any(type(k) is not str or k not in STUDIO_EXCLUSIONS for k in exclusions)
            or len(set(exclusions))!=len(exclusions)
            or not isinstance(custom,list) or len(custom)>STUDIO_MAX_CUSTOM_TAGS):
        raise ValueError
    normalized=[studio_custom_text(tag) for tag in custom]
    if len({tag.casefold() for tag in normalized})!=len(normalized):
        raise ValueError


def validate_studio_request(action, args):
    """Exact local JSON shapes. No filename, map override, paths, or arbitrary IDs."""
    if type(args) is not dict:
        raise ValueError
    keys=set(args)
    base={"demo_hash","coverage_key"}
    if action in ("studio-catalog","studio-codebook"):
        if keys:
            raise ValueError
    elif action=="studio-sprint":
        if keys not in (set(),{"demo_hash","round_number"}):
            raise ValueError
    elif action=="studio-open":
        if keys!=base:
            raise ValueError
    elif action=="studio-list":
        if keys not in ({"demo_hash"},{"demo_hash","round_number"}):
            raise ValueError
    elif action=="studio-delete":
        if keys!={"id"}:
            raise ValueError
    elif action=="studio-export":
        scope=args.get("scope")
        if scope not in ("all","demo"):
            raise ValueError
        required={"scope","demo_hash"} if scope=="demo" else {"scope"}
        if (required-keys or keys-required-{"omit_notes","save_to_folder"}
                or type(args.get("omit_notes",False)) is not bool or type(args.get("save_to_folder",False)) is not bool):
            raise ValueError
    elif action=="studio-verdict-save":
        required=base|{"round_number","side","primary_tactic"}
        if required-keys or keys-required-{"summary_note"}:
            raise ValueError
        side=args["side"]
        if type(side) is not str or side not in _LABELS or not _studio_note(args.get("summary_note")):
            raise ValueError
        tactic=canonical_tag(studio_custom_text(args["primary_tactic"]))
        if tactic in STUDIO_CODEBOOK and tactic not in _LABELS[side]:
            raise ValueError
    elif action=="studio-save":
        required=base|{"round_number","tick","side","labels"}
        if required-keys or keys-required-{"id","player_id","players","note","strokes","visibility_radius_sec",
                                          "beat","exclusions","custom_tags"}:
            raise ValueError
        side=args["side"]
        labels=args["labels"]
        if (type(side) is not str or side not in _LABELS or not isinstance(labels,list)
                or len(labels)>24 or any(type(k) is not str or k not in _annotation_labels(side,args.get("beat")) for k in labels)
                or len(set(labels))!=len(labels)):
            raise ValueError
        _requested_player_ids(args)
        note=args.get("note")
        if not _studio_note(note):
            raise ValueError
        _structured_annotation(args)
        if not _integer(args.get("visibility_radius_sec",STUDIO_DEFAULT_VISIBILITY_SEC),0,15):
            raise ValueError
        if not isinstance(args.get("strokes",[]),list) or not (labels or args.get("strokes")
                or args.get("exclusions") or args.get("custom_tags") or (note and note.strip())):
            raise ValueError
    else:
        raise ValueError
    for key, check in (("demo_hash",_hash),("coverage_key",_coverage),("round_number",_round_number),
                       ("id",lambda v:_integer(v,1)),("tick",_integer)):
        if key in args and not check(args[key]):
            raise ValueError


def _valid_player_name(value):
    return (isinstance(value,str) and len(value)<=128 and all(
        unicodedata.category(c) not in ("Cc","Cs","Zl","Zp") for c in value))


def _requested_player_ids(args):
    # An explicit array (including []) wins over the old single-player field.
    legacy=args.get("player_id")
    if legacy is not None and not _hashable_id(legacy):
        raise ValueError
    if "players" not in args:
        return [legacy] if legacy is not None else []
    entries=args["players"]
    if not isinstance(entries,list) or len(entries)>MAX_PLAYER_REQUESTS:
        raise ValueError
    ids={}
    for item in entries:
        if (type(item) is not dict or set(item)-{"player_id","player_name"}
                or not _hashable_id(item.get("player_id"))
                or (item.get("player_name") is not None and not _valid_player_name(item["player_name"]))):
            raise ValueError
        ids[item["player_id"]]=None
        if len(ids)>MAX_PINNED_PLAYERS:
            raise ValueError
    return list(ids)


def _canonical_players(args, roster):
    by_id=defaultdict(list)
    for actor in _rows(roster):
        if isinstance(actor,Mapping) and _hashable_id(actor.get("id")):
            by_id[actor["id"]].append(actor)
    result=[]
    for pid in _requested_player_ids(args):
        matches=by_id.get(pid,())
        if (len(matches)!=1 or matches[0].get("side") not in ("T","CT")
                or args["side"] not in ("BOTH",matches[0]["side"])):
            raise LibraryError("Select recorded players on the annotation’s side.")
        name=matches[0].get("label")
        result.append({"player_id":pid,"player_name":name if _valid_player_name(name) and name.strip() else None})
    return result


def _pinned_players(annotation):
    # The v4 storage DTO already projects the v3 singular row. This fallback
    # also tolerates older in-memory callers of the cache-only export facade.
    entries=annotation.get("players")
    if entries is None:
        entries=[dict(player_id=annotation.get("player_id"),player_name=annotation.get("player_name"))]
    players={}
    for item in _rows(entries):
        pin=_obj(item)
        pid=pin.get("player_id")
        if _hashable_id(pid) and pid not in players and len(players)<MAX_PINNED_PLAYERS:
            players[pid]=pin.get("player_name")
    return players.items()


def _mode(coverage):
    return coverage.partition(":")[0] if _coverage(coverage) else None


def _safe_catalog_name(value):
    return value if (isinstance(value,str) and 0<len(value)<=255
                     and not any(c in value for c in ("/","\\",":","\0"))) else None


def _round_for(source, number):
    try:
        return round_evidence_v2(source["evidence"],number)
    except (ValueError,TypeError,AttributeError,KeyError):
        return None


def _retained(round_data,tick):
    key=f"tick-{tick}"
    matches=[m for m in _rows(round_data.get("moments"))
             if isinstance(m,Mapping) and (m.get("tick")==tick or m.get("id")==key)]
    return (len(matches)==1 and matches[0].get("id")==key
            and type(matches[0].get("tick")) is int and matches[0]["tick"]==tick)


def round_player_numbers(roster):
    """CT 1–5 and T 6–10 in attested round roster order, not match order."""
    rows=[row for row in _rows(roster) if isinstance(row,Mapping)]
    duplicates=Counter(row["id"] for row in rows if _hashable_id(row.get("id")))
    out={}
    for side,first in (("CT",1),("T",6)):
        slots=[row for row in rows if row.get("side")==side]
        if len(slots)>5:
            continue
        for number,row in enumerate(slots,first):
            pid=row.get("id")
            if _hashable_id(pid) and duplicates[pid]==1:
                out[pid]=number
    return out


def number_replay_players(report):
    """Project the same numbering onto a replay response, never into saved evidence."""
    rounds=report.get("rounds") if isinstance(report,dict) else None
    if not isinstance(rounds,list):
        return report
    out=[]
    changed=False
    for row in rounds:
        numbers=round_player_numbers(row.get("roster")) if isinstance(row,dict) else {}
        if numbers or isinstance(row,dict) and "playerNumbers" in row:
            updated={k:v for k,v in row.items() if k!="playerNumbers"}
            if numbers:
                updated["playerNumbers"]=numbers
            out.append(updated)
            changed=True
        else:
            out.append(row)
    return {**report,"rounds":out} if changed else report


def label_replay_recording(report):
    """Response-only picker metadata. A cached report is never modified."""
    if not isinstance(report,dict):
        return report
    recording=_obj(report.get("recording"))
    digest=report.get("demoSha256")
    if not recording or not _hash(digest):
        return report
    return {**report,"recording":{**recording,"team_names":list(saved_team_names(report,digest))}}


def _aliases_for(notes,replacements):
    if not notes:
        return None
    # Paths take precedence over labels in their contents. Match known names
    # in one pass, but leave literal HUD references intact even if a raw name
    # is the same as (or a substring of) the reference.
    text=_PATH_TEXT.sub("[path]",notes)
    names={k.casefold():v for k,v in replacements.items() if isinstance(k,str) and k.strip() and len(k)<=512}
    if names:
        refs=[m.span() for m in _PLAYER_REFERENCE.finditer(text)]
        choices=sorted(names,key=lambda x:(-len(x),x))
        pattern=re.compile(r"(?<!\w)(?:"+"|".join(map(re.escape,choices))+r")(?!\w)",re.IGNORECASE)
        def replace(match):
            if any(start<=match.start() and match.end()<=end for start,end in refs):
                return match.group(0)
            return names.get(match.group(0).casefold(),"[name]")
        text=pattern.sub(replace,text)
    text=_ID_TEXT.sub("[id]",text)
    return _PATH_TEXT.sub("[path]",text)


class _Aliases:
    def __init__(self):
        self.demos={}
        self.teams={}

    @staticmethod
    def _alias(table,key,prefix):
        if key not in table:
            table[key]=f"{prefix}-{len(table)+1}"
        return table[key]

    def demo(self,key):
        return self._alias(self.demos,key,"Demo")

    def team(self,key):
        return self._alias(self.teams,key,"Team") if isinstance(key,str) and key else None


class _RoundAliases:
    def __init__(self,roster):
        self.numbers=round_player_numbers(roster)

    def player(self,key):
        number=self.numbers.get(key) if _hashable_id(key) else None
        return f"Player-{number}" if number is not None else None

    def anonymous_roster(self):
        return [{"player":f"Player-{number}","number":number,"side":"CT" if number<=5 else "T"}
                for number in sorted(self.numbers.values())]


def _conflicting_aliases(rosters):
    # Normal Pistol/Regulation modes have the same canonical extractor order.
    # Reject an anomalous legacy overlap rather than attach a wrong label to
    # a real note that refers to a different "Player-N" in another coverage.
    players={}
    numbers={}
    for roster in rosters:
        for pid,number in round_player_numbers(roster).items():
            if pid in players and players[pid]!=number or number in numbers and numbers[number]!=pid:
                return True
            players[pid]=number
            numbers[number]=pid
    return False


def _hashable_id(value):
    return isinstance(value,str) and _PLAYER.fullmatch(value) is not None


def _keep_name(names,name,alias):
    if isinstance(name,str) and 0<len(name.strip())<=512 and alias:
        key=name.casefold()
        names[key]=alias if key not in names or names[key]==alias else "[name]"


def _global_redactions(sources,aliases):
    names={}
    for source in sources:
        report=_obj(_obj(source.get("evidence")).get("report"))
        for leaf in (source.get("filename"),report.get("sourceName")):
            if _safe_catalog_name(leaf):
                _keep_name(names,leaf,"[demo file]")
        for row in _rows(report.get("rounds")):
            for player in _rows(_obj(row).get("roster")):
                actor=_obj(player)
                _keep_name(names,actor.get("label"),"[name]")
                _keep_name(names,actor.get("id"),"[id]")
                _keep_name(names,actor.get("team"),aliases.team(actor.get("team")))
            for view in _rows(_obj(row).get("teamOptions")):
                label=_obj(view).get("team")
                _keep_name(names,label,aliases.team(label))
    return names


def _round_redactions(roster,aliases):
    names={}
    for player in _rows(roster):
        actor=_obj(player)
        pid=actor.get("id")
        alias=aliases.player(pid)
        _keep_name(names,actor.get("label"),alias or "[name]")
        _keep_name(names,pid,alias or "[id]")
    return names


def _round_source_row(source,number):
    report=_obj(_obj(source.get("evidence")).get("report"))
    choices=[r for r in _rows(report.get("rounds")) if isinstance(r,Mapping) and r.get("round")==number]
    return choices[0] if len(choices)==1 else {}


def _zone_timings(dto, aliases, freeze, end, rate):
    # Each range describes observation endpoints only; not a continuous hold.
    map_key=dto["map_name"]
    current={}
    group=defaultdict(set)
    roster={p.get("id"):p.get("side") for p in _rows(dto.get("roster"))
            if isinstance(p,Mapping) and _hashable_id(p.get("id")) and p.get("side") in ("T","CT")}
    for frame in _rows(dto.get("frames")):
        if not isinstance(frame,(list,tuple)) or len(frame)!=2:
            continue
        t,actors=frame
        if not _integer(t,freeze,end):
            continue
        for actor in _rows(actors):
            if not isinstance(actor,(list,tuple)) or len(actor) not in (9,10) or not (
                    actor[1] is True and actor[2] is True and actor[4] is True and type(actor[3]) is int):
                continue
            pid,side=actor[0],_SIDES.get(actor[3])
            if not _hashable_id(pid) or roster.get(pid)!=side:
                continue
            zone=get_zone(map_key,actor[5],context="t_approach" if side=="T" else "ct_settled")
            if zone["source"]!="native_callout":
                continue
            key=(side,zone["macro_lane"],zone["sub_zone"])
            group[key].add(t)
            current[key]=zone["zone_version"]
    return [{"side":side,"macro_lane":lane,"sub_zone":sub,"first_tick":min(ticks),"last_tick":max(ticks),
             "first_seconds":(min(ticks)-freeze)/rate,"last_seconds":(max(ticks)-freeze)/rate,
             "sample_count":len(ticks),"zone_version":current[side,lane,sub]}
            for (side,lane,sub),ticks in sorted(group.items())]


_UTILITY_TYPES = ("smokegrenade_detonate","smokegrenade_expired","flashbang_detonate","player_blind",
                  "hegrenade_detonate","inferno_startburn")
_STREAM_STATES = frozenset({"observed","none_observed","partial","unavailable","limit_exceeded"})


def _utility(native, freeze, end):
    result={}
    for kind in _UTILITY_TYPES:
        stream=_obj(_obj(native.get("utility")).get(kind))
        state=stream.get("status")
        if state not in _STREAM_STATES:
            state="unavailable"
        times=defaultdict(list)
        if state in ("observed","none_observed") and not isinstance(stream.get("rows"),(tuple,list)):
            state="unavailable"
        for row in _rows(stream.get("rows")):
            evidence=_obj(row)
            t=evidence.get("tick")
            if not _integer(t) or evidence.get("isWarmup") is not False:
                if state in ("observed","none_observed"):
                    state="partial"
                continue
            if not _integer(t,freeze,end):
                continue
            side=_obj(evidence.get("thrower")).get("side")
            times[side if side in ("CT","T") else "unknown"].append(t)
        known=state in ("observed","none_observed","partial")
        count=sum(map(len,times.values())) if known else 0
        if state in ("observed","none_observed"):
            state="observed" if count else "none_observed"
        result[kind]={"status":state,"observed_count":count if known or kind=="inferno_startburn" else None,
                      "sides":{side:{"count":len(ticks),"first_tick":min(ticks),"last_tick":max(ticks)}
                               for side,ticks in sorted(times.items())} if known else {}}
    return result


_STATE_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_ -]{0,63}\Z")
_STATE_UTILITY = ("smoke","flashbang","hegrenade","molotov","incendiary","decoy")
_STATE_FLAGS = ("is_alive","has_helmet","has_defuser","is_walking","is_ducking","is_scoped",
                "is_defusing","spotted","has_c4")
_STATE_EQUIPMENT = ("active_weapon_name","primary","secondary")


def _state_number(value,low,high):
    return value if type(value) in (int,float) and low<=value<=high and isfinite(value) else None


def _state_flag(value):
    return value if type(value) is bool else None


def _state_name(value):
    return value if isinstance(value,str) and _STATE_NAME.fullmatch(value) else None


def _export_player_states(round_row,dto,tick,retained,aliases):
    """Export only the annotated frame: never borrow adjacent or guessed player state."""
    unavailable={"status":"unavailable","players":[]}
    if not retained:
        return {**unavailable,"reason":"exact_replay_moment_unavailable"}
    block=round_row.get("player_states")
    if not isinstance(block,Mapping):
        return {**unavailable,"reason":"not_captured_in_saved_analysis"}
    sample=_obj(_obj(block.get("samples")).get(str(tick)))
    if not sample:
        return {**unavailable,"reason":"no_exact_player_state_at_tick"}

    # Require an unambiguous side and identity from this round. Do not export
    # raw IDs, actor labels, team names, paths, or arbitrary fields from SQLite.
    roster={}
    for actor in _rows(dto.get("roster")):
        a=_obj(actor)
        pid,side=a.get("id"),a.get("side")
        if side in ("CT","T") and _hashable_id(pid):
            roster[pid]=(side if pid not in roster else None)
    if len(roster)>MAX_PINNED_PLAYERS:
        return {**unavailable,"reason":"unverified_snapshot_roster"}

    from .scout_player_states import (is_effectively_blind, is_stealth_moving,
                                      was_spotted_at_tick)
    players=[]
    for pid,side in roster.items():
        if side is None or not isinstance(sample.get(pid),Mapping):
            continue
        row=sample[pid]
        if not row or row.get("side",side)!=side:
            continue
        player_alias=aliases.player(pid)
        if player_alias is None:
            continue
        projected={"player":player_alias,"side":side}
        for field in ("health","balance","armor_value"):
            projected[field]=_state_number(row.get(field),0,65535)
        for field in _STATE_FLAGS:
            projected[field]=_state_flag(row.get(field))
        for field in _STATE_EQUIPMENT:
            projected[field]=_state_name(row.get(field))
        projected["yaw"]=_state_number(row.get("yaw"),-360,360)
        for field in ("flash_duration","flash_remaining_seconds"):
            projected[field]=_state_number(row.get(field),0,60)
        callout=_state_name(row.get("last_place_name"))
        # The native map vocabulary is authoritative; never pass private names
        # masquerading as callout fields in edited/corrupt cached JSON.
        zone=get_zone(dto["map_name"],callout,context="t_approach" if side=="T" else "ct_settled")
        projected["last_place_name"]=callout if zone["source"]=="native_callout" else None
        utility=row.get("utility")
        projected["utility"]=(
            {k:utility[k] for k in _STATE_UTILITY if _integer(utility.get(k),0,8)}
            if isinstance(utility,Mapping) else None)
        projected["is_effectively_blind"]=is_effectively_blind(projected["flash_duration"])
        projected["is_stealth_moving"]=is_stealth_moving(projected["is_walking"],projected["is_ducking"])
        projected["was_spotted_at_tick"]=was_spotted_at_tick(projected["spotted"])
        players.append(projected)
    if not players:
        return {**unavailable,"reason":"no_verified_actors_at_tick"}
    projected={"status":"observed" if len(players)==len(roster) else "partial","players":players}
    return compact_player_states(projected)


def _export_team_economy(round_row,number):
    """Export the HUD's optional freeze-end totals separately from the legacy buy evidence."""
    states=_obj(round_row.get("player_states"))
    economy=_obj(states.get("team_economy"))
    out={}
    for side in ("CT","T"):
        row=_obj(economy.get(side))
        value=row.get("team_equip_value")
        if _integer(value,0,250_000):
            from .scout_player_states import classify_team_buy
            tier=classify_team_buy(number,value)
            out[side]={"status":"observed","team_equip_value":value,
                       "buy_type":tier if tier in ("pistol","eco","force","full") else None}
        else:
            out[side]={"status":"unavailable","team_equip_value":None,"buy_type":None}
    return out


def _plant_alive_counts(raw,dto,tick):
    """Only a full, exact sample of the recorded 5+5 roster can prove plant liveness."""
    sample=_obj(_obj(_obj(raw.get("player_states")).get("samples")).get(str(tick)))
    counts={"CT":0,"T":0}
    seen_ids=set()
    sides=Counter()
    for player in _rows(dto.get("roster")):
        actor=_obj(player)
        pid,side=actor.get("id"),actor.get("side")
        if side not in counts or not _hashable_id(pid) or pid in seen_ids:
            return None
        seen_ids.add(pid)
        sides[side]+=1
        state=_obj(sample.get(pid))
        alive=state.get("is_alive")
        if state.get("side",side)!=side or type(alive) is not bool:
            return None
        counts[side]+=int(alive)
    return counts if all(sides[side]==5 for side in counts) else None


def _summary(source,dto,aliases):
    native=dto["native"]
    window=native["window"]
    freeze,end,rate=(window[k] for k in ("freezeEndTick","roundEndTick","tickRate"))
    raw=_round_source_row(source,dto["round_number"])
    bomb=_obj(native.get("bomb"))
    observed=_obj(bomb.get("plantCoverage")).get("status")=="observed"
    plant=_obj(bomb.get("plant"))
    if observed and _integer(plant.get("tick"),freeze,end):
        plant={"status":"observed","tick":plant["tick"],
               "site":plant["site"] if plant.get("site") in ("A","B") else None,
               "planter":aliases.player(plant.get("planterId"))}
        counts=_plant_alive_counts(raw,dto,plant["tick"])
        if counts is not None:
            plant["alive_counts"]=counts
    else:
        plant={"status":"none_observed" if _obj(bomb.get("plantCoverage")).get("status")=="none_observed" else "unknown",
               "tick":None,"site":None,"planter":None}
    contacts=derive_contacts(native,dto.get("roster"),freeze,end,aliases.player)
    commitment=find_commitment_tick(dto,dto["map_name"],
                                   qualifying_contact_tick=contacts["first_gun_contact"]["tick"])
    timings=_zone_timings(dto,aliases,freeze,end,rate) if has_zone_timings(dto["map_name"]) else []
    return {"buy":{side:classify_buy(native.get("economy"),dto["round_number"],side) for side in ("CT","T")},
            "team_economy":_export_team_economy(raw,dto["round_number"]),
            "zone_timings":timings,"zone_coverage":"observed_samples" if timings else "unavailable",
            "commitment":{key:commitment[key] for key in ("tick","site","basis","confidence")},
            "utility":_utility(native,freeze,end),**contacts,"plant":plant,
            "freeze_end_tick":freeze,"round_end_tick":end,"tick_rate":rate}


class TacticalStudio:
    """Runtime storage facade; this instance never receives a native demo picker."""

    def __init__(self, db, team_names=None):
        self.db=db
        self.team_names=team_names if team_names is not None else SavedTeamNames(db)
        self._sprint_meta=OrderedDict()

    @staticmethod
    def codebook():
        return {"codebook":new_codebook()}

    def _pistol_rounds_in_cache(self, meta):
        # Only immutable replay eligibility is cached. Human labels are read
        # live, and filenames come from the current metadata rather than paths.
        sha,coverage=meta["demo_sha256"],meta["coverage_key"]
        key=(sha,coverage,meta["evidence_id"])
        if key in self._sprint_meta:
            self._sprint_meta.move_to_end(key)
            return self._sprint_meta[key]
        observed=[]
        try:
            source=self._saved(sha,coverage)
            if source["evidence_id"]!=key[-1]:
                return ()  # Coverage changed mid-read; retry after the next catalog.
            self.team_names.observe(source)
            report=_obj(source["evidence"].get("report"))
            mode=_mode(coverage)
            if report.get("demoSha256")==sha and report.get("mode")==mode:
                for raw in _rows(report.get("rounds"))[:24]:
                    if not isinstance(raw,Mapping) or not _round_number(raw.get("round")):
                        continue
                    number=raw["round"]
                    phase=_obj(raw.get("source")).get("roundPhase")
                    if not (phase=="regulation_pistol" or (phase is None and number in (1,13))):
                        continue
                    dto=_round_for(source,number)
                    if not dto or dto["map_name"] not in _MAPS:
                        continue
                    window=_obj(_obj(dto.get("native")).get("window"))
                    freeze,end=window.get("freezeEndTick"),window.get("roundEndTick")
                    if not _integer(freeze) or not _integer(end) or freeze>=end:
                        continue
                    # Pick the earliest unique retained live sample (normally
                    # freeze-end). No inferred tick or nearest-sample seek.
                    moments=defaultdict(int)
                    tick_ids=defaultdict(int)
                    paired=set()
                    for moment in _rows(dto.get("moments")):
                        m=_obj(moment)
                        tick,mid=m.get("tick"),m.get("id")
                        if _integer(tick,freeze,end):
                            moments[tick]+=1
                            if mid==f"tick-{tick}":
                                paired.add(tick)
                        if isinstance(mid,str):
                            tick_ids[mid]+=1
                    tick=min((t for t in paired if moments[t]==1 and tick_ids[f"tick-{t}"]==1),default=None)
                    if tick is not None:
                        observed.append((number,tick,dto["map_name"]))
        except (KeyError,TypeError,ValueError,AttributeError,RecursionError):
            pass
        result=tuple(observed)
        self._sprint_meta[key]=result
        while len(self._sprint_meta)>_MAX_SPRINT_META:
            self._sprint_meta.popitem(last=False)
        return result

    def sprint(self,args):
        eligible={}
        metadata={}
        # Prefer the standalone verified pistol cache on duplicate identities;
        # regulation and overlay coverages still work if they are the only copy.
        catalog=sorted(self._catalog_rows(),key=lambda m:(
            m["demo_sha256"],_mode(m["coverage_key"])!="pistols",m["coverage_key"]))
        for meta in catalog:
            for number,tick,map_name in self._pistol_rounds_in_cache(meta):
                key=(meta["demo_sha256"],number)
                metadata.setdefault(key,meta)
                eligible.setdefault(key,{"demo_hash":key[0],"coverage_key":meta["coverage_key"],
                                          "round_number":number,"tick":tick,"map_name":map_name,
                                          "filename":_safe_catalog_name(meta.get("filename"))})
        labeled=self.db.studio_labeled_rounds()
        available=sorted(key for key in eligible if key not in labeled)
        cursor=(args.get("demo_hash",""),args.get("round_number",0))
        advance=next((key for key in available if key>cursor),available[0] if available else None)
        next_row=None
        if advance is not None:
            label=self.team_names.decorate((metadata[advance],))[0]
            next_row={**eligible[advance],"team_names":label["team_names"],
                      "filename":_safe_catalog_name(label["filename"])}
        return {"progress":{"labeled":len(eligible)-len(available),"total":len(eligible)},
                "next":next_row,
                "complete":bool(eligible) and not available}

    def _catalog_rows(self):
        rows=[r for r in self.db.list_saved_coverages()
              if r.get("evidence_version")==2 and _coverage(r.get("coverage_key"))]
        return rows

    def catalog(self):
        rows=self._catalog_rows()
        groups=self.db.list_studio_annotation_groups(limit=MAX_CATALOG*24+1)
        known={r["demo_sha256"] for r in rows}
        absent={}
        for group in groups[:MAX_CATALOG*24]:
            if group["demo_hash"] not in known:
                absent.setdefault(group["demo_hash"],group)
        visible=self.team_names.decorate(rows[:MAX_CATALOG])
        out=[{"demo_hash":r["demo_sha256"],"map_name":r["map_name"],
              "filename":_safe_catalog_name(r.get("filename")),"coverage_key":r["coverage_key"],
              "mode":_mode(r["coverage_key"]),"evidence_version":2,"team_names":r["team_names"],
              "has_zone_timings":has_zone_timings(r["map_name"])} for r in visible]
        names={}
        if absent:
            for row in sorted(self.db.list_files(),key=lambda f:f["availability"]!="present"):
                for digest in (row.get("current_sha256"),row.get("last_analyzed_sha256")):
                    filename=_safe_catalog_name(row.get("filename"))
                    if digest in absent and filename:
                        names.setdefault(digest,filename)
        out.extend({"demo_hash":digest,"map_name":group["map_name"],"filename":names.get(digest),
                    "coverage_key":None,"mode":None,"evidence_version":None,"team_names":[],
                    "has_zone_timings":False}
                   for digest,group in absent.items())
        return {"demos":out[:MAX_CATALOG],"truncated":len(rows)+len(absent)>MAX_CATALOG or len(groups)>MAX_CATALOG*24}

    def _saved(self,digest,coverage):
        row=self.db.get_audit_payload(digest,coverage)
        if (row is None or row.get("evidence_version")!=2
                or _obj(row.get("evidence")).get("evidenceVersion")!=2):
            raise LibraryError("Tactical Studio needs a saved evidence v2 replay for this selection.")
        return row

    def open(self,args):
        row=self._saved(args["demo_hash"],args["coverage_key"])
        try:
            report=join_report(row["evidence"],row["findings"])
            if (report.get("demoSha256")!=args["demo_hash"] or report.get("mode")!=_mode(args["coverage_key"])
                    or report.get("mapKey") not in _MAPS or not _rows(report.get("rounds"))):
                raise ValueError
        except (ValueError,KeyError,TypeError,AttributeError):
            raise LibraryError("The saved replay could not be verified.") from None
        self.team_names.observe(row)
        audited_zones=has_zone_timings(report["mapKey"])
        report={**report,"has_zone_timings":audited_zones,
                "rounds":[{**r,"has_zone_timings":audited_zones} for r in report["rounds"]]}
        return {"report":label_replay_recording(number_replay_players(report))}

    def listing(self,args):
        rows=self.db.list_studio_annotations(args["demo_hash"],args.get("round_number"),limit=MAX_LIST+1)
        verdicts=self.db.list_studio_round_verdicts(args["demo_hash"],args.get("round_number"),limit=72)
        annotations=[]
        for row in rows[:MAX_LIST]:
            labels,custom=canonical_annotation_tags(row["labels"],row["custom_tags"])
            annotations.append({**row,"labels":labels,"custom_tags":custom})
        return {"annotations":annotations,
                "verdicts":[{**v,"primary_tactic":canonical_tag(v["primary_tactic"])} for v in verdicts],
                "annotation_counts":self.db.studio_annotation_counts(args["demo_hash"]),
                "truncated":len(rows)>MAX_LIST}

    def save(self,args):
        source=self._saved(args["demo_hash"],args["coverage_key"])
        dto=_round_for(source,args["round_number"])
        t=args["tick"]
        window=_obj(_obj(_obj(dto).get("native")).get("window"))
        start,end=window.get("roundStartTick"),window.get("roundEndTick")
        freeze,rate=window.get("freezeEndTick"),window.get("tickRate")
        if (not dto or dto["map_name"] not in _MAPS or not _integer(start) or not _integer(freeze)
                or not _integer(end) or not start<=freeze<end or type(rate) is not int or rate not in (64,128)
                or not start<=t<=end or not _retained(dto,t)):
            raise LibraryError("Select an exact recorded moment in the saved round.")
        players=_canonical_players(args,dto.get("roster"))
        if not args.get("id") and self.db.studio_annotation_count(args["demo_hash"],args["round_number"])>=MAX_LIST:
            raise LibraryError("This round reached the Tactical Studio annotation limit.")
        record=self.db.save_studio_annotation(demo_hash=args["demo_hash"],map_name=dto["map_name"],
            round_number=args["round_number"],tick=t,round_time_sec=(t-freeze)/rate,side=args["side"],
            labels=args["labels"],players=players,note=(args.get("note") or "").strip() or None,
            strokes=args.get("strokes",[]),beat=args.get("beat"),exclusions=args.get("exclusions",[]),
            custom_tags=args.get("custom_tags",[]),
            visibility_radius_sec=args.get("visibility_radius_sec",STUDIO_DEFAULT_VISIBILITY_SEC),
            annotation_id=args.get("id"),evidence_id=source["evidence_id"])
        return {"annotation":record}

    def save_verdict(self,args):
        source=self._saved(args["demo_hash"],args["coverage_key"])
        dto=_round_for(source,args["round_number"])
        if not dto or dto["map_name"] not in _MAPS:
            raise LibraryError("Select a recorded round in the saved replay.")
        primary=canonical_tag(args["primary_tactic"])
        if STUDIO_CODEBOOK.get(primary,{}).get("kind")=="role":
            current=self.db.list_studio_round_verdicts(args["demo_hash"],args["round_number"],limit=3)
            if not any(row["side"]==args["side"] and canonical_tag(row["primary_tactic"])==primary for row in current):
                raise LibraryError("Label Anchor on the individual CT player, not as the overall round tactic.")
        return {"verdict":self.db.save_studio_round_verdict(
            demo_hash=args["demo_hash"],map_name=dto["map_name"],round_number=args["round_number"],
            side=args["side"],primary_tactic=primary,
            summary_note=(args.get("summary_note") or "").strip() or None,evidence_id=source["evidence_id"])}

    def delete(self,args):
        if not self.db.delete_studio_annotation(args["id"]):
            raise LibraryError("That Tactical Studio annotation is no longer available.")
        return {"deleted":True}

    def export(self,args):
        digest=args.get("demo_hash")
        groups=self.db.list_studio_annotation_groups(digest,limit=MAX_EXPORT_ROUNDS+1)
        stored_verdicts=self.db.list_studio_round_verdicts(digest,limit=MAX_EXPORT_ROUNDS*3+1)
        group_keys={(group["demo_hash"],group["map_name"],group["round_number"]) for group in groups}
        by_round=defaultdict(list)
        for verdict in stored_verdicts:
            key=(verdict["demo_hash"],verdict["map_name"],verdict["round_number"])
            by_round[key].append(verdict)
            group_keys.add(key)
        if (len(group_keys)>MAX_EXPORT_ROUNDS or len(stored_verdicts)>MAX_EXPORT_ROUNDS*3
                or self.db.studio_annotation_count(digest)>MAX_EXPORT_ANNOTATIONS):
            raise LibraryError("The training pack is too large. Export the current demo or a smaller selection.")
        catalog=defaultdict(list)
        for row in self._catalog_rows():
            catalog[row["demo_sha256"]].append(row)
        aliases=_Aliases()
        result=[]
        omit=args.get("omit_notes",False)
        omitted=points=alias_conflict_rounds=0
        loaded_digest=None
        sources=[]
        known_names={}
        pending_text=[]
        pending_custom_tags=[]
        custom_text=False
        for sha,map_name,n in sorted(group_keys):
            if sha!=loaded_digest:
                loaded_digest=sha
                sources=[]
                # Most recent, at most one scope per mode. No repeated decompression of a single saved match.
                by_mode={}
                for rec in catalog[sha]:
                    by_mode.setdefault(_mode(rec["coverage_key"]),rec["coverage_key"])
                for key in by_mode.values():
                    try:
                        sources.append(self._saved(sha,key))
                    except (ValueError,KeyError,TypeError):
                        continue
                # Custom tags and custom primary tactics are free text even
                # when the user excludes both kinds of prose note.
                for value,alias in _global_redactions(sources,aliases).items():
                    _keep_name(known_names,value,alias)
                _keep_name(known_names,sha,aliases.demo(sha))
            annotations=self.db.list_studio_annotations(sha,n,limit=MAX_LIST+1)
            if len(annotations)>MAX_LIST:
                raise LibraryError("The training pack has too many annotations in one round.")
            annotations=[row for row in annotations if row["map_name"]==map_name]
            offers=[]
            for source in sources:
                dto=_round_for(source,n)
                if dto and dto["map_name"]==map_name and map_name in _MAPS:
                    round_row=_round_source_row(source,n)
                    exact=[a["tick"] for a in annotations if _retained(dto,a["tick"])]
                    samples=_obj(_obj(round_row.get("player_states")).get("samples"))
                    # Retain the most exact replay anchors first. On a tie prefer
                    # evidence that captures more annotated ticks, then Regulation.
                    offers.append((len(exact),sum(bool(_obj(samples.get(str(t)))) for t in exact),
                                   _mode(source["coverage_key"])=="regulation",source,dto,round_row))
            if not offers:
                omitted+=1
                continue
            if _conflicting_aliases(offer[4]["roster"] for offer in offers):
                omitted+=1
                alias_conflict_rounds+=1
                continue
            _,_,_,source,dto,round_row=max(offers,key=lambda choice:choice[:3])
            per_round=_RoundAliases(dto["roster"])
            round_names=_round_redactions(dto["roster"],per_round)
            verdicts={}
            for row in by_round[sha,map_name,n]:
                side=row["side"]
                tactic=canonical_tag(row["primary_tactic"])
                if side not in _LABELS or not isinstance(tactic,str):
                    continue
                formal=tactic in _LABELS[side]
                verdict={"primary_tactic":tactic if formal else None}
                if not formal:
                    pending_text.append((verdict,"primary_tactic",tactic,round_names))
                    custom_text=True
                if not omit:
                    verdict["summary_note"]=None
                    if row["summary_note"]:
                        pending_text.append((verdict,"summary_note",row["summary_note"],round_names))
                verdicts[side]=verdict
            compiled=[]
            for row in annotations:
                side=row["side"]
                labels,custom=canonical_annotation_tags(row["labels"],row["custom_tags"])
                labels=[k for k in labels if isinstance(k,str) and (
                    k in _annotation_labels(side,row.get("beat")) or k=="anchor")]
                # Reconstruct the drawing DTO, never include unexpected fields
                # from an imported or externally changed database.
                drawing=[{"tool":s.get("tool","freehand"),"color":s["color"],
                          "points":[{"x":p["x"],"y":p["y"]} for p in s["points"]]}
                         for s in row["strokes"] if isinstance(s,Mapping) and s.get("color") in ("gold","blue")
                         and s.get("tool","freehand") in STUDIO_STROKE_TOOLS
                         and isinstance(s.get("points"),list) and all(
                             isinstance(p,Mapping) and all(type(p.get(axis)) in (int,float) and 0<=p[axis]<=1
                                                           for axis in ("x","y")) for p in s["points"])]
                points+=sum(len(s["points"]) for s in drawing)
                if points>MAX_EXPORT_POINTS:
                    raise LibraryError("This training pack has too many drawing points. Export the current demo instead.")
                pinned=[]
                for pid,name in _pinned_players(row):
                    alias=per_round.player(pid)
                    if alias is not None:
                        pinned.append(alias)
                    _keep_name(round_names,pid,alias or "[id]")
                    _keep_name(round_names,name,alias or "[name]")
                t=row["tick"]
                retained=_retained(dto,t)
                item={"tick":t,"round_time_sec":row["round_time_sec"],"side":side,"labels":labels,
                      "beat":row["beat"] if row["beat"] in STUDIO_BEATS else None,
                      "exclusions":[tag for tag in row["exclusions"] if tag in STUDIO_EXCLUSIONS],"custom_tags":[],
                      "player":pinned[0] if pinned else None,"players":pinned,"strokes":drawing,
                      "visibility_radius_sec":row["visibility_radius_sec"],"exact_moment_retained":retained,
                      "player_states":_export_player_states(round_row,dto,t,retained,per_round)}
                if custom:
                    pending_custom_tags.append((item,custom,round_names))
                    custom_text=True
                if not omit and row.get("note"):
                    pending_text.append((item,"note",row["note"],round_names))
                compiled.append(item)
            if not compiled and not verdicts:
                omitted+=1
                continue
            summary=_summary(source,dto,per_round)
            result.append({"demo":aliases.demo(sha),"map_name":dto["map_name"],"round_number":n,
                           "replay_mode":_mode(source["coverage_key"]),
                           "roster":per_round.anonymous_roster(),"evidence":summary,
                           "evidence_flags":evidence_flags(summary,compiled,zones_attested=has_zone_timings(dto["map_name"])),
                           "annotations":compiled,"round_verdict":verdicts,
                           "verdict_status":"unverified","confidence":None})
        exported_custom=[]
        for item,key,value,round_names in pending_text:
            item[key]=_aliases_for(value,{**known_names,**round_names})
            if key=="primary_tactic":
                exported_custom.append(item[key])
        for item,tags,round_names in pending_custom_tags:
            replacements={**known_names,**round_names}
            item["custom_tags"]=[_aliases_for(tag,replacements) for tag in tags]
            exported_custom.extend(item["custom_tags"])
        codebook=new_codebook()
        add_exported_custom_tags(codebook,exported_custom)
        custom={k:v for k,v in codebook.items() if v["category"]=="custom"}
        return project_pack({"format":"cs2ai-studio-training-v2","evidence_version":2,"scope":args["scope"],
                **({"custom_tag_extension":{"schema_revision":1,"tags":custom}} if custom else {}),
                "privacy":{"identifiers":"per_export_aliases","player_alias_scope":"round",
                           "player_numbering":"CT 1–5, T 6–10 in round roster order",
                           "notes":"omitted" if omit else "redacted_free_text",
                           "warning":("Free text may still contain identifying details. Review before sharing."
                                      if not omit or custom_text else None)},
                "rounds":result,"omitted_rounds":omitted,"alias_conflict_rounds":alias_conflict_rounds})
