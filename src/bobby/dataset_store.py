"""Separate, local store for imported Tactical Studio and cloud-agent labels."""

from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import zlib
import zipfile

from .scout_studio_codebook import (STUDIO_CODEBOOK, new_codebook, add_exported_custom_tags,
                                    canonical_annotation_tags, canonical_tag)
from .scout_studio_evidence import evidence_flags, status_for_player_states
from .scout_zones import has_zone_timings
from .training_pack_ingest import (ReviewClaim, alias_side, geometry_for, review_reasons,
                                   PRODUCTION_SPLITS, UNMAPPED)
from .training_pack_revision import SCHEMA_REVISION, project_pack, rubric_provenance
from pydantic import ValidationError


FORMAT = "cs2ai-studio-training-v2"
ORIGINS = ("human", "agent", "corrected")
SPLITS = ("train_fewshot", "golden_eval", "quarantine", "unassigned")
MODES = ("pistols", "regulation")
SIDES = ("CT", "T")
VERDICT_SIDES = (*SIDES, "BOTH")
SHA = re.compile(r"[a-f0-9]{64}", re.I)
SET_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}")
ANON_DEMO = re.compile(r"Demo-\d+", re.I)
ANON_PLAYER = re.compile(r"(?:Player-|P)\d+", re.I)
APP_ID = 0x43533244  # CS2D, intentionally distinct from the replay library.
SCHEMA_VERSION = 4
REVIEW_COLUMNS = {
    "verdict_status": "TEXT NOT NULL DEFAULT 'unverified'",
    "confidence": "REAL",
    "review_status": "TEXT NOT NULL DEFAULT 'needs_review'",
    "quarantine_reason": "TEXT",
    "review_checks_json": "TEXT NOT NULL DEFAULT '[]'",
    "rubric_verified": "INTEGER NOT NULL DEFAULT 0",
    "review_rubric_sha256": "TEXT",
    "review_polygon_revision": "TEXT",
    "review_source_fingerprint": "TEXT",
    "human_signed_off_at": "TEXT",
    "claimed_verdict_status": "TEXT NOT NULL DEFAULT 'unverified'",
    "evidence_ticks_json": "TEXT NOT NULL DEFAULT '[]'",
}
CONFLICT_MODES = ("quarantine_dupes","replace_set_rounds","reject")
MAX_IMPORT_BYTES = 32 * 1024 * 1024
MAX_ZIP_MEMBERS = 64
MAX_IMPORT_ROUNDS = 4096
SCHEMA = """
CREATE TABLE IF NOT EXISTS demos (
    demo_sha256 TEXT PRIMARY KEY NOT NULL, demo_alias TEXT, filename_prefix TEXT,
    map_name TEXT, team_ct TEXT, team_t TEXT, imported_at TEXT
);
CREATE TABLE IF NOT EXISTS rounds (
    demo_sha256 TEXT NOT NULL REFERENCES demos(demo_sha256) ON DELETE CASCADE,
    round_number INTEGER NOT NULL, replay_mode TEXT NOT NULL, tick_rate INTEGER,
    freeze_end_tick INTEGER, round_end_tick INTEGER, evidence_json TEXT, roster_json TEXT,
    evidence_flags_json TEXT,
    PRIMARY KEY(demo_sha256,round_number,replay_mode)
);
CREATE TABLE IF NOT EXISTS annotation_sets (
    set_id TEXT PRIMARY KEY NOT NULL, name TEXT NOT NULL,
    origin TEXT NOT NULL CHECK(origin IN ('human','agent','corrected')),
    model_or_version TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS annotation_set_rounds (
    set_id TEXT NOT NULL REFERENCES annotation_sets(set_id) ON DELETE CASCADE,
    demo_sha256 TEXT NOT NULL, round_number INTEGER NOT NULL, replay_mode TEXT NOT NULL,
    source_origin TEXT, run_id TEXT, import_fingerprint TEXT, conflict_reason TEXT,
    quarantine_dismissed INTEGER NOT NULL DEFAULT 0 CHECK(quarantine_dismissed IN (0,1)),
    PRIMARY KEY(set_id,demo_sha256,round_number,replay_mode),
    FOREIGN KEY(demo_sha256,round_number,replay_mode)
        REFERENCES rounds(demo_sha256,round_number,replay_mode) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS annotations (
    annotation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    set_id TEXT NOT NULL REFERENCES annotation_sets(set_id) ON DELETE CASCADE,
    demo_sha256 TEXT NOT NULL REFERENCES demos(demo_sha256) ON DELETE CASCADE,
    round_number INTEGER NOT NULL, tick INTEGER, round_time_sec REAL, side TEXT, beat TEXT,
    player_primary TEXT, players_json TEXT, labels_json TEXT, exclusions_json TEXT,
    custom_tags_json TEXT, note TEXT, stroke_count INTEGER DEFAULT 0, player_states_json TEXT, scope_note TEXT, replay_mode TEXT, source_origin TEXT, run_id TEXT
);
CREATE TABLE IF NOT EXISTS round_verdicts (
    set_id TEXT NOT NULL REFERENCES annotation_sets(set_id) ON DELETE CASCADE,
    demo_sha256 TEXT NOT NULL REFERENCES demos(demo_sha256) ON DELETE CASCADE,
    round_number INTEGER NOT NULL, side TEXT NOT NULL, primary_tactic TEXT, summary_note TEXT,
    replay_mode TEXT NOT NULL,
    PRIMARY KEY(set_id,demo_sha256,round_number,side,replay_mode)
);
CREATE TABLE IF NOT EXISTS dataset_splits (
    demo_sha256 TEXT NOT NULL REFERENCES demos(demo_sha256) ON DELETE CASCADE,
    round_number INTEGER NOT NULL,
    split TEXT NOT NULL DEFAULT 'unassigned'
        CHECK(split IN ('train_fewshot','golden_eval','quarantine','unassigned')),
    locked_by_human INTEGER NOT NULL DEFAULT 0 CHECK(locked_by_human IN (0,1)),
    PRIMARY KEY(demo_sha256,round_number)
);
CREATE INDEX IF NOT EXISTS idx_annotations_lookup ON annotations(set_id,demo_sha256,round_number);
CREATE INDEX IF NOT EXISTS idx_set_rounds_demo ON annotation_set_rounds(demo_sha256,round_number,replay_mode);
CREATE INDEX IF NOT EXISTS idx_rounds_map ON demos(map_name);
CREATE INDEX IF NOT EXISTS idx_splits_split ON dataset_splits(split);
"""


class DatasetError(ValueError):
    """Invalid input or an operation conflicting with saved data."""


def default_library_path():
    override = os.environ.get("BOBBY_LIBRARY_DB")
    if override:
        return Path(override).expanduser().absolute()
    root = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_DATA_HOME")
    return (Path(root) if root else Path.home() / ".local" / "share") / "BobbyScout" / "library.sqlite3"


def _json(value):
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))
    except (ValueError, TypeError, RecursionError) as exc:
        raise DatasetError("Invalid JSON values.") from exc


def _unique_keys(pairs):
    parsed = {}
    for key, value in pairs:
        if key in parsed:
            raise DatasetError("JSON objects cannot contain duplicate keys.")
        parsed[key] = value
    return parsed


def _parse_file_bytes(data):
    if len(data)>MAX_IMPORT_BYTES:
        raise DatasetError("Dataset input exceeds the size limit.")
    def parse(raw):
        return json.loads(raw.decode("utf-8-sig"),object_pairs_hook=_unique_keys,parse_constant=_bad_constant)
    if not data.startswith(b"PK"):
        return [parse(data)]
    with zipfile.ZipFile(io.BytesIO(data)) as pack:
        entries=pack.infolist()
        if not entries or len(entries)>MAX_ZIP_MEMBERS:
            raise DatasetError("ZIP file has no entries or exceeds the entry limit.")
        total,docs,seen=0,[],set()
        for entry in entries:
            name=entry.filename.replace(chr(92),"/")
            parts=name.rstrip("/").split("/")
            if any(part in ("",".","..") or ":" in part for part in parts) or entry.flag_bits & 1:
                raise DatasetError("ZIP contains an unsafe path or encrypted entry.")
            if ((entry.external_attr >> 16) & 0o170000)==0o120000:
                raise DatasetError("ZIP contains a symbolic link.")
            if entry.is_dir():
                continue
            if not name.casefold().endswith(".json") or name.casefold() in seen:
                raise DatasetError("ZIP files must contain uniquely named JSON files only.")
            seen.add(name.casefold())
            total += entry.file_size
            if total>MAX_IMPORT_BYTES or entry.file_size>MAX_IMPORT_BYTES:
                raise DatasetError("Expanded ZIP exceeds the dataset size limit.")
            with pack.open(entry) as infile:
                raw=infile.read(entry.file_size+1)
            if len(raw)!=entry.file_size:
                raise DatasetError("ZIP entry size is inconsistent.")
            docs.append(parse(raw))
        if not docs:
            raise DatasetError("ZIP file does not contain any JSON files.")
        return docs


def _input_rounds(value):
    try:
        if isinstance(value,(str,os.PathLike)):
            with Path(value).open("rb") as file:
                docs=_parse_file_bytes(file.read(MAX_IMPORT_BYTES+1))
        elif isinstance(value,bytes):
            docs=_parse_file_bytes(value)
        else:
            docs=[value]
        rows=[]
        for i,doc in enumerate(docs):
            metadata={}
            if isinstance(doc,dict) and "rounds" in doc:
                if doc.get("format",FORMAT)!=FORMAT:
                    raise DatasetError("Unsupported Training Pack format.")
                metadata={key:doc.get(key) for key in ("source_origin","run_id")}
                metadata["_pack_revision"]=doc.get("schema_revision")
                metadata["_pack_provenance"]=doc.get("provenance")
                doc=_arr(doc["rounds"],"rounds")
            for row in doc if isinstance(doc,list) else [doc]:
                raw = _obj(row,"Each round")
                rows.append({**metadata, **raw, "_source_doc":i,
                             "_pack_revision":metadata.get("_pack_revision"),
                             "_pack_provenance":metadata.get("_pack_provenance")})
                if len(rows)>MAX_IMPORT_ROUNDS:
                    raise DatasetError("Dataset input exceeds the round count limit.")
        if not rows:
            raise DatasetError("The import did not contain any rounds.")
        return rows
    except DatasetError:
        raise
    except (OSError, ValueError, RecursionError, RuntimeError, NotImplementedError, zipfile.BadZipFile) as exc:
        raise DatasetError("Could not read that dataset JSON or ZIP file.") from exc


def _bad_constant(_):
    raise DatasetError("Non-finite values are not allowed in JSON.")


def _atomic_json(path, value):
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",newline="\n",delete=False,
                                         prefix=".cs2ai-dataset-",suffix=".tmp",dir=path.parent) as file:
            temp = Path(file.name)
            json.dump(value,file,indent=2,ensure_ascii=False,allow_nan=False)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp,path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def _fingerprint(value):
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def _map(value):
    if not isinstance(value, str):
        return None
    value = value.strip().lower()
    return "de_" + value.removeprefix("de_") if re.fullmatch(r"(?:de_)?[a-z0-9_]+", value) else None


def _text(value, label, *, limit=65536):
    if value is not None and (not isinstance(value, str) or len(value) > limit or "\x00" in value):
        raise DatasetError(f"Invalid {label}.")
    return value


def _num(value, label, *, lower=0, integer=True):
    if value is None:
        return None
    valid = type(value) is int if integer else type(value) in (int, float)
    if not valid or not lower <= value < (1 << 53) or not math.isfinite(value):
        raise DatasetError(f"Invalid {label}.")
    return value


def _obj(value, label):
    if not isinstance(value, dict) or any(not isinstance(k, str) for k in value):
        raise DatasetError(f"{label} must be a JSON object.")
    return value


def _arr(value, label):
    if not isinstance(value, list):
        raise DatasetError(f"{label} must be an array.")
    return value


def _tags(value, label):
    values = _arr(value, label)
    if not all(isinstance(item, str) and 0 < len(item) <= 256 for item in values):
        raise DatasetError(f"{label} must contain tag strings.")
    return values


def _safe_leaf(value):
    return value.replace("\\", "/").split("/")[-1] if value else None


def _roster_key(roster, key_group):
    """Hash a roster's verified ordered CT/T identifiers (aliases are not identities)."""
    sides = {s: [] for s in SIDES}
    for row in roster:
        side = row.get("side")
        value = next((row[k] for k in key_group if row.get(k) is not None), None)
        if side not in sides or type(value) not in (int, str):
            return None
        value = str(value).strip().casefold()
        if not value or ANON_PLAYER.fullmatch(value):
            return None
        sides[side].append(value)
    items = sides["CT"] + sides["T"]
    if len(sides["CT"]) != 5 or len(sides["T"]) != 5 or len(set(items)) != 10:
        return None
    return _fingerprint(sides)


def _roster_keys(roster):
    return {key for key in (_roster_key(roster, fields) for fields in (
        ("player_id", "id", "steamid", "steam_id", "player"),
        ("player_name", "name", "label", "player"),
    )) if key}


def _player_number(alias):
    if not isinstance(alias,str) or not ANON_PLAYER.fullmatch(alias):
        return None
    ordinal = int(alias.split("-")[-1] if "-" in alias else alias[1:])
    return ordinal if 1 <= ordinal <= 10 else None


def _alias_conflict(roster):
    seen = set()
    for row in roster:
        alias = row.get("player")
        if not isinstance(alias, str) or not ANON_PLAYER.fullmatch(alias):
            continue
        ordinal = _player_number(alias)
        if (ordinal is None or ordinal in seen
                or row.get("number", ordinal) != ordinal
                or row.get("side", "CT" if ordinal <= 5 else "T") != ("CT" if ordinal <= 5 else "T")):
            return True
        seen.add(ordinal)
    return False


PROMPT_EVIDENCE_FIELDS = frozenset((
    "tick_rate", "freeze_end_tick", "round_end_tick", "buy", "team_economy",
    "zone_timings", "zone_coverage", "utility", "first_contact", "first_damage", "first_gun_contact",
    "commitment", "plant",
    "alive_counts_at_plant",
))


def _database_artifacts(path):
    return [path, *(path.with_name(path.name + ending) for ending in ("-wal", "-shm", "-journal"))]


def _without_strokes(value):
    if isinstance(value, dict):
        return {k: _without_strokes(v) for k, v in value.items() if k != "strokes"}
    if isinstance(value, list):
        return [_without_strokes(v) for v in value]
    return value


def _normalize(row, unknown, origin, warnings):
    row = _obj(row, "Each round")
    number = _num(row.get("round_number"), "round number", lower=1)
    mode = row.get("replay_mode", "pistols")
    name = _map(row.get("map_name"))
    if number is None or mode not in MODES or name is None:
        raise DatasetError("Each round requires a map, a positive round_number, and a valid replay_mode.")
    sha = _text(row.get("demo_sha256"), "demo SHA-256", limit=64)
    if sha is not None and not SHA.fullmatch(sha):
        raise DatasetError("demo_sha256 must be 64 hexadecimal characters.")
    alias = _text(row.get("demo", row.get("demo_alias")), "demo alias", limit=255)
    fname = _safe_leaf(_text(row.get("filename_prefix") or row.get("filename"), "filename", limit=4096))
    if not fname and alias and alias.lower().endswith(".dem"):
        fname = _safe_leaf(alias)
    if not fname and alias and re.match(r"\d+-[a-f0-9]{6}", alias, re.I):
        fname = _safe_leaf(alias)
    # Paths are hints, never persisted, opened, or trusted as source files.
    alias = _safe_leaf(alias)
    fingerprint = _text(row.get("roster_fingerprint"), "roster fingerprint", limit=64)
    if fingerprint and not SHA.fullmatch(fingerprint):
        raise DatasetError("roster_fingerprint must be 64 hexadecimal characters.")
    roster = [_obj(item, "Roster player") for item in _arr(row.get("roster", []), "roster")]
    if len(roster) > 10:
        raise DatasetError("Roster can contain at most 10 players.")
    evidence = _without_strokes(_obj(row.get("evidence") or {}, "evidence"))
    for key in PROMPT_EVIDENCE_FIELDS | {"player_states"}:
        if key in row:
            evidence.setdefault(key, _without_strokes(row[key]))
    for key in ("tick_rate", "freeze_end_tick", "round_end_tick"):
        _num(evidence.get(key), key, lower=1 if key == "tick_rate" else 0)
    if (evidence.get("freeze_end_tick") is not None and evidence.get("round_end_tick") is not None
            and evidence["freeze_end_tick"] > evidence["round_end_tick"]):
        raise DatasetError("Round ends before freeze ends.")
    if not alias and not sha and not fname and not fingerprint and not _roster_keys(roster):
        raise DatasetError("Each round requires a demo alias or an identity hint.")
    annotations = []
    for raw in _arr(row.get("annotations", []), "annotations"):
        item = _obj(raw, "Annotation")
        labels = _tags(item.get("labels", []), "labels")
        exclusion = _tags(item.get("exclusions", []), "exclusions")
        custom = _tags(item.get("custom_tags", []), "custom_tags")
        labels,custom = canonical_annotation_tags(labels,custom)
        unknown.update(k for k in labels if k not in STUDIO_CODEBOOK or STUDIO_CODEBOOK[k]["category"] == "exclusion")
        unknown.update(k for k in exclusion if k not in STUDIO_CODEBOOK or STUDIO_CODEBOOK[k]["category"] != "exclusion")
        count = (len(_arr(item["strokes"], "strokes")) if "strokes" in item
                 else _num(item.get("stroke_count"), "stroke count") or 0)
        side = item.get("side")
        if side is not None and side not in (*SIDES, "BOTH"):
            raise DatasetError("Invalid annotation side.")
        players = [_text(x, "player alias", limit=256) for x in _arr(item.get("players", []), "players")]
        primary = _text(item.get("player", item.get("player_primary")), "primary player", limit=256)
        tick = _num(item.get("tick"), "annotation tick")
        scope_note = _text(item.get("scope_note"), "exclusion scope note")
        ann_players = {(_player_number(p) or p) for p in players if p is not None}
        individually_scoped = len(ann_players)==1 and isinstance(next(iter(ann_players)),int)
        if origin == "agent" and "not_lurk" in exclusion and not individually_scoped:
            broad = len(ann_players) >= 4
            message = ("Not a Lurk applies to the isolated player, not a four-or-more-player execute pack."
                       if broad else "Not a Lurk needs exactly one isolated player in the players array.")
            warnings.append(dict(code="not_lurk_pack_scope" if broad else "not_lurk_player_scope",
                                 demo=alias,map_name=name,round_number=number,tick=tick,
                                 players=players,scope_note=message))
            scope_note = scope_note or message
        states = item.get("player_states")
        if isinstance(states,dict) and states.get("status") == "observed" and status_for_player_states(states) == "partial":
            states = {**states,"status":"partial"}
        annotations.append((
            tick,
            _num(item.get("round_time_sec"), "annotation round time", integer=False, lower=-10000),
            side, _text(item.get("beat"), "beat", limit=128), primary,
            _json(players), _json(labels), _json(exclusion), _json(custom),
            _text(item.get("note"), "annotation note"), count,
            _json(_without_strokes(states)) if states is not None else None,scope_note,
        ))
    verdicts = []
    for side, raw in _obj(row.get("round_verdict", {}), "round_verdict").items():
        if side not in VERDICT_SIDES:
            raise DatasetError("Invalid round verdict side.")
        item = _obj(raw, "Round verdict")
        tactic = canonical_tag(_text(item.get("primary_tactic"), "primary tactic", limit=256))
        if tactic and tactic not in STUDIO_CODEBOOK:
            unknown.add(tactic)
        verdicts.append((side, tactic, _text(item.get("summary_note"), "summary note")))
    _json(evidence)
    return dict(sha=sha.lower() if sha else None, alias=alias, filename=fname, map_name=name,
                number=number, mode=mode, fingerprint=fingerprint.lower() if fingerprint else None,
                roster=roster, alias_conflict=_alias_conflict(roster), evidence=evidence,
                team_ct=_text(row.get("team_ct"), "CT team", limit=256),
                team_t=_text(row.get("team_t"), "T team", limit=256),
                annotations=annotations, verdicts=verdicts)


def _proof_ticks(evidence):
    """Collect exact event ticks from retained trusted evidence, not ranged interpolations."""
    known=set()
    for key in ("freeze_end_tick","round_end_tick"):
        if type(evidence.get(key)) is int:
            known.add(evidence[key])
    for key in ("first_damage","first_gun_contact","plant","commitment","utility"):
        stack=[evidence.get(key)]
        while stack:
            item=stack.pop()
            if isinstance(item,dict):
                known.update(value for field,value in item.items()
                             if field in ("tick","first_tick","last_tick") and type(value) is int)
                stack.extend(value for value in item.values() if isinstance(value,(dict,list)))
            elif isinstance(item,list):
                stack.extend(item)
    return known


_LEGACY_ROUTE_KEYS=frozenset(("route","routes","player_routes","team_routes","route_summary","pathing"))
_LEGACY_PROSE_KEYS=frozenset(("summary","analysis","narrative","raw_text","tactical_summary","player_handles"))


def _structured_zone_rows(value):
    if not isinstance(value,list):
        return []
    return [row for row in value if isinstance(row,dict)
            and row.get("side") in SIDES and isinstance(row.get("macro_lane"),str)
            and isinstance(row.get("sub_zone"),str)
            and type(row.get("first_tick")) is int and type(row.get("last_tick")) is int
            and 0<=row["first_tick"]<=row["last_tick"]<2**53]


def _legacy_content_warnings(raw,row,warnings):
    """Never translate a prose route into attested coordinates or fabricate a time."""
    payload=row["evidence"]
    route_template=payload.get("zone_timings")
    # Existing structured v2 range DTOs are fine; only actually textual routes are flagged.
    def has_route_text(value):
        return bool(value.strip()) if isinstance(value,str) else (
            any(has_route_text(item) for item in value) if isinstance(value,list) else False)
    route_text=has_route_text(route_template) or any(
        has_route_text(source.get(key)) for source in (raw,payload) for key in _LEGACY_ROUTE_KEYS)
    prose=any(isinstance(source.get(key),(str,list,dict)) and source.get(key)
              for source in (raw,payload) for key in _LEGACY_PROSE_KEYS)
    out=[]
    for flag,message in ((route_text,"Legacy route text is retained for archive review, not interpreted as a zone."),
                         (prose,"Legacy free text is excluded from clean evidence; review the original archive.")):
        if flag:
            code="legacy_route_unmapped" if message.startswith("Legacy route") else "legacy_prose_omitted"
            warnings.append(dict(code=code,demo=row["alias"],map_name=row["map_name"],
                                 round_number=row["number"],scope_note=message))
            out.append(code)
    if not row.get("revisioned"):
        for key in _LEGACY_ROUTE_KEYS|_LEGACY_PROSE_KEYS:
            if key in raw and key not in payload:
                payload[key]=_without_strokes(raw[key])
    return out


def _normalized_review(raw,row,origin,unknown):
    rev=raw["_pack_revision"] if raw["_pack_revision"] is not None else raw.get("schema_revision")
    revisioned=rev is not None
    if revisioned and (type(rev) is not int or rev != SCHEMA_REVISION):
        raise DatasetError("Unsupported Training Pack schema revision.")
    provenance=raw["_pack_provenance"]
    if provenance is None:
        provenance=raw.get("provenance")
    rubric=rub=None
    if isinstance(provenance,dict):
        rubric=provenance.get("rubric")
        rub=provenance.get("rubric_sha256")
    rubric_ok=revisioned and {"rubric":rubric,"rubric_sha256":rub}==rubric_provenance()
    claim_args={k:raw[k] for k in ("verdict_status","confidence","evidence_ticks") if k in raw}
    try:
        claim=ReviewClaim.model_validate(claim_args)
    except ValidationError as exc:
        raise DatasetError("Invalid verdict status, confidence, or evidence ticks.") from exc
    checks=[]
    unsupported_custom=any(tag not in STUDIO_CODEBOOK for ann in row["annotations"]
                           for tag in json.loads(ann[8]))
    if unknown or unsupported_custom:
        checks.append("taxonomy_unverified")
    ticks=set(claim.evidence_ticks)
    claimed_aliases=set()
    if revisioned and origin=="agent":
        if "replay_mode" not in raw or "verdict_status" not in raw:
            raise DatasetError("Revisioned agent rounds require replay_mode and verdict_status.")
        if claim.confidence is None:
            raise DatasetError("Revisioned agent output requires numeric confidence, including for abstentions.")
        if claim.verdict_status!="unverified" and (not any(tactic for _,tactic,_ in row["verdicts"]) or not claim.evidence_ticks):
            raise DatasetError("Revisioned agent verdicts require side calls and exact evidence ticks.")
        for roster_entry in row["roster"]:
            if alias_side(roster_entry.get("player"))!=roster_entry.get("side") or roster_entry.get("side") not in SIDES:
                raise DatasetError("Revisioned agent roster requires canonical aliases and sides.")
        claimed_aliases.update(entry["player"] for entry in row["roster"])
        for tick, _, side, _, primary, players, *tail in row["annotations"]:
            selected=([primary] if primary is not None else [])+json.loads(players)
            if any(alias_side(alias) is None or side in SIDES and alias_side(alias)!=side for alias in selected):
                raise DatasetError("Player alias does not match the annotation side.")
            if tick is None:
                raise DatasetError("Revisioned agent annotations require exact evidence ticks.")
            ticks.add(tick)
            claimed_aliases.update(selected)
        # Cached native state is not supplied by, nor writable by, a revisioned agent.
        row["annotations"]=[(*a[:11], None, a[12]) for a in row["annotations"]]
    return dict(revisioned=revisioned, rubric_ok=rubric_ok, confidence=claim.confidence,
                claimed_status=claim.verdict_status, claim_ticks=sorted(ticks),
                review_claim=claim.model_dump(), review_checks=checks, claimed_aliases=claimed_aliases,
                rubric_sha256=rub if rubric_ok else None)


def _review_projection(row):
    if "review_status" not in row.keys():
        return dict(verdict_status="unverified", confidence=None, review_status="needs_review",
                    quarantine_reason="legacy_review_metadata_missing", evidence_ticks=[])
    return dict(verdict_status=row["verdict_status"], confidence=row["confidence"],
                review_status=("eligible" if _review_eligible(row) else "needs_review"),
                quarantine_reason=(None if _review_eligible(row) else (_current_review_reasons(row) or ["human_signoff_required"])[0]),
                evidence_ticks=json.loads(row["evidence_ticks_json"] or "[]"))


def _current_review_reasons(row):
    if (row["quarantine_reason"] is None and not row["human_signed_off_at"]
            and row["confidence"] is None and not row["rubric_verified"]):
        return ["legacy_review_metadata_missing"]
    return review_reasons(status=row["verdict_status"], confidence=row["confidence"],
               human_signed_off=bool(row["human_signed_off_at"]), identity_ok=not row["conflict_reason"]
               and not row["demo_sha256"].startswith("quarantine:") and row["split"]!="quarantine",
               rubric_ok=_rubric_current(row), map_name=row["map_name"],
               polygon_revision=row["review_polygon_revision"], checks=json.loads(row["review_checks_json"] or "[]"))


def _rubric_current(row):
    return bool(row["rubric_verified"] and row["review_rubric_sha256"]
                and row["review_rubric_sha256"]==rubric_provenance()["rubric_sha256"])


def _review_eligible(row):
    return "review_status" in row.keys() and row["review_status"]=="eligible" and not _current_review_reasons(row)


def _eligible(row):
    return row["split"] in PRODUCTION_SPLITS and _review_eligible(row)


class DatasetStore:
    def __init__(self, path=None, *, library_path=None):
        self.library_path = Path(library_path or default_library_path()).expanduser().absolute()
        self.path = Path(path or self.library_path.with_name("datasets.sqlite3")).expanduser().absolute()
        if (self.path.resolve() == self.library_path.resolve() or self.path.name.casefold() == "library.sqlite3"
                or self.path.exists() and self.library_path.exists() and self.path.samefile(self.library_path)):
            raise DatasetError("Use a separate datasets.sqlite3, never the replay library.")

    @contextmanager
    def _db(self, *, write=False):
        if not self.path.exists() and not write:
            with closing(sqlite3.connect(":memory:")) as c:
                c.row_factory = sqlite3.Row
                c.executescript(SCHEMA)
                yield c
            return
        if write:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        target = str(self.path) if write else self.path.as_uri() + "?mode=ro"
        with closing(sqlite3.connect(target, uri=not write, timeout=10)) as c:
            c.row_factory = sqlite3.Row
            app = c.execute("PRAGMA application_id").fetchone()[0]
            if app != APP_ID and (not write or app or c.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' LIMIT 1").fetchone()):
                raise DatasetError("The selected file is not a CS2.AI dataset database.")
            c.execute("PRAGMA foreign_keys=ON")
            if write:
                c.execute("PRAGMA journal_mode=WAL")
                c.execute("PRAGMA synchronous=NORMAL")
                if app != APP_ID:
                    c.executescript(f"BEGIN IMMEDIATE;\n{SCHEMA}\nPRAGMA application_id={APP_ID};\nCOMMIT;")
                c.execute("BEGIN IMMEDIATE")
            else:
                c.execute("BEGIN")
            with c:
                version = c.execute("PRAGMA user_version").fetchone()[0]
                if version > SCHEMA_VERSION:
                    raise DatasetError("This dataset requires a newer CS2.AI release.")
                if write and version < 1:
                    self._upgrade_evidence_flags(c)
                if write and version < 2:
                    self._upgrade_round_keys(c)
                if write and version < 3:
                    if not self._has_column(c,"annotation_set_rounds","quarantine_dismissed"):
                        c.execute("""ALTER TABLE annotation_set_rounds ADD COLUMN quarantine_dismissed
                                     INTEGER NOT NULL DEFAULT 0 CHECK(quarantine_dismissed IN (0,1))""")
                    c.execute("PRAGMA user_version=3")
                if write and version < 4:
                    for key, descriptor in REVIEW_COLUMNS.items():
                        if not self._has_column(c, "annotation_set_rounds", key):
                            c.execute(f"ALTER TABLE annotation_set_rounds ADD COLUMN {key} {descriptor}")
                    c.execute("PRAGMA user_version=4")
                yield c

    def _upgrade_evidence_flags(self,c):
        """Only additive writes, and only to this known separate dataset database."""
        if "evidence_flags_json" not in {r["name"] for r in c.execute("PRAGMA table_info(rounds)")}:
            c.execute("ALTER TABLE rounds ADD COLUMN evidence_flags_json TEXT")
        if "scope_note" not in {r["name"] for r in c.execute("PRAGMA table_info(annotations)")}:
            c.execute("ALTER TABLE annotations ADD COLUMN scope_note TEXT")
        c.execute("""CREATE INDEX IF NOT EXISTS idx_set_rounds_demo
                     ON annotation_set_rounds(demo_sha256,round_number,replay_mode)""")
        keys=c.execute("SELECT demo_sha256,round_number,replay_mode FROM rounds").fetchall()
        self._recompute_flags(c,keys)
        c.execute("PRAGMA user_version=1")

    @staticmethod
    def _upgrade_round_keys(c):
        if "import_fingerprint" not in {r["name"] for r in c.execute("PRAGMA table_info(annotation_set_rounds)")}:
            # Membership and verdict constraints must become mode-aware; recreate
            # their indexes/constraints and copy every row in one transaction.
            for table in ("annotation_set_rounds","round_verdicts"):
                c.execute(f"ALTER TABLE {table} RENAME TO old_{table}")
                ddl=SCHEMA.split(f"CREATE TABLE IF NOT EXISTS {table} (",1)[1].split(");",1)[0]
                c.execute(f"CREATE TABLE {table} ({ddl})")
            c.execute("""INSERT INTO annotation_set_rounds(set_id,demo_sha256,round_number,replay_mode)
                         SELECT set_id,demo_sha256,round_number,replay_mode FROM old_annotation_set_rounds""")
            c.execute("""INSERT INTO round_verdicts
                         SELECT v.*,COALESCE(s.replay_mode,'pistols') FROM old_round_verdicts v
                         LEFT JOIN old_annotation_set_rounds s USING(set_id,demo_sha256,round_number)""")
            c.execute("DROP TABLE old_round_verdicts")
            c.execute("DROP TABLE old_annotation_set_rounds")
            c.execute("""CREATE INDEX IF NOT EXISTS idx_set_rounds_demo
                         ON annotation_set_rounds(demo_sha256,round_number,replay_mode)""")
        if "replay_mode" not in {r["name"] for r in c.execute("PRAGMA table_info(annotations)")}:
            for name in ("replay_mode","source_origin","run_id"):
                c.execute(f"ALTER TABLE annotations ADD COLUMN {name} TEXT")
            c.execute("""UPDATE annotations AS a SET replay_mode=COALESCE((
                SELECT s.replay_mode FROM annotation_set_rounds s
                WHERE s.set_id=a.set_id AND s.demo_sha256=a.demo_sha256 AND s.round_number=a.round_number
            ),'pistols')""")
        c.execute("PRAGMA user_version=2")

    @staticmethod
    def _round_flags(c,row):
        key = (row["demo_sha256"],row["round_number"],row["replay_mode"])
        mode_filter = "AND a.replay_mode=s.replay_mode" if any(
            r["name"]=="replay_mode" for r in c.execute("PRAGMA table_info(annotations)")) else ""
        observed = c.execute(f"""
            SELECT a.tick,a.player_states_json FROM annotations a JOIN annotation_set_rounds s
              USING (set_id,demo_sha256,round_number)
            WHERE a.demo_sha256=? AND a.round_number=? AND s.replay_mode=?
              AND a.player_states_json IS NOT NULL {mode_filter}
        """, key)
        states = [{"tick":r["tick"],"player_states":json.loads(r["player_states_json"])} for r in observed]
        return evidence_flags(json.loads(row["evidence_json"] or "{}"),states,
                              zones_attested=has_zone_timings(row["map_name"]))

    def _recompute_flags(self,c,keys):
        for key in keys:
            row=c.execute("""SELECT r.*,d.map_name FROM rounds r JOIN demos d USING(demo_sha256)
                            WHERE r.demo_sha256=? AND r.round_number=? AND r.replay_mode=?""",tuple(key)).fetchone()
            if row is not None:
                flags=self._round_flags(c,row)
                c.execute("""UPDATE rounds SET evidence_flags_json=?
                              WHERE demo_sha256=? AND round_number=? AND replay_mode=?""",(_json(flags),*key))

    def _project_flags(self,c,row):
        data=row["evidence_flags_json"] if "evidence_flags_json" in row.keys() else None
        return json.loads(data) if data else self._round_flags(c,row)

    def init_db(self):
        with self._db(write=True):
            pass

    @contextmanager
    def _library(self):
        if not self.library_path.is_file():
            yield None
            return
        with closing(sqlite3.connect(self.library_path.as_uri() + "?mode=ro", uri=True, timeout=5)) as c:
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA query_only=ON")
            c.execute("BEGIN")
            has_demos = c.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='demos'").fetchone()
            yield c if has_demos else None

    @staticmethod
    def _candidate_rosters(c, lib, name, number, wanted):
        result = set()
        for row in c.execute("""
            SELECT r.demo_sha256,r.roster_json FROM rounds r JOIN demos d USING(demo_sha256)
             WHERE d.map_name=? AND r.round_number=? AND r.roster_json IS NOT NULL
               AND r.demo_sha256 NOT LIKE 'quarantine:%'
        """, (name, number)):
            if wanted & _roster_keys(json.loads(row["roster_json"])):
                result.add(row["demo_sha256"])
        if lib is not None and lib.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='parsed_evidence'").fetchone():
            from .scout_studio import _round_for
            for row in lib.execute("""
                SELECT e.demo_sha256,e.payload FROM parsed_evidence e JOIN demos d USING(demo_sha256)
                 WHERE LOWER(d.map_name) IN (?,?) AND e.evidence_version=2 AND e.codec='zlib-json-v1'
                 ORDER BY e.analyzed_at DESC
             """, (name, name.removeprefix("de_"))):
                if row["demo_sha256"] in result:
                    continue
                try:
                    dto = _round_for({"evidence": json.loads(zlib.decompress(row["payload"]))}, number)
                    if dto and wanted & _roster_keys(dto["roster"]):
                        result.add(row["demo_sha256"])
                except (ValueError, TypeError, KeyError, zlib.error):
                    continue
        return result

    def _resolve(self, c, lib, row):
        sha, name, fname = row["sha"], row["map_name"], row["filename"]
        if row["alias_conflict"]:
            return None, "invalid_player_aliases"
        if sha:
            known = c.execute("SELECT map_name FROM demos WHERE demo_sha256=?", (sha,)).fetchone()
            if not known and lib is not None:
                known = lib.execute("SELECT map_name FROM demos WHERE demo_sha256=?", (sha,)).fetchone()
            if known and known[0] and _map(known[0]) != name:
                return None, "digest_map_conflict"
            return sha, None
        pref = fname[:8].casefold() if fname and len(fname) >= 8 else None
        by_prefix = set()
        if pref:
            by_prefix.update(rec[0] for rec in c.execute("""
                 SELECT demo_sha256 FROM demos WHERE map_name=? AND lower(filename_prefix)=?
                 AND demo_sha256 NOT LIKE 'quarantine:%'
            """, (name, pref)))
            if lib is not None and lib.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='demo_files'").fetchone():
                by_prefix.update(rec[0] for rec in lib.execute("""
                    SELECT d.demo_sha256 FROM demos d JOIN demo_files f
                      ON d.demo_sha256 IN (f.current_sha256, f.last_analyzed_sha256)
                    WHERE LOWER(d.map_name) IN (?,?) AND lower(substr(f.filename,1,8))=?
                """, (name, name.removeprefix("de_"), pref)))
        wanted = _roster_keys(row["roster"])
        if row["fingerprint"]:
            wanted.add(row["fingerprint"])
        by_roster = self._candidate_rosters(c, lib, name, row["number"], wanted) if wanted else set()
        if by_prefix and by_roster and len(by_prefix & by_roster) != 1:
            return None, "ambiguous_or_conflicting_identity"
        result = by_prefix & by_roster if by_prefix and by_roster else by_prefix or by_roster
        if len(result) == 1:
            return next(iter(result)), None
        return None, "ambiguous_identity" if result else "unresolved_identity"

    def _native_review_source(self, lib, sha, number, mode, map_name):
        """Read one local retained native projection; never use imported evidence as proof."""
        from .scout_studio import _round_for, _RoundAliases, _summary
        if lib is None or not SHA.fullmatch(sha) or not lib.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='parsed_evidence'").fetchone():
            return None
        rows=lib.execute("""SELECT coverage_key,payload FROM parsed_evidence
                          WHERE demo_sha256=? AND evidence_version=2 AND codec='zlib-json-v1'
                            AND length(payload)<=33554432
                            AND (coverage_key=? OR coverage_key LIKE ?)
                          ORDER BY analyzed_at DESC,evidence_id DESC LIMIT 8""",
                         (sha,mode,mode+":%"))
        for saved in rows:
            try:
                decoder=zlib.decompressobj()
                raw=decoder.decompress(saved["payload"],128*1024*1024)
                if not decoder.eof or decoder.unused_data:
                    continue
                src={"evidence":json.loads(raw),"coverage_key":saved["coverage_key"]}
                dto=_round_for(src,number)
                if not dto or dto["map_name"]!=map_name:
                    continue
                aliases=_RoundAliases(dto["roster"])
                summary=_summary(src,dto,aliases)
                ticks=_proof_ticks(summary)
                ticks.update(m["tick"] for m in dto.get("moments", [])
                             if isinstance(m,dict) and type(m.get("tick")) is int)
                ticks.update(frame[0] for frame in dto.get("frames", [])
                             if isinstance(frame,(list,tuple)) and len(frame)==2 and type(frame[0]) is int)
                roster=aliases.anonymous_roster()
                return summary,roster,ticks,hashlib.sha256(raw).hexdigest()
            except (ValueError,TypeError,KeyError,zlib.error):
                continue
        return None

    def import_json(self, path_or_payload, set_id, origin, model_or_version=None, dry_run=False, conflict_mode="quarantine_dupes"):
        if not isinstance(set_id, str) or not SET_ID.fullmatch(set_id):
            raise DatasetError("Set ID must be 1–96 letters, numbers, dots, hyphens, or underscores.")
        if origin not in ORIGINS or type(dry_run) is not bool:
            raise DatasetError("Choose a valid origin and dry-run option.")
        model_or_version = _text(model_or_version, "model or version", limit=256)
        if conflict_mode not in CONFLICT_MODES:
            raise DatasetError("Choose a valid duplicate handling policy.")
        if conflict_mode=="replace_set_rounds" and origin=="human":
            raise DatasetError("Replace is not available for human ground truth sets.")
        rows=_input_rounds(path_or_payload)
        unknown,warnings=set(),[]
        normalized=[]
        for raw in rows:
            row_unknown=set()
            row=_normalize(raw,row_unknown,origin,warnings)
            unknown.update(row_unknown)
            row.update(_normalized_review(raw,row,origin,row_unknown))
            row["review_checks"].extend(_legacy_content_warnings(raw,row,warnings))
            row.update({key:_text(raw.get(key),key,limit=256) for key in ("source_origin","run_id")})
            row["annotation_provenance"]=[
                tuple(_text(a.get(k,row.get(k)),k,limit=256) for k in ("source_origin","run_id"))
                for a in raw.get("annotations",[])
            ]
            row["_source_doc"]=raw["_source_doc"]
            normalized.append(row)
        summary=dict(set_id=set_id,origin=origin,conflict_mode=conflict_mode,rounds_processed=len(rows),
                     rounds_imported=0,rounds_quarantined=0,identity_quarantined_rounds=0,
                     rounds_repeated=0,duplicate_keys=[],annotations_written=0,verdicts_written=0,
                     unknown_tags=sorted(unknown),quarantined_rounds=[],alias_conflicts=[],
                     validation_warnings=warnings,dry_run=dry_run,
                     needs_review_count=0,needs_review_rounds=[])
        with self._db(write=not dry_run) as c, self._library() as lib:
            old = c.execute("SELECT origin FROM annotation_sets WHERE set_id=?", (set_id,)).fetchone()
            if old and old[0] != origin:
                raise DatasetError("That set ID belongs to a different origin. Choose a new set ID.")
            resolved = [(row, *self._resolve(c, lib, row)) for row in normalized]
            aliases,maps = defaultdict(set),defaultdict(set)
            for row, sha, _ in resolved:
                if sha:
                    maps[sha].add(row["map_name"])
                if sha and row["alias"]:
                    aliases[(row["_source_doc"],row["alias"])].add(sha)
            now = datetime.now(timezone.utc).isoformat()
            if not dry_run:
                c.execute("""
                    INSERT INTO annotation_sets VALUES(?,?,?,?,?)
                     ON CONFLICT(set_id) DO UPDATE SET model_or_version=
                       COALESCE(excluded.model_or_version, annotation_sets.model_or_version)
                """, (set_id, set_id, origin, model_or_version, now))
            seen,affected,accepted = {},set(),set()
            for row, sha, reason in resolved:
                alias, n, mode, name = row["alias"], row["number"], row["mode"], row["map_name"]
                entry = dict(demo=alias, map_name=name, round_number=n)
                if sha and len(maps[sha])>1:
                    sha,reason=None,"digest_map_conflict"
                if alias and len(aliases[(row["_source_doc"],alias)]) > 1:
                    sha, reason = None, "alias_maps_to_multiple_demos"
                if reason in ("alias_maps_to_multiple_demos", "invalid_player_aliases", "digest_map_conflict",
                              "ambiguous_identity", "ambiguous_or_conflicting_identity"):
                    summary["alias_conflicts"].append({**entry, "reason": reason})
                if not sha:
                    # Scope unresolved identities to one set/round so an export-local
                    # "Demo-1" cannot merge into another set or leak into scoring.
                    sha = "quarantine:" + _fingerprint([
                        set_id, alias, name, n, mode, row["sha"], row["filename"], row["fingerprint"],
                    ])
                if (reason and alias and ANON_DEMO.fullmatch(alias) and row["sha"] is None):
                    summary["validation_warnings"].append({
                        **entry,"code":"anonymized_demo_unlinked","replay_mode":mode,
                        "scope_note":("This demo alias is local to the export. To link the round to replay overlays "
                                      "and evaluations, include the recording's demo_sha256 or a unique filename_prefix "
                                      "for this map, then re-import. The original labels are retained as Unlinked."),
                    })
                key = (sha,n,mode)
                fingerprint=_fingerprint([row[k] for k in (
                    "map_name","source_origin","run_id","evidence","roster","annotations","verdicts","annotation_provenance"
                )])
                if row["revisioned"]:
                    fingerprint=_fingerprint([fingerprint,row["review_claim"],row["rubric_ok"]])
                if key in seen:
                    prior=seen[key]
                else:
                    member=c.execute("""SELECT * FROM annotation_set_rounds
                                         WHERE set_id=? AND demo_sha256=? AND round_number=? AND replay_mode=?""",
                                     (set_id,*key)).fetchone()
                    prior=None if member is None else (
                        member["import_fingerprint"] if "import_fingerprint" in member.keys() else None)
                    if member is not None and prior is None:
                        prior=self._legacy_fingerprint(c,set_id,key,row,fingerprint)
                if key in seen and conflict_mode=="reject":
                    raise DatasetError("The input has duplicate entries for the same dataset round.")
                if prior==fingerprint:
                    summary["rounds_repeated"]+=1
                    seen[key]=prior
                    continue
                if prior is not None:
                    duplicate={**entry,"demo_sha256":sha,"replay_mode":mode,"source_origin":row["source_origin"],
                               "run_id":row["run_id"],"action":conflict_mode}
                    summary["duplicate_keys"].append(duplicate)
                    if conflict_mode=="reject":
                        raise DatasetError("The input has duplicate entries for the same dataset round.")
                    if conflict_mode=="quarantine_dupes":
                        sha="quarantine:"+_fingerprint(["duplicate",set_id,*key,fingerprint])
                        reason="duplicate_set_round"
                        summary["rounds_quarantined"]+=1
                        stable=c.execute("""SELECT 1 FROM annotation_set_rounds
                                             WHERE set_id=? AND demo_sha256=? AND round_number=? AND replay_mode=?""",
                                         (set_id,sha,n,mode)).fetchone()
                        summary["quarantined_rounds"].append({**duplicate,"demo_sha256":sha,"reason":reason})
                        if stable or (sha,n,mode) in seen:
                            summary["rounds_repeated"]+=1
                            continue
                        seen[(sha,n,mode)]=fingerprint
                if reason!="duplicate_set_round":
                    seen[key]=fingerprint
                    accepted.add(key)
                    if reason:
                        summary["identity_quarantined_rounds"]+=1
                        summary["quarantined_rounds"].append({**entry,"demo_sha256":sha,"replay_mode":mode,"reason":reason})
                summary["annotations_written"] += len(row["annotations"])
                summary["verdicts_written"] += len(row["verdicts"])
                checks=list(row["review_checks"])
                if row["revisioned"]:
                    native=self._native_review_source(lib,sha,n,mode,name) if reason is None else None
                    if native is None or not native[2].issuperset(row["claim_ticks"]):
                        checks.append("evidence_ticks_unverified")
                    if native is not None and not {p["player"] for p in native[1]}.issuperset(row["claimed_aliases"]):
                        checks.append("player_alias_not_retained")
                review = review_reasons(status=row["claimed_status"], confidence=row["confidence"],
                                        human_signed_off=False, identity_ok=reason is None,
                                        rubric_ok=row["rubric_ok"], map_name=name, polygon_revision=None,
                                        checks=checks)
                summary["needs_review_count"]+=1
                summary["needs_review_rounds"].append({**entry,"demo_sha256":sha,"replay_mode":mode,
                                                       "review_status":"needs_review","review_reasons":review})
                if dry_run:
                    continue
                fname = row["filename"]
                # A quarantined identity is never even indexed as a match candidate.
                c.execute("""
                    INSERT INTO demos VALUES(?,?,?,?,?,?,?) ON CONFLICT(demo_sha256) DO UPDATE SET
                       filename_prefix=COALESCE(demos.filename_prefix,excluded.filename_prefix),
                       team_ct=COALESCE(demos.team_ct,excluded.team_ct),
                       team_t=COALESCE(demos.team_t,excluded.team_t)
                """, (sha, alias, fname[:8].casefold() if fname else None, name, row["team_ct"], row["team_t"], now))
                e = {} if row["revisioned"] and origin=="agent" else row["evidence"]
                affected.add((sha,n,mode))
                c.execute("""
                    INSERT INTO rounds (demo_sha256,round_number,replay_mode,tick_rate,freeze_end_tick,
                                        round_end_tick,evidence_json,roster_json) VALUES(?,?,?,?,?,?,?,?)
                    ON CONFLICT(demo_sha256,round_number,replay_mode) DO UPDATE SET
                        tick_rate=COALESCE(rounds.tick_rate,excluded.tick_rate),
                        freeze_end_tick=COALESCE(rounds.freeze_end_tick,excluded.freeze_end_tick),
                        round_end_tick=COALESCE(rounds.round_end_tick,excluded.round_end_tick),
                        evidence_json=COALESCE(rounds.evidence_json,excluded.evidence_json),
                        roster_json=COALESCE(rounds.roster_json,excluded.roster_json)
                """, (sha,n,mode,e.get("tick_rate"),e.get("freeze_end_tick"),e.get("round_end_tick"),
                      _json(e) if e else None,_json(row["roster"]) if row["roster"] else None))
                c.execute("""
                    INSERT INTO annotation_set_rounds
                      (set_id,demo_sha256,round_number,replay_mode,source_origin,run_id,import_fingerprint,conflict_reason)
                    VALUES(?,?,?,?,?,?,?,?)
                    ON CONFLICT(set_id,demo_sha256,round_number,replay_mode) DO UPDATE SET
                      source_origin=excluded.source_origin,run_id=excluded.run_id,import_fingerprint=excluded.import_fingerprint,
                      conflict_reason=excluded.conflict_reason,quarantine_dismissed=0
                """, (set_id,sha,n,mode,row["source_origin"],row["run_id"],fingerprint,reason))
                c.execute("""UPDATE annotation_set_rounds SET verdict_status=?,confidence=?,review_status='needs_review',
                             quarantine_reason=?,review_checks_json=?,rubric_verified=?,review_rubric_sha256=?,
                             review_polygon_revision=NULL,
                             review_source_fingerprint=NULL,human_signed_off_at=NULL,claimed_verdict_status=?,evidence_ticks_json=?
                             WHERE set_id=? AND demo_sha256=? AND round_number=? AND replay_mode=?""",
                          ("inferred" if row["claimed_status"]=="inferred" else "unverified",
                           row["confidence"],review[0],_json(checks),int(row["rubric_ok"]),row["rubric_sha256"],
                           row["claimed_status"],
                           _json(row["claim_ticks"]),set_id,sha,n,mode))
                c.execute("INSERT OR IGNORE INTO dataset_splits VALUES(?,?,?,0)",
                          (sha,n,"quarantine" if reason else "unassigned"))
                for table in ("annotations","round_verdicts"):
                    c.execute(f"DELETE FROM {table} WHERE set_id=? AND demo_sha256=? AND round_number=? AND replay_mode=?", (set_id,sha,n,mode))
                c.executemany("""
                    INSERT INTO annotations (set_id,demo_sha256,round_number,tick,round_time_sec,side,beat,
                     player_primary,players_json,labels_json,exclusions_json,custom_tags_json,note,stroke_count,
                     player_states_json,scope_note,replay_mode,source_origin,run_id)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """, [(set_id,sha,n,*item,mode,*provenance)
                      for item,provenance in zip(row["annotations"],row["annotation_provenance"])])
                c.executemany("INSERT INTO round_verdicts VALUES(?,?,?,?,?,?,?)",
                              [(set_id,sha,n,*item,mode) for item in row["verdicts"]])
            if not dry_run:
                self._recompute_flags(c,affected)
        summary["rounds_imported"]=len(accepted)
        return summary

    def _legacy_fingerprint(self,c,set_id,key,row,fingerprint):
        attrs=("tick","round_time_sec","side","beat","player_primary","players_json","labels_json",
               "exclusions_json","custom_tags_json","note","stroke_count","player_states_json","scope_note")
        got=[tuple(a[k] if k in a.keys() else None for k in attrs) for a in self._annotation_rows(c,(set_id,*key))]
        actual=sorted(tuple(v) for v in self._verdict_rows(c,(set_id,*key)))
        matching=sorted(map(_json,got))==sorted(map(_json,row["annotations"])) and actual==sorted(row["verdicts"])
        evidence=c.execute("SELECT evidence_json,roster_json FROM rounds WHERE demo_sha256=? AND round_number=? AND replay_mode=?",key).fetchone()
        matching=matching and evidence is not None and json.loads(evidence[0] or "{}")==row["evidence"] and json.loads(evidence[1] or "[]")==row["roster"]
        if matching and not any((row["source_origin"],row["run_id"],*(
                value for pair in row["annotation_provenance"] for value in pair))):
            return fingerprint
        return "legacy"

    @staticmethod
    def _has_column(c,table,column):
        return any(row["name"]==column for row in c.execute(f"PRAGMA table_info({table})"))

    def _quarantine_stats(self,c,set_id):
        dismissed=("r.quarantine_dismissed" if self._has_column(c,"annotation_set_rounds","quarantine_dismissed")
                   else "0")
        explicit=("r.conflict_reason" if self._has_column(c,"annotation_set_rounds","conflict_reason")
                  else "NULL")
        rows=c.execute(f"""
            SELECT ({dismissed}) AS dismissed,
                   COALESCE({explicit},CASE WHEN r.demo_sha256 LIKE 'quarantine:%'
                          THEN 'legacy_unresolved_identity' ELSE 'manual_quarantine' END) AS reason,
                   count(*) AS total,
                   sum(CASE WHEN r.demo_sha256 LIKE 'quarantine:%' THEN 1 ELSE 0 END) AS synthetic
              FROM annotation_set_rounds r JOIN dataset_splits q USING(demo_sha256,round_number)
             WHERE r.set_id=? AND q.split='quarantine' GROUP BY 1,2
        """,(set_id,))
        stats=dict(active=0,dismissed=0,total=0,alias_conflicts=0,reasons={},
                   duplicate_quarantine_count=0,dismissed_duplicate_quarantine_count=0,
                   unresolved_identity_count=0)
        alias_reasons={"alias_maps_to_multiple_demos","invalid_player_aliases","digest_map_conflict",
                       "ambiguous_identity","ambiguous_or_conflicting_identity"}
        for row in rows:
            count,reason=row["total"],row["reason"]
            stats["total"]+=count
            stats["dismissed" if row["dismissed"] else "active"]+=count
            if reason in alias_reasons:
                stats["alias_conflicts"]+=count
            if reason=="duplicate_set_round":
                key=("dismissed_duplicate_quarantine_count" if row["dismissed"] else "duplicate_quarantine_count")
                stats[key]+=count
            else:
                stats["unresolved_identity_count"]+=row["synthetic"]
            stats["reasons"][reason]=stats["reasons"].get(reason,0)+count
        return stats

    def list_sets(self):
        with self._db() as c:
            sets=[]
            for row in c.execute("""
                SELECT s.*,
                    (SELECT count(*) FROM annotation_set_rounds r WHERE r.set_id=s.set_id) AS round_count,
                    (SELECT count(*) FROM annotations a WHERE a.set_id=s.set_id) AS annotation_count
                FROM annotation_sets s ORDER BY s.set_id
            """):
                stats=self._quarantine_stats(c,row["set_id"])
                needs_review=(c.execute("""SELECT count(*) FROM annotation_set_rounds
                                           WHERE set_id=? AND review_status='needs_review'""",
                                        (row["set_id"],)).fetchone()[0]
                              if self._has_column(c,"annotation_set_rounds","review_status") else row["round_count"])
                sets.append(dict(row,needs_review_count=needs_review,usable_rounds=row["round_count"]-stats["total"],
                                 quarantined_rounds=stats["total"],quarantine_count=stats["active"],
                                 dismissed_quarantine_count=stats["dismissed"],
                                 alias_conflict_count=stats["alias_conflicts"],
                                 duplicate_quarantine_count=stats["duplicate_quarantine_count"],
                                 dismissed_duplicate_quarantine_count=stats["dismissed_duplicate_quarantine_count"],
                                 unresolved_identity_count=stats["unresolved_identity_count"]))
            return sets

    def inspect_set(self,set_id):
        """Counts by exact set ID; these are diagnostics, never changes to the library."""
        if not isinstance(set_id,str) or not SET_ID.fullmatch(set_id):
            raise DatasetError("Choose a valid dataset set.")
        with self._db() as c:
            row=c.execute("SELECT set_id,origin FROM annotation_sets WHERE set_id=?",(set_id,)).fetchone()
            if row is None:
                raise DatasetError("Dataset set not found.")
            counts={}
            for name,query in {
                "demos":"SELECT count(DISTINCT demo_sha256) FROM annotation_set_rounds WHERE set_id=?",
                "rounds":"SELECT count(*) FROM annotation_set_rounds WHERE set_id=?",
                "round_verdicts":"SELECT count(*) FROM round_verdicts WHERE set_id=?",
                "annotations":"SELECT count(*) FROM annotations WHERE set_id=?",
                "dataset_splits":"""SELECT count(*) FROM dataset_splits q WHERE EXISTS (
                    SELECT 1 FROM annotation_set_rounds r WHERE r.set_id=?
                    AND r.demo_sha256=q.demo_sha256 AND r.round_number=q.round_number)""",
            }.items():
                counts[name]=c.execute(query,(set_id,)).fetchone()[0]
            stats=self._quarantine_stats(c,set_id)
            return dict(row,counts=counts,quarantine=stats,usable_rounds=counts["rounds"]-stats["total"])

    def set_split(self, demo_sha256, round_number, split, *, locked_by_human=None):
        if split not in SPLITS or (locked_by_human is not None and type(locked_by_human) is not bool):
            raise DatasetError("Choose a valid split and lock option.")
        if not isinstance(demo_sha256, str) or (demo_sha256.startswith("quarantine:") and split != "quarantine"):
            raise DatasetError("Unresolved rounds must be re-imported with verified identity before assigning a split.")
        n = _num(round_number, "round number", lower=1)
        with self._db(write=True) as c:
            target = c.execute("SELECT * FROM dataset_splits WHERE demo_sha256=? AND round_number=?",
                               (demo_sha256,n)).fetchone()
            if target is None:
                raise DatasetError("Dataset round not found.")
            if split in PRODUCTION_SPLITS and c.execute(
                    """SELECT 1 FROM dataset_splits WHERE demo_sha256=? AND round_number!=?
                       AND split IN ('train_fewshot','golden_eval') AND split!=?""",
                    (demo_sha256,n,split)).fetchone():
                raise DatasetError("Rounds from the same recording cannot span train and evaluation splits.")
            if target["locked_by_human"] and target["split"] != split and locked_by_human is not False:
                raise DatasetError("That round is locked. Explicitly unlock it first.")
            locked = target["locked_by_human"] if locked_by_human is None else int(locked_by_human)
            c.execute("UPDATE dataset_splits SET split=?,locked_by_human=? WHERE demo_sha256=? AND round_number=?",
                      (split,locked,demo_sha256,n))
            if split=="quarantine" and target["split"]!=split:
                c.execute("""UPDATE annotation_set_rounds SET quarantine_dismissed=0
                             WHERE demo_sha256=? AND round_number=?""",(demo_sha256,n))
        return dict(demo_sha256=demo_sha256, round_number=n, split=split, locked_by_human=bool(locked))

    def clear_quarantine(self, set_id=None, *, conflict_reason="duplicate_set_round"):
        """Dismiss the requested marker type, duplicates by default; never remove labels."""
        if conflict_reason not in ("duplicate_set_round","unresolved_identity"):
            raise DatasetError("Choose a supported quarantine conflict type.")
        if set_id is not None and (not isinstance(set_id,str) or not SET_ID.fullmatch(set_id)):
            raise DatasetError("Choose a valid dataset set.")
        result=dict(markers_cleared=0,rounds_cleared=0,annotations_cleared=0,verdicts_cleared=0)
        if not self.path.exists():
            return result
        with self._db(write=True) as c:
            result["markers_cleared"]=c.execute("""
                UPDATE annotation_set_rounds AS r SET quarantine_dismissed=1
                 WHERE quarantine_dismissed=0 AND (? IS NULL OR r.set_id=?)
                   AND r.conflict_reason=?
                   AND EXISTS (SELECT 1 FROM dataset_splits q
                      WHERE q.demo_sha256=r.demo_sha256 AND q.round_number=r.round_number
                        AND q.split='quarantine')
            """,(set_id,set_id,conflict_reason)).rowcount
        return result

    def _backup_locked(self):
        """Copy committed pages, including WAL, while another connection holds the writer lock."""
        timestamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
        file_id, filename=tempfile.mkstemp(prefix=f"{self.path.name}.{timestamp}.",suffix=".bak",dir=self.path.parent)
        os.close(file_id)
        backup=Path(filename)
        try:
            uri=self.path.as_uri()+"?mode=ro"
            with closing(sqlite3.connect(uri,uri=True,timeout=10)) as src,                     closing(sqlite3.connect(backup,timeout=10)) as dest:
                src.backup(dest)
                dest.execute("PRAGMA journal_mode=DELETE")
                if (dest.execute("PRAGMA application_id").fetchone()[0]!=APP_ID
                        or dest.execute("PRAGMA quick_check").fetchall()!=[("ok",)]):
                    raise DatasetError("Could not verify the training data backup.")
            with backup.open("rb+") as file:
                os.fsync(file.fileno())
            if os.name!="nt":
                dir_fd=os.open(backup.parent,os.O_RDONLY)
                try:
                    os.fsync(dir_fd)
                finally:
                    os.close(dir_fd)
            return backup
        except BaseException:
            backup.unlink(missing_ok=True)
            raise

    def reset_training_data(self):
        """Snapshot the separate dataset DB before clearing its training tables."""
        result=dict(reset=False,backup_filename=None,backup_path=None,sets_cleared=0,rounds_cleared=0)
        if not self.path.exists():
            return result
        # _db takes BEGIN IMMEDIATE before the snapshot. Competing imports cannot
        # land after that snapshot and before the deletes (nor before commit).
        with self._db(write=True) as c:
            sets=c.execute("SELECT count(*) FROM annotation_sets").fetchone()[0]
            rounds=c.execute("SELECT count(*) FROM annotation_set_rounds").fetchone()[0]
            backup=self._backup_locked()
            c.execute("DELETE FROM annotation_sets")
            c.execute("DELETE FROM demos")
            c.execute("DELETE FROM sqlite_sequence WHERE name='annotations'")
        return dict(reset=True,backup_filename=backup.name,backup_path=str(backup),
                    sets_cleared=sets,rounds_cleared=rounds)

    def delete_set(self, set_id):
        with self._db(write=True) as c:
            affected = c.execute("""SELECT demo_sha256,round_number,replay_mode FROM annotation_set_rounds
                                    WHERE set_id=?""",(set_id,)).fetchall()
            removed = c.execute("DELETE FROM annotation_sets WHERE set_id=?", (set_id,)).rowcount > 0
            if removed:
                # Retain identity/evidence used by other sets or split assignments.
                c.execute("""DELETE FROM demos WHERE demo_sha256 LIKE 'quarantine:%'
                             AND NOT EXISTS (SELECT 1 FROM annotation_set_rounds x
                                             WHERE x.demo_sha256=demos.demo_sha256)
                             AND NOT EXISTS (SELECT 1 FROM dataset_splits s
                                  WHERE s.demo_sha256=demos.demo_sha256 AND s.locked_by_human=1)""")
                self._recompute_flags(c,affected)
            return removed

    def delete_demo(self, demo_sha256):
        with self._db(write=True) as c:
            return c.execute("DELETE FROM demos WHERE demo_sha256=?", (demo_sha256,)).rowcount > 0

    def _review_revision(self,c,row):
        key=tuple(row[k] for k in ("set_id","demo_sha256","round_number","replay_mode"))
        tracked=[row[k] if k in row.keys() else None for k in
                 ("import_fingerprint","confidence","human_signed_off_at","split")]
        return _fingerprint([key,tracked,[self._annotation_dto(a) for a in self._annotation_rows(c,key)],
                             [tuple(v) for v in self._verdict_rows(c,key)]])

    def record_human_review(self, set_id, demo_sha256, round_number, replay_mode, *,
                            confidence=None, review_revision=None):
        """Record the confirmation from the authenticated, nonce-gated Studio review UI."""
        if not isinstance(set_id,str) or not SET_ID.fullmatch(set_id):
            raise DatasetError("Choose a valid dataset set.")
        if not isinstance(demo_sha256,str) or not SHA.fullmatch(demo_sha256) or replay_mode not in MODES:
            raise DatasetError("A linked dataset recording and replay mode are required for review.")
        n=_num(round_number,"round number",lower=1)
        try:
            checked=ReviewClaim(confidence=confidence).confidence
        except ValidationError as exc:
            raise DatasetError("Confidence must be a number between zero and one.") from exc
        demo_sha256=demo_sha256.lower()
        key=(set_id,demo_sha256,n,replay_mode)
        with self._db(write=True) as c, self._library() as lib:
            row=c.execute("""SELECT x.*,d.map_name,s.split FROM annotation_set_rounds x
                         JOIN demos d USING(demo_sha256)
                         JOIN dataset_splits s USING(demo_sha256,round_number)
                         WHERE x.set_id=? AND x.demo_sha256=? AND x.round_number=? AND x.replay_mode=?""",key).fetchone()
            if row is None:
                raise DatasetError("Dataset round not found.")
            if row["conflict_reason"] or row["split"]=="quarantine":
                raise DatasetError("Resolve the recording identity or duplicate before review.")
            if review_revision is not None and (not isinstance(review_revision,str)
                                                or review_revision!=self._review_revision(c,row)):
                raise DatasetError("This round changed since it was opened. Reload it before signing off.")
            if not any(item["primary_tactic"] for item in self._verdict_rows(c,key)):
                raise DatasetError("There is no tactical verdict to sign off for this round.")
            polygon=geometry_for(row["map_name"])
            native=self._native_review_source(lib,demo_sha256,n,replay_mode,row["map_name"])
            ticks=json.loads(row["evidence_ticks_json"])
            checks=[v for v in json.loads(row["review_checks_json"]) if v!="evidence_ticks_unverified"]
            if native is None or not native[2].issuperset(ticks):
                checks.append("evidence_ticks_unverified")
            confidence=row["confidence"] if checked is None else checked
            reasons=review_reasons(status="verified", confidence=confidence, human_signed_off=True,
                                   identity_ok=True,rubric_ok=_rubric_current(row), map_name=row["map_name"],
                                   polygon_revision=polygon, checks=checks)
            status="needs_review" if reasons else "eligible"
            c.execute("""UPDATE annotation_set_rounds SET verdict_status='verified',confidence=?,review_status=?,
                           quarantine_reason=?,review_polygon_revision=?,human_signed_off_at=?,
                           review_checks_json=?,review_source_fingerprint=?
                         WHERE set_id=? AND demo_sha256=? AND round_number=? AND replay_mode=?""",
                      (confidence,status,(reasons or [None])[0],polygon,datetime.now(timezone.utc).isoformat(),
                       _json(checks),native[3] if native else None,*key))
        return dict(set_id=set_id,demo_sha256=demo_sha256,round_number=n,replay_mode=replay_mode,
                    verdict_status="verified", confidence=confidence, review_status=status,human_signed_off=True,
                    quarantine_reason=(reasons or [None])[0],review_reasons=reasons)

    def _rounds(self, c, set_id, split=None, *, allow_quarantine=False):
        return c.execute("""
            SELECT r.*, x.*, d.demo_alias,d.map_name,d.filename_prefix,d.team_ct,d.team_t,
                   x.set_id,a.origin AS set_origin,s.split,s.locked_by_human FROM annotation_set_rounds x
            JOIN annotation_sets a USING(set_id)
            JOIN rounds r USING(demo_sha256,round_number,replay_mode)
            JOIN demos d USING(demo_sha256)
            JOIN dataset_splits s USING(demo_sha256,round_number)
            WHERE (? IS NULL OR x.set_id=?) AND (? IS NULL OR s.split=?)
              AND (? OR s.split != 'quarantine')
            ORDER BY x.set_id,r.demo_sha256,r.round_number,r.replay_mode
        """, (set_id,set_id,split,split,allow_quarantine)).fetchall()

    @staticmethod
    def _annotation_rows(c,key):
        where,args=DatasetStore._round_filter(c,"annotations",key)
        return c.execute(f"SELECT * FROM annotations WHERE {where} ORDER BY tick,annotation_id",args).fetchall()

    @staticmethod
    def _verdict_rows(c,key):
        where,args=DatasetStore._round_filter(c,"round_verdicts",key)
        return c.execute(f"SELECT side,primary_tactic,summary_note FROM round_verdicts WHERE {where} ORDER BY side",args).fetchall()

    @staticmethod
    def _round_filter(c,table,key):
        where="set_id=? AND demo_sha256=? AND round_number=?"
        if len(key)==4 and any(r["name"]=="replay_mode" for r in c.execute(f"PRAGMA table_info({table})")):
            return where+" AND replay_mode=?",key
        return where,key[:3]

    @staticmethod
    def _annotation_dto(item):
        ann = {k:item[k] for k in ("tick","round_time_sec","side","beat","note","stroke_count")}
        ann["player"] = item["player_primary"]
        for name in ("players","labels","exclusions","custom_tags"):
            ann[name] = json.loads(item[f"{name}_json"])
        ann["labels"],ann["custom_tags"] = canonical_annotation_tags(ann["labels"],ann["custom_tags"])
        for key in ("source_origin","run_id"):
            if key in item.keys() and item[key] is not None:
                ann[key]=item[key]
        if "scope_note" in item.keys() and item["scope_note"] is not None:
            ann["scope_note"] = item["scope_note"]
        if item["player_states_json"] is not None:
            states=json.loads(item["player_states_json"])
            if isinstance(states,dict) and states.get("status")=="observed" and status_for_player_states(states)=="partial":
                states={**states,"status":"partial"}
            ann["player_states"]=states
        return ann

    @staticmethod
    def _verdict_dto(rows):
        return {item["side"]:{"primary_tactic":canonical_tag(item["primary_tactic"]),
                              "summary_note":item["summary_note"]} for item in rows}

    def round_overlay(self,demo_sha256,round_number,set_id,human_set_id=None,replay_mode=None):
        """Read exact, non-quarantined saved set data without touching Studio ground truth."""
        if not isinstance(demo_sha256,str) or not SHA.fullmatch(demo_sha256):
            raise DatasetError("Use a verified recording SHA-256 for set review.")
        if not isinstance(set_id,str) or not SET_ID.fullmatch(set_id):
            raise DatasetError("Choose a saved dataset set.")
        if replay_mode is not None and replay_mode not in MODES:
            raise DatasetError("Choose a valid replay mode.")
        digest=demo_sha256.lower()
        n=_num(round_number,"round number",lower=1)
        if n is None:
            raise DatasetError("Choose a saved replay round.")
        with self._db() as c:
            selected=c.execute("SELECT origin FROM annotation_sets WHERE set_id=?",(set_id,)).fetchone()
            if selected is None:
                raise DatasetError("Dataset set not found.")
            origin=selected[0]
            row=c.execute("""
                SELECT r.*,x.*,d.map_name,s.split FROM annotation_set_rounds x
                  JOIN rounds r USING(demo_sha256,round_number,replay_mode)
                  JOIN demos d USING(demo_sha256)
                  JOIN dataset_splits s USING(demo_sha256,round_number)
                WHERE x.set_id=? AND r.demo_sha256=? AND r.round_number=? AND s.split!='quarantine'
                  AND (? IS NULL OR r.replay_mode=?)
                ORDER BY r.replay_mode LIMIT 1
            """,(set_id,digest,n,replay_mode,replay_mode)).fetchone()
            data=dict(demo_sha256=digest,round_number=n,set_id=set_id,origin=origin,has_round=row is not None,
                      annotations=[],round_verdict={},verdict_diffs={},evidence_flags=None,
                      human_set_id=None,human_match_count=0)
            if not row:
                return data
            key=(set_id,digest,n,row["replay_mode"])
            data.update(map_name=row["map_name"], replay_mode=row["replay_mode"],
                        annotations=[self._annotation_dto(a) for a in self._annotation_rows(c,key)],
                        round_verdict=self._verdict_dto(self._verdict_rows(c,key)),
                        evidence_flags=self._project_flags(c,row))
            data.update(_review_projection(row),review_revision=self._review_revision(c,row),
                        human_signed_off=bool(row["human_signed_off_at"]) if "human_signed_off_at" in row.keys() else False,
                        can_sign_off=any(v["primary_tactic"] for v in data["round_verdict"].values()),
                        review_reasons=_current_review_reasons(row) if "review_status" in row.keys()
                                       else ["legacy_review_metadata_missing"])
            for prop in ("source_origin","run_id"):
                if prop in row.keys() and row[prop] is not None:
                    data[prop]=row[prop]
            if origin!="agent":
                return data
            human_ids=[r[0] for r in c.execute("""
                SELECT x.set_id FROM annotation_set_rounds x JOIN annotation_sets s USING(set_id)
                WHERE x.demo_sha256=? AND x.round_number=? AND x.replay_mode=? AND s.origin='human' ORDER BY x.set_id
            """,(digest,n,row["replay_mode"]))]
            data["human_match_count"]=len(human_ids)
            if human_set_id is not None:
                bound=c.execute("SELECT origin FROM annotation_sets WHERE set_id=?",(human_set_id,)).fetchone()
                if not bound or bound[0]!="human":
                    raise DatasetError("Choose an imported human comparison set.")
                if human_set_id not in human_ids:
                    return data
            elif len(human_ids)==1:
                human_set_id=human_ids[0]
            if human_set_id is not None:
                data["human_set_id"]=human_set_id
                human=self._verdict_dto(self._verdict_rows(c,(human_set_id,digest,n,row["replay_mode"])))
                for side,human_call in human.items():
                    old=human_call["primary_tactic"]
                    new=data["round_verdict"].get(side,{}).get("primary_tactic")
                    if old and new and old!=new:
                        data["verdict_diffs"][side]={"human":old,"agent":new}
            return data

    def export_pack(self, out_path, set_id=None, split=None, profile="prompt", *, source_origin=None):
        if split is not None and split not in SPLITS or profile not in ("prompt", "archive", "production"):
            raise DatasetError("Choose a valid export split and profile.")
        if profile=="production":
            split="train_fewshot" if split is None else split
            if split not in PRODUCTION_SPLITS:
                raise DatasetError("Production export requires train_fewshot or golden_eval.")
        if source_origin is not None:
            source_origin=_text(source_origin,"source origin",limit=256).strip().casefold() or None
        if out_path is not None:
            dst = Path(out_path).expanduser().absolute()
            if profile!="production" and "v2_production" in dst.resolve().parts:
                raise DatasetError("Use --profile production for verified production outputs.")
            if any(dst.resolve() == p.resolve() or
                   dst.exists() and p.exists() and dst.samefile(p)
                   for db in (self.path,self.library_path) for p in _database_artifacts(db)):
                raise DatasetError("Export to a JSON file, not either SQLite database.")
        codebook, aliases, rounds = new_codebook(), {}, []
        native_production={}
        with self._db() as c, self._library() as lib:
            if set_id is not None and not c.execute("SELECT 1 FROM annotation_sets WHERE set_id=?", (set_id,)).fetchone():
                raise DatasetError("Dataset set not found.")
            matching = self._rounds(c,set_id,split,allow_quarantine=profile=="archive" or split=="quarantine")
            if profile=="production":
                mixed={r[0] for r in c.execute("""SELECT demo_sha256 FROM dataset_splits
                      WHERE split IN ('train_fewshot','golden_eval')
                      GROUP BY demo_sha256 HAVING count(DISTINCT split)>1""")}
                eligible=[]
                for row in matching:
                    sha,n,mode=(row[k] for k in ("demo_sha256","round_number","replay_mode"))
                    if sha in mixed or not _eligible(row):
                        continue
                    native=self._native_review_source(lib,sha,n,mode,row["map_name"])
                    if not native or native[3]!=row["review_source_fingerprint"]:
                        continue
                    native_production[(row["set_id"],sha,n,mode)]=native
                    eligible.append(row)
                matching=eligible
            if source_origin is not None:
                matching=[row for row in matching if ("source_origin" in row.keys() and
                          (row["source_origin"] or "").strip().casefold()==source_origin)]
            if set_id is None:
                by_key = defaultdict(set)
                for row in matching:
                    by_key[(row["demo_sha256"],row["round_number"],row["replay_mode"])].add(row["set_id"])
                if any(len(ids) > 1 for ids in by_key.values()):
                    raise DatasetError("Overlapping annotation sets would mix labels. Export with --set.")
            for row in matching:
                sha,n = row["demo_sha256"],row["round_number"]
                alias = aliases.setdefault(sha,f"Demo-{len(aliases)+1}")
                key = (row["set_id"],sha,n,row["replay_mode"])
                annotations = [self._annotation_dto(item) for item in self._annotation_rows(c,key)]
                for ann in annotations:
                    add_exported_custom_tags(codebook,ann["custom_tags"])
                verdicts = self._verdict_dto(self._verdict_rows(c,key))
                add_exported_custom_tags(codebook, (v["primary_tactic"] for v in verdicts.values()
                                                     if v["primary_tactic"] not in STUDIO_CODEBOOK))
                roster = json.loads(row["roster_json"] or "[]")
                if profile in ("prompt","production"):
                    roster = [{k:p[k] for k in ("player","number","side") if k in p} for p in roster
                              if _player_number(p.get("player")) is not None]
                evidence = json.loads(row["evidence_json"] or "{}")
                if profile=="production":
                    evidence,roster,_,_=native_production[key]
                if profile in ("prompt","production"):
                    evidence = {k:v for k,v in evidence.items() if k in PROMPT_EVIDENCE_FIELDS}
                    if "zone_timings" in evidence:
                        evidence["zone_timings"]=_structured_zone_rows(evidence["zone_timings"])
                obj = dict(demo=alias,map_name=row["map_name"],round_number=n,replay_mode=row["replay_mode"],
                           origin=row["set_origin"],
                           evidence=evidence,roster=roster,
                           annotations=annotations,round_verdict=verdicts,evidence_flags=self._project_flags(c,row))
                obj.update(_review_projection(row))
                if profile=="production":
                    obj["zone_geometry_revision"]=row["review_polygon_revision"]
                if row["map_name"] in UNMAPPED:
                    obj["evidence"]["zone_coverage"]="unmapped"
                for prop in ("source_origin","run_id"):
                    if prop in row.keys() and row[prop] is not None:
                        obj[prop]=row[prop]
                if profile=="archive":
                    obj.update({k:row[k] for k in ("filename_prefix","team_ct","team_t")})
                    obj.update(dataset_split=row["split"],source_set_id=row["set_id"],
                               quarantine_dismissed=bool(row["quarantine_dismissed"])
                               if "quarantine_dismissed" in row.keys() and row["split"]=="quarantine" else False)
                    if "conflict_reason" in row.keys() and row["conflict_reason"] is not None:
                        obj["conflict_reason"]=row["conflict_reason"]
                    if SHA.fullmatch(sha):
                        obj["demo_sha256"] = sha
                rounds.append(obj)
        pack = dict(format=FORMAT,evidence_version=2,codebook=codebook,rounds=_without_strokes(rounds),
                    privacy={"profile":profile,"warning":"Imported evidence and free text are not automatically redacted. Review before sharing."})
        pack=project_pack(pack,archive=profile=="archive")
        if out_path is not None:
            _atomic_json(dst, pack)
        return pack

    def eval_sets(self, human_set_id, agent_set_id):
        def stats(c, key):
            tactic = {v["side"]:canonical_tag(v["primary_tactic"]) for v in self._verdict_rows(c,key)
                      if v["primary_tactic"] and v["side"] in SIDES}
            covered = set(tactic)
            actors = defaultdict(set)
            for item in self._annotation_rows(c,key):
                annotated_side = item["side"]
                if annotated_side in SIDES:
                    covered.add(annotated_side)
                elif annotated_side == "BOTH":
                    covered.update(SIDES)
                else:
                    continue
                selected = json.loads(item["players_json"])
                isolated = {_player_number(p) for p in selected}
                players = set(selected or [item["player_primary"]])
                for tag in (*json.loads(item["labels_json"]), *json.loads(item["exclusions_json"]),
                            *json.loads(item["custom_tags_json"])):
                    tag = tag.casefold()
                    if tag not in ("lurk","not_lurk","staging_for_split","anchor"):
                        continue
                    if tag=="not_lurk" and (len(isolated)!=1 or None in isolated):
                        continue  # Never spread an unscoped exclusion across a pack.
                    for player in players:
                        if player is None:
                            if annotated_side in SIDES:
                                actors[tag].add((annotated_side,None))
                            continue
                        ordinal = _player_number(player)
                        if ordinal is None:
                            continue
                        side = "CT" if ordinal <= 5 else "T"
                        if annotated_side in (side,"BOTH"):
                            actors[tag].add((side,f"Player-{ordinal}"))
            return tactic,covered,actors

        with self._db() as c:
            for key, role in ((human_set_id,("human","corrected")),(agent_set_id,("agent",))):
                found = c.execute("SELECT origin FROM annotation_sets WHERE set_id=?", (key,)).fetchone()
                if not found or found[0] not in role:
                    raise DatasetError(f"Choose a saved {' or '.join(role)} set.")
            all_h = self._rounds(c,human_set_id,allow_quarantine=True)
            all_a = self._rounds(c,agent_set_id,allow_quarantine=True)
            h = {(r["demo_sha256"],r["round_number"],r["replay_mode"]) for r in all_h if r["split"]!="quarantine"}
            a = {(r["demo_sha256"],r["round_number"],r["replay_mode"]) for r in all_a if r["split"]!="quarantine"}
            details, correct, scored, false, lurks, missing, anchors = [],0,0,0,0,0,0
            for sha,n,mode in sorted(h & a):
                ht,human_scope,hp = stats(c,(human_set_id,sha,n,mode))
                at,_agent_scope,ap = stats(c,(agent_set_id,sha,n,mode))
                sides = {s:dict(human=v,agent=at.get(s),match=v==at.get(s)) for s,v in ht.items()}
                # Per-round unique actor incidences, not repeated beat annotations.
                attempted = {actor for actor in ap["lurk"] if actor[0] in human_scope}
                excluded = hp["not_lurk"] | hp["staging_for_split"]
                fp = {actor for actor in attempted if actor not in hp["lurk"]
                      or actor in excluded or (actor[0],None) in excluded}
                missed = hp["anchor"] - ap["anchor"]
                details.append(dict(demo_sha256=sha,round_number=n,replay_mode=mode,sides=sides,false_lurk_count=len(fp),
                                    evaluated_sides=sorted(human_scope),agent_lurk_count=len(attempted),
                                    unscored_agent_lurk_count=len(ap["lurk"]-attempted),
                                    human_anchor_count=len(hp["anchor"]),missing_anchor_count=len(missed)))
                scored += len(sides)
                correct += sum(item["match"] for item in sides.values())
                false += len(fp)
                lurks += len(attempted)
                missing += len(missed)
                anchors += len(hp["anchor"])
            return dict(rounds_compared=len(details), primary_tactic_accuracy=correct/scored if scored else None,
                        primary_tactics_scored=scored, false_lurk_count=false,
                        false_lurk_rate=false/lurks if lurks else None, agent_lurk_count=lurks,
                        missing_anchor_count=missing,human_anchor_count=anchors,per_round=details,
                        human_rounds=len(all_h),agent_rounds=len(all_a),human_only_rounds=len(h-a),
                        agent_only_rounds=len(a-h),human_quarantined_rounds=len(all_h)-len(h),
                        agent_quarantined_rounds=len(all_a)-len(a))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, help="Override the separate dataset database path.")
    parser.add_argument("--library", type=Path, help="Read-only library path for demo matching.")
    commands = parser.add_subparsers(dest="command", required=True)
    imp = commands.add_parser("import")
    imp.add_argument("file",type=Path)
    imp.add_argument("--set",dest="set_id",required=True)
    imp.add_argument("--origin",required=True,choices=ORIGINS)
    imp.add_argument("--model-or-version")
    imp.add_argument("--dry-run",action="store_true")
    imp.add_argument("--conflict-mode",choices=CONFLICT_MODES,default="quarantine_dupes")
    exp = commands.add_parser("export")
    exp.add_argument("out",type=Path)
    exp.add_argument("--set",dest="set_id")
    exp.add_argument("--split",choices=SPLITS)
    exp.add_argument("--source-origin")
    exp.add_argument("--profile",choices=("prompt","archive","production"),default="prompt")
    commands.add_parser("list-sets")
    inspect = commands.add_parser("inspect-set")
    inspect.add_argument("set_id")
    ds = commands.add_parser("delete-set")
    ds.add_argument("set_id")
    dd = commands.add_parser("delete-demo")
    dd.add_argument("demo_sha256")
    sp = commands.add_parser("set-split")
    sp.add_argument("demo_sha256")
    sp.add_argument("round_number",type=int)
    sp.add_argument("split",choices=SPLITS)
    locks = sp.add_mutually_exclusive_group()
    locks.add_argument("--lock",dest="lock",action="store_true",default=None)
    locks.add_argument("--unlock",dest="lock",action="store_false")
    ev = commands.add_parser("eval")
    ev.add_argument("--human",required=True)
    ev.add_argument("--agent",required=True)
    args = parser.parse_args(argv)
    try:
        store = DatasetStore(args.db,library_path=args.library)
        if args.command == "import":
            result = store.import_json(args.file,args.set_id,args.origin,args.model_or_version,args.dry_run,args.conflict_mode)
        elif args.command == "export":
            pack = store.export_pack(args.out,args.set_id,args.split,args.profile,source_origin=args.source_origin)
            result = {"rounds_exported": len(pack["rounds"]), "profile":args.profile}
        elif args.command == "list-sets":
            result = store.list_sets()
        elif args.command == "inspect-set":
            result = store.inspect_set(args.set_id)
        elif args.command == "delete-set":
            result = {"deleted":store.delete_set(args.set_id)}
        elif args.command == "delete-demo":
            result = {"deleted":store.delete_demo(args.demo_sha256)}
        elif args.command == "set-split":
            result = store.set_split(args.demo_sha256,args.round_number,args.split,locked_by_human=args.lock)
        else:
            result = store.eval_sets(args.human,args.agent)
    except (DatasetError, OSError, sqlite3.Error) as exc:
        print(f"Dataset error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result,indent=2,ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
