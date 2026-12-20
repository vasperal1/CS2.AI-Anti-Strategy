"""Pure Training Pack v2 export projection; never mutate stored Studio evidence."""
from importlib.resources import files
import hashlib
from collections.abc import Mapping

SCHEMA_REVISION = 1
RUBRIC_PATH = "rubrics/training_pack_v2_codebook.json"
DEAD_FIELDS = ("player", "side", "is_alive", "last_place_name", "balance")
_UNMAPPED = frozenset(("de_anubis", "anubis", "de_cache", "cache"))


def rubric_provenance():
    raw = files("bobby").joinpath(*RUBRIC_PATH.split("/")).read_bytes()
    return {"rubric": RUBRIC_PATH, "rubric_sha256": hashlib.sha256(raw).hexdigest()}


def unknown_contact():
    return {"status": "unknown", "tick": None, "events": []}


def compact_player_states(block):
    if not isinstance(block, Mapping):
        return block
    out = dict(block)
    rows = out.get("players")
    if not isinstance(rows, (tuple, list)):
        return out
    old_missing = out.get("missing_fields")
    missing = {name for name in old_missing if isinstance(name, str)} if isinstance(old_missing, list) else set()
    players = []
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        if row.get("is_alive") is False:
            for name in ("last_place_name", "balance"):
                if row.get(name) is None:
                    missing.add(name)
            players.append({key: row[key] for key in DEAD_FIELDS if row.get(key) is not None})
        else:
            missing.update(key for key, val in row.items() if isinstance(key, str) and val is None)
            players.append({key: val for key, val in row.items() if val is not None})
    out["players"] = players
    if missing:
        out["missing_fields"] = sorted(missing)
        if out.get("status") == "observed":
            out["status"] = "partial"
    return out


def project_pack(payload, *, archive=False):
    """Emit the external rubric reference and clean snapshots at the export boundary.

    Archive retains legacy first_contact and raw saved telemetry for recovery; neither
    new contact is reconstructed from legacy summary ticks. Clean output never emits
    that legacy field. The same format remains loadable by the legacy normalizer.
    """
    root = {k: v for k, v in payload.items() if k != "codebook"}
    root["schema_revision"] = SCHEMA_REVISION
    p = payload.get("provenance")
    root["provenance"] = {**(p if isinstance(p, Mapping) else {}), **rubric_provenance()}
    old_book = payload.get("codebook")
    if "custom_tag_extension" not in root and isinstance(old_book, Mapping):
        custom = {key: val for key, val in old_book.items()
                  if isinstance(val, Mapping) and val.get("category") == "custom"}
        if custom:
            root["custom_tag_extension"] = {"schema_revision": 1, "tags": custom}
    rounds = []
    for row in payload.get("rounds", ()):
        view = dict(row)
        evidence = dict(row["evidence"]) if isinstance(row.get("evidence"), Mapping) else {}
        if not archive:
            evidence.pop("first_contact", None)
            utility = evidence.get("utility")
            if isinstance(utility, Mapping):
                utility = {key: val for key, val in utility.items()
                           if key not in ("molotov_detonate", "incgrenade_detonate")}
                fire = utility.get("inferno_startburn")
                if isinstance(fire, Mapping):
                    if type(fire.get("observed_count")) is not int or fire["observed_count"] < 0:
                        status = fire.get("status")
                        utility["inferno_startburn"] = {**fire, "observed_count": 0,
                            "status": status if status in ("unavailable", "partial", "limit_exceeded")
                            else "unavailable"}
                else:
                    utility["inferno_startburn"] = {"status": "unavailable", "observed_count": 0,
                                                    "sides": {}}
                evidence["utility"] = utility
        for key in ("first_damage", "first_gun_contact"):
            if not isinstance(evidence.get(key), Mapping):
                evidence[key] = unknown_contact()
        if isinstance(row.get("map_name"), str) and row["map_name"].lower() in _UNMAPPED:
            evidence["zone_coverage"] = "unmapped"
            view["zone_coverage"] = "unmapped"
        if not archive and "player_states" in evidence:
            evidence["player_states"] = compact_player_states(evidence["player_states"])
        if "evidence" in row or not archive:
            view["evidence"] = evidence
        annotations = []
        for item in row.get("annotations", ()):
            ann = dict(item)
            if not archive and "player_states" in item:
                ann["player_states"] = compact_player_states(item["player_states"])
            sources = (item.get("source_origin"), row.get("source_origin"),
                       row.get("origin"), payload.get("origin"))
            agent = any(isinstance(source, str) and
                        (source.casefold() == "agent" or source.casefold().startswith("agent_"))
                        for source in sources)
            if not archive and agent and item.get("strokes") == []:
                ann.pop("strokes", None)
            if not archive and agent and item.get("custom_tags") == []:
                ann.pop("custom_tags", None)
            annotations.append(ann)
        if "annotations" in row:
            view["annotations"] = annotations
        rounds.append(view)
    root["rounds"] = rounds
    return root
