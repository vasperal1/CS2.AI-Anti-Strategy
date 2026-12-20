"""Versioned boundary between replay evidence and the current scouting rule outputs.

The stored report contains no view-level scouting labels. Raw *already-read*
native samples and exact original pin ownership are private rule inputs, not
extra browser fields or permission to open a demo. An evidence-format change
that needs a new parser observation requires an explicit re-scout.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from math import isfinite

FORMAT = 1
EVIDENCE_VERSION = 2
_FIELDS = ("tactics", "setup", "known", "summary", "openingPositionSample",
           "openingSetupRule", "setupSnapshots")
_ACTIVE = ContextVar("bobby_saved_rule_capture", default=None)
_MAX_TICKS = 17000


@contextmanager
def capture_rules():
    """Capture in the parser worker, never across simultaneous sessions."""
    capture = {"format": FORMAT, "evidenceVersion": EVIDENCE_VERSION, "rounds": {}}
    token = _ACTIVE.set(capture)
    try:
        yield capture
    finally:
        _ACTIVE.reset(token)


def capture_active():
    return _ACTIVE.get() is not None


def remember_native_round(report, context, freeze_rows):
    from .scout_native_evidence import build_round_native
    capture=_ACTIVE.get()
    recipe=capture["rounds"].get(report["id"]) if capture is not None else None
    if recipe is None:
        return
    terminal=(recipe.get("packet") or {}).get("bomb_terminal") or {"status":"unknown","tick":None,"kind":None}
    native=build_round_native(context,report,freeze_rows,terminal)
    frames=recipe.get("frames",())
    yaw=sum(len(row)>9 and row[9] is not None for _,rows in frames for row in rows)
    native["spatial"]={"status":"observed" if frames and not recipe.get("unsupported") else "unavailable",
                       "tickCount":len(frames),"actorRows":sum(len(rows) for _,rows in frames),
                       "sampledTickSource":report["source"].get("positionalSampling","recorded_route_and_pin_samples"),
                       "frameColumns":["steamId","matchesTick","matchesActor","teamNum","isAlive",
                                       "lastPlaceName","X","Y","Z","yaw"],
                       "yaw":{"status":"observed" if yaw else "unavailable","actorRows":yaw,"units":"degrees"},
                       "velocity":{"status":"unavailable","reason":"no_native_instantaneous_vector_attested",
                                   "netMotionInputs":"recorded_xyz_and_tick_deltas_only"}}
    recipe["native"]=native


def remember_setup(report, pins, repeated):
    capture = _ACTIVE.get()
    if capture is not None:
        capture["rounds"][report["id"]] = {"setupPins": sorted(pins), "repeated": bool(repeated)}


def remember_tactical(report, sampled_ticks, indexed, holders, packet):
    capture = _ACTIVE.get()
    if capture is None:
        return
    recipe = capture["rounds"].get(report.get("id"))
    if recipe is None:
        return
    source = report["source"]
    freeze, end = source["freezeEndTick"], source["roundEndTick"]
    # Store only this round's existing exact native samples and only columns
    # read by the rule engine. Array columns avoid repeated JSON property names.
    frames = []
    for tick, rows in indexed.items():
        if type(tick) is not int or not freeze <= tick <= end or not rows:
            continue
        if len(frames) >= _MAX_TICKS or len(rows) > 64:
            recipe["unsupported"] = True
            return
        packed = []
        for pid, row in rows.items():
            if not isinstance(row, dict):  # missing / ambiguous actor, not a usable row
                continue
            # Preserve identity checks (don't manufacture a matching actor or tick).
            native = row.get("last_place_name")
            if isinstance(native, str) and len(native) > 512:
                recipe["unsupported"] = True
                return
            coords = [row.get(k) for k in ("X", "Y", "Z", "yaw")]
            packed.append([pid, row.get("tick") == tick and type(row.get("tick")) is int,
                           str(row.get("steamid")) == str(pid),
                           row.get("team_num"), row.get("is_alive") if type(row.get("is_alive")) is bool else None,
                           native.strip() if isinstance(native, str) else None,
                           *[v if type(v) in (int, float) and isfinite(v) else None for v in coords]])
        if packed:
            frames.append([tick, packed])
    recipe.update(sampled=list(sampled_ticks), frames=frames, holders=holders,
                  packet=deepcopy(packet), baseTicks=[m["tick"] for m in report["moments"]],
                  owned=list(report.get("tacticalAddedMomentIds", ())))


def _parts(view):
    if not isinstance(view, dict):
        return view, {}, {}
    fields = {k: view[k] for k in _FIELDS if k in view}
    shape = {k: (list(val) if k == "tactics" and isinstance(val, dict) else None)
             for k, val in fields.items()}
    return {k: v for k, v in view.items() if k not in _FIELDS}, fields, shape


def _split_round(row):
    plain, top, shape = _parts(row)
    views, shapes = [], []
    if isinstance(plain, dict) and isinstance(plain.get("teamOptions"), list):
        plain_views = []
        for entry in plain["teamOptions"]:
            clean, rec, mask = _parts(entry)
            plain_views.append(clean)
            views.append(rec)
            shapes.append(mask)
        plain["teamOptions"] = plain_views
    return (plain, {"fields": top, "views": views}, {"fields": shape, "views": shapes})


def split_report(payload, capture=None):
    """Lossless for the exact delivered wire coverage, including stripped views."""
    rounds, outputs, shapes = [], [], []
    for row in payload["rounds"]:
        clean, findings, shape = _split_round(row)
        rounds.append(clean)
        outputs.append(findings)
        shapes.append(shape)
    evidence={"format": FORMAT, "report": {**payload, "rounds": rounds}, "shape": shapes,"inputs":capture or {}}
    if capture and capture.get("evidenceVersion")==EVIDENCE_VERSION:
        evidence["evidenceVersion"]=EVIDENCE_VERSION
    return (evidence, {"format": FORMAT, "rounds": outputs})


def join_report(evidence, findings):
    if evidence.get("format") != FORMAT or findings.get("format") != FORMAT:
        raise ValueError("Unsupported saved report format. Re-scout this demo.")
    report = evidence["report"]
    rounds = []
    for row, found in zip(report["rounds"], findings["rounds"], strict=True):
        if not isinstance(row, dict):
            rounds.append(row)
            continue
        out = {**row, **found["fields"]}
        if isinstance(row.get("teamOptions"), list):
            out["teamOptions"] = [
                {**v, **extra} if isinstance(v, dict) else v
                for v, extra in zip(row["teamOptions"], found["views"], strict=True)
            ]
        rounds.append(out)
    return {**report, "rounds": rounds}


def _unpack(frames):
    index = {}
    for tick, actors in frames:
        rows = {}
        for pid, exact, same, side, alive, label, x, y, z, *yaw in actors:
            rows[pid] = {"tick": tick if exact else None, "steamid": pid if same else None,
                         "team_num": side, "is_alive": alive, "last_place_name": label,
                         "X": x, "Y": y, "Z": z}
            if yaw:
                rows[pid]["yaw"]=yaw[0]
        index[tick] = rows
    return index


def _rebuild(row, recipe, shape):
    from . import scout_extract as sx
    if not recipe or recipe.get("unsupported") or "frames" not in recipe:
        raise ValueError("Native rule inputs are missing for this coverage. Re-scout this demo.")
    index = _unpack(recipe["frames"])
    source, roster = row["source"], row["roster"]
    freeze, end, rate = (source[k] for k in ("freezeEndTick", "roundEndTick", "tickRate"))
    map_name, repeated = source["mapName"], recipe["repeated"]
    def make_open(side):
        setup, known, summary, sample = sx._opening_labels(roster, side, index, freeze=freeze,
                    score=end, rate=rate, map_name=map_name, repeated=repeated)
        snap = sx._setup_snapshot(roster, side, index, target_tick=freeze+10*rate, score_tick=end,
                contacts=row["contacts"], pins=set(recipe["setupPins"]), map_name=map_name)
        return {"setup": setup, "known": known, "summary": summary, "openingPositionSample": sample,
                "openingSetupRule": "same_five_native_labels_at_5_10" if repeated else None,
                "setupSnapshots": [snap]}

    # Don't mutate a replay or its retained markers when updating the cache.
    views = [{**v, **make_open(v["side"])} for v in row["teamOptions"]]
    out = {**row, "teamOptions": views}
    need_tactics = any("tactics" in v for v in [shape["fields"], *shape["views"]])
    if need_tactics:
        old = {m["tick"]: m for m in row["moments"]}
        # A pruned non-replay capture is never reconstructed with a fake seek.
        if not all(t in old for t in recipe["baseTicks"]):
            raise ValueError("Some required replay anchors were not retained. Re-scout this demo.")
        out["moments"] = [old[t] for t in recipe["baseTicks"]]
        out["tacticalAddedMomentIds"] = list(recipe["owned"])
        sx._attach_tactical(out, roster, recipe["sampled"], index, None, source.get("patchVersion"),
                            awp_holders_by_side=recipe["holders"], batch2_input=recipe["packet"])
    selected = next(v for v in views if v["side"] == row["side"])

    def project(view, mask):
        out = {k: view[k] for k in mask}
        if "tactics" in mask and isinstance(mask["tactics"], list):
            # Respect the original wire limit's dropped optional families, but
            # allow improved/new labels within each retained rule family.
            from .scout_batch1 import BATCH1_FIELDS
            kept = set(mask["tactics"])
            omitted = {k for k in ("batch2", "batch3") if k not in kept}
            if not kept.intersection(BATCH1_FIELDS):
                omitted.update(BATCH1_FIELDS)
            out["tactics"] = {k:v for k,v in out["tactics"].items() if k not in omitted}
        return out

    result = {"fields": project(selected, shape["fields"]), "views": [
        project(v, s) for v, s in zip(views, shape["views"], strict=True)]}
    # A future rule might pick an exact position that isn't a navigable pin
    # in this recording. Preserve the tick, but never publish a broken seek.
    retained = {m["id"] for m in row["moments"]}
    def clear_stale(item):
        if isinstance(item, dict):
            return {k:(None if isinstance(v,str) and v.startswith("tick-")
                       and k.lower().endswith("moment") and v not in retained else clear_stale(v))
                    for k,v in item.items()}
        if isinstance(item, list):
            return [clear_stale(v) for v in item]
        return item
    return clear_stale(result)


def refresh_report_findings(evidence):
    """Run the *current* rules on saved native inputs. No file I/O or DemoParser."""
    try:
        if evidence.get("format") != FORMAT or evidence["inputs"].get("format") != FORMAT:
            raise ValueError("Native rule inputs were not captured. Re-scout this demo.")
        recipes = evidence["inputs"]["rounds"]
        outputs = []
        for row, shape in zip(evidence["report"]["rounds"], evidence["shape"], strict=True):
            if not shape["fields"] and not any(shape["views"]):
                outputs.append({"fields": {}, "views": [{} for _ in shape["views"]]})
                continue
            outputs.append(_rebuild(row, recipes.get(row["id"]), shape))
        return {"format": FORMAT, "rounds": outputs}
    except (TypeError, KeyError, IndexError, StopIteration, AttributeError) as exc:
        raise ValueError("This saved coverage lacks required native rule inputs. Re-scout this demo.") from exc
