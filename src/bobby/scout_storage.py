"""Local-only Bobby Scout demo library. Never writes to or removes demo files."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from math import isfinite
import os
from pathlib import Path
import re
import sqlite3
import stat
import threading
import unicodedata
import time
import zlib
from contextlib import contextmanager

from .scout_studio_codebook import tags_for

SCHEMA_VERSION = 5
_APPLICATION_ID = 0x42534354  # BSCT
_MAX_JSON_BYTES = 128 * 1024 * 1024
_SHA = re.compile(r"[0-9a-f]{64}\Z")
_RULE_KEY = re.compile(r"[a-zA-Z0-9_.:-]{1,96}\Z")
_VERDICTS = frozenset(("correct", "false_positive", "missed_call", "ignore"))
_MAX_REVIEW_NOTE = 500
STUDIO_MAX_PLAYERS = 10
STUDIO_MAX_STROKES = 32
STUDIO_MAX_POINTS = 1024
STUDIO_MAX_NOTE = 240
STUDIO_MAX_CUSTOM_TAGS = 8
STUDIO_MAX_CUSTOM_TAG_LENGTH = 40
STUDIO_BEATS = ("opening","mid_round","commit_execute","post_plant","retake")
STUDIO_EXCLUSIONS = tags_for("exclusion")
STUDIO_MAX_VISIBILITY_SEC = 15
STUDIO_DEFAULT_VISIBILITY_SEC = 5
STUDIO_STROKE_TOOLS = ("freehand","arrow","circle")
_STUDIO_LABEL = re.compile(r"[a-z0-9]+(?:_[a-z0-9]+)*\Z")

_SCHEMA = (
    """CREATE TABLE library_settings (
         id INTEGER PRIMARY KEY CHECK (id=1), active_folder TEXT)""",
    "INSERT INTO library_settings (id) VALUES (1)",
    """CREATE TABLE demos (
         demo_sha256 TEXT PRIMARY KEY NOT NULL CHECK(length(demo_sha256)=64),
         map_name TEXT, first_seen_at INTEGER NOT NULL)""",
    """CREATE TABLE demo_files (
         path_key TEXT PRIMARY KEY NOT NULL, display_path TEXT NOT NULL,
         filename TEXT NOT NULL, size_bytes INTEGER NOT NULL CHECK(size_bytes>=0),
         mtime_ns INTEGER NOT NULL, file_identity TEXT,
         current_sha256 TEXT REFERENCES demos(demo_sha256) ON DELETE SET NULL,
         last_analyzed_sha256 TEXT REFERENCES demos(demo_sha256) ON DELETE SET NULL,
         last_seen_at INTEGER NOT NULL,
         availability TEXT NOT NULL CHECK(availability IN ('present','missing','unavailable')))""",
    """CREATE TABLE parsed_evidence (
         evidence_id INTEGER PRIMARY KEY AUTOINCREMENT, demo_sha256 TEXT NOT NULL
         REFERENCES demos(demo_sha256) ON DELETE CASCADE, parser_version TEXT NOT NULL,
         evidence_version INTEGER NOT NULL, coverage_key TEXT NOT NULL,
         codec TEXT NOT NULL CHECK(codec='zlib-json-v1'),
         payload BLOB NOT NULL, analyzed_at INTEGER NOT NULL,
         UNIQUE(demo_sha256,parser_version,evidence_version,coverage_key))""",
    """CREATE TABLE rule_findings (
         evidence_id INTEGER NOT NULL REFERENCES parsed_evidence(evidence_id) ON DELETE CASCADE,
         rules_version TEXT NOT NULL, codec TEXT NOT NULL CHECK(codec='zlib-json-v1'),
         payload BLOB NOT NULL, computed_at INTEGER NOT NULL,
         PRIMARY KEY(evidence_id,rules_version))""",
    """CREATE TABLE replay_state (
         demo_sha256 TEXT PRIMARY KEY NOT NULL REFERENCES demos(demo_sha256) ON DELETE CASCADE,
         round_number INTEGER NOT NULL CHECK(round_number>=1),
         replay_tick INTEGER NOT NULL CHECK(replay_tick>=0), selection_json TEXT NOT NULL,
         updated_at INTEGER NOT NULL)""",
    "CREATE INDEX files_current ON demo_files(current_sha256,availability)",
    "CREATE INDEX files_previous ON demo_files(last_analyzed_sha256,availability)",
    "CREATE INDEX files_size ON demo_files(size_bytes)",
    "CREATE INDEX files_availability ON demo_files(availability)",
    "CREATE INDEX evidence_age ON parsed_evidence(analyzed_at)",
    "CREATE INDEX demos_map ON demos(map_name)",
)


_MIGRATION_1_TO_2 = (
    """CREATE TABLE review_labels (
        demo_sha256 TEXT NOT NULL REFERENCES demos(demo_sha256) ON DELETE CASCADE,
        round_number INTEGER NOT NULL CHECK(round_number >= 1),
        rule_key TEXT NOT NULL,
        target_tick INTEGER NOT NULL CHECK(target_tick >= 0),
        bobby_label TEXT NOT NULL,
        verdict TEXT NOT NULL CHECK(verdict IN ('correct','false_positive','missed_call','ignore')),
        note TEXT NOT NULL DEFAULT '',
        updated_at INTEGER NOT NULL,
        PRIMARY KEY (demo_sha256,round_number,rule_key,target_tick))""",
    "CREATE INDEX review_labels_by_verdict ON review_labels(verdict,updated_at)",
)

# Studio annotations are user-authored rather than a source/cache index. Use
# an independent byte-identity key so cache/orphan cleanup cannot destroy them.
_MIGRATION_2_TO_3 = (
    """CREATE TABLE studio_annotations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        demo_hash TEXT NOT NULL CHECK(length(demo_hash)=64),
        map_name TEXT NOT NULL,
        round_number INTEGER NOT NULL CHECK(round_number>=1),
        tick INTEGER NOT NULL CHECK(tick>=0),
        round_time_sec REAL NOT NULL,
        side TEXT NOT NULL CHECK(side IN ('T','CT','BOTH')),
        labels_json TEXT NOT NULL,
        player_id TEXT,
        player_name TEXT,
        note TEXT,
        strokes_json TEXT NOT NULL,
        visibility_radius_sec INTEGER NOT NULL DEFAULT 5
            CHECK(visibility_radius_sec BETWEEN 0 AND 15),
        created_at TEXT NOT NULL)""",
    """CREATE INDEX studio_annotations_by_round
       ON studio_annotations(demo_hash,round_number,tick,id)""",
)

# SQL NULL identifies a v3 row which has never been rewritten. In particular,
# JSON [] is an explicit v4 clear and must never fall back to the legacy fields.
_MIGRATION_3_TO_4 = ("ALTER TABLE studio_annotations ADD COLUMN players_json TEXT",)

_MIGRATION_4_TO_5 = (
    """ALTER TABLE studio_annotations ADD COLUMN beat TEXT
        CHECK(beat IS NULL OR beat IN ('opening','mid_round','commit_execute','post_plant','retake'))""",
    "ALTER TABLE studio_annotations ADD COLUMN exclusions_json TEXT NOT NULL DEFAULT '[]'",
    "ALTER TABLE studio_annotations ADD COLUMN custom_tags_json TEXT NOT NULL DEFAULT '[]'",
    # Human-authored, like Studio annotations: deleting cached analysis cannot
    # delete a round call or break its eventual attachment to the same demo.
    """CREATE TABLE studio_round_verdicts (
        demo_hash TEXT NOT NULL CHECK(length(demo_hash)=64),
        map_name TEXT NOT NULL,
        round_number INTEGER NOT NULL CHECK(round_number BETWEEN 1 AND 24),
        side TEXT NOT NULL CHECK(side IN ('T','CT','BOTH')),
        primary_tactic TEXT NOT NULL,
        summary_note TEXT,
        updated_at TEXT NOT NULL,
        PRIMARY KEY (demo_hash,round_number,side))""",
)

_STUDIO_VERDICT_FIELDS = "demo_hash,map_name,round_number,side,primary_tactic,summary_note,updated_at"

_STUDIO_FIELDS = """id,demo_hash,map_name,round_number,tick,round_time_sec,side,
                    labels_json,player_id,player_name,note,strokes_json,
                    visibility_radius_sec,created_at,players_json,beat,exclusions_json,custom_tags_json"""

_REVIEW_FIELDS = """demo_sha256,round_number,rule_key,target_tick,
                    bobby_label,verdict,note,updated_at"""
_REVIEW_ORDER = "demo_sha256,round_number,rule_key,target_tick"

# Paths are never returned by the review API. A current path is a better display
# label than a historical alias, but even the latter can identify a saved demo.
# Current matches outrank historical matches regardless of availability. Keep
# the correlation in WHERE: older SQLite cannot resolve outer aliases in the
# scalar subquery's ORDER BY. Both branches return only the stored filename.
_CACHED_NAME_ORDER = """CASE f.availability WHEN 'present' THEN 0 WHEN 'unavailable' THEN 1 ELSE 2 END,
                        f.last_seen_at DESC,f.path_key"""
_CACHED_NAME = f"""COALESCE(
                    (SELECT f.filename FROM demo_files f WHERE f.current_sha256=d.demo_sha256
                     ORDER BY {_CACHED_NAME_ORDER} LIMIT 1),
                    (SELECT f.filename FROM demo_files f WHERE f.last_analyzed_sha256=d.demo_sha256
                     ORDER BY {_CACHED_NAME_ORDER} LIMIT 1)
                    ) AS filename"""


class LibraryError(ValueError):
    """Presentable library error; does not expose file contents."""


def _sha(value):
    if not isinstance(value, str) or not _SHA.fullmatch(value):
        raise LibraryError("Invalid recording fingerprint.")
    return value


def _key(path):
    if not isinstance(path, (str, os.PathLike)) or not os.fspath(path):
        raise LibraryError("Missing file path.")
    return os.path.normcase(os.path.normpath(os.path.abspath(path)))


def _pack(value):
    data = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    if len(data) > _MAX_JSON_BYTES:
        raise LibraryError("This analysis exceeds the local storage record limit.")
    return zlib.compress(data, 6)


def _unpack(blob):
    try:
        stream = zlib.decompressobj()
        data = stream.decompress(blob, _MAX_JSON_BYTES + 1)
        if len(data) > _MAX_JSON_BYTES or not stream.eof or stream.unused_data:
            raise LibraryError("Saved analysis is incomplete or exceeds the record limit. Re-scout it.")
        return json.loads(data)
    except (UnicodeDecodeError, zlib.error, json.JSONDecodeError) as exc:
        raise LibraryError("Saved analysis is unreadable. Re-scout it.") from exc


def _now():
    return int(time.time())


def _disk_availability(path):
    """Missing means a real, accessible parent with no such file. Offline is unknown."""
    try:
        return "present" if stat.S_ISREG(os.stat(path).st_mode) else "unavailable"
    except FileNotFoundError:
        try:
            if stat.S_ISDIR(os.stat(os.path.dirname(path)).st_mode):
                return "missing"
        except OSError:
            pass
    except OSError:
        pass
    return "unavailable"


def _studio_id(value):
    if type(value) is not int or not 1 <= value < 2**53:
        raise LibraryError("Choose a saved Tactical Studio annotation.")
    return value


def _studio_number(value, *, minimum=0):
    return type(value) is int and minimum <= value < 2**53


def _studio_text(value, cap, *, nullable=False):
    if nullable and value is None:
        return
    if (not isinstance(value,str) or len(value)>cap
            or any(c in value for c in ("\0","\n","\r","\x85","\u2028","\u2029"))):
        raise LibraryError("A Tactical Studio annotation has invalid text.")
    try:
        value.encode()
    except UnicodeEncodeError as exc:
        raise LibraryError("A Tactical Studio annotation has invalid text.") from exc


def _studio_json(value):
    return json.dumps(value,ensure_ascii=False,separators=(",",":"),allow_nan=False)


def _studio_legacy_players(player_id, player_name):
    if not player_id and not player_name:
        return []
    return [{"player_id":player_id,"player_name":player_name}]


def _studio_players(players, *, legacy=False):
    if not isinstance(players,list) or len(players)>STUDIO_MAX_PLAYERS:
        raise LibraryError("Choose up to ten Tactical Studio players.")
    seen=set()
    normalized=[]
    for player in players:
        if not isinstance(player,dict) or set(player) != {"player_id","player_name"}:
            raise LibraryError("Invalid Tactical Studio player.")
        pid,name=player["player_id"],player["player_name"]
        _studio_text(pid,128,nullable=legacy)
        _studio_text(name,128,nullable=True)
        if not (pid and pid.strip()) and not (legacy and name and name.strip()):
            raise LibraryError("Invalid Tactical Studio player.")
        if pid in seen:
            raise LibraryError("Each Tactical Studio player can be selected only once.")
        seen.add(pid)
        normalized.append({"player_id":pid,"player_name":name})
    return normalized


def _studio_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00","Z")


def studio_custom_text(value):
    """One compact, local tactic tag; no path separators, controls or e-mail syntax."""
    _studio_text(value,STUDIO_MAX_CUSTOM_TAG_LENGTH)
    value=value.strip()
    if not value or any(not (unicodedata.category(c)[0] in "LMN" or c in " .-_’'()+#&")
                        for c in value):
        raise LibraryError("Use a short Tactical Studio tag, not a path or identifier.")
    return value


def _studio_tags(beat, exclusions, custom_tags):
    if beat is not None and (not isinstance(beat,str) or beat not in STUDIO_BEATS):
        raise LibraryError("Choose a valid Tactical Studio beat.")
    if (not isinstance(exclusions,(list,tuple)) or len(exclusions)>len(STUDIO_EXCLUSIONS)
            or any(not isinstance(k,str) or k not in STUDIO_EXCLUSIONS for k in exclusions)
            or len(set(exclusions)) != len(exclusions)):
        raise LibraryError("Choose valid Tactical Studio exclusions.")
    if not isinstance(custom_tags,(list,tuple)) or len(custom_tags)>STUDIO_MAX_CUSTOM_TAGS:
        raise LibraryError("Choose up to eight custom Tactical Studio tags.")
    names=[studio_custom_text(value) for value in custom_tags]
    if len({name.casefold() for name in names})!=len(names):
        raise LibraryError("Custom Tactical Studio tags must be distinct.")
    return _studio_json(exclusions),_studio_json(names)


def _studio_strokes(strokes):
    if not isinstance(strokes,(list,tuple)) or len(strokes)>STUDIO_MAX_STROKES:
        raise LibraryError("Too many Tactical Studio drawing strokes.")
    count=0
    out=[]
    for stroke in strokes:
        if (not isinstance(stroke,dict) or not {"color","points"}<=set(stroke)<= {"tool","color","points"}
                or stroke["color"] not in ("gold","blue") or not isinstance(stroke["points"],list)):
            raise LibraryError("A Tactical Studio drawing stroke is invalid.")
        tool=stroke.get("tool","freehand")
        points=stroke["points"]
        if type(tool) is not str or tool not in STUDIO_STROKE_TOOLS:
            raise LibraryError("Choose a valid Tactical Studio drawing tool.")
        if len(points)<2 or (tool!="freehand" and len(points)!=2):
            raise LibraryError("Draw a stroke with at least two points, or exactly two for an arrow or zone.")
        count+=len(points)
        if count>STUDIO_MAX_POINTS:
            raise LibraryError("Too many Tactical Studio drawing points.")
        for point in points:
            if (not isinstance(point,dict) or set(point) != {"x","y"}
                    or any(type(v) not in (int,float) or not 0<=v<=1 for v in point.values())):
                raise LibraryError("Tactical Studio drawing points must be normalized to the map.")
        if tool=="arrow" and points[0]==points[1]:
            raise LibraryError("Draw the arrow between two different points.")
        if tool=="circle" and any(points[0][axis]==points[1][axis] for axis in ("x","y")):
            raise LibraryError("Draw the zone with both width and height.")
        out.append({"tool":tool,"color":stroke["color"],"points":points})
    return out


def _studio_values(side, labels, strokes, visibility_radius_sec):
    if not isinstance(side,str) or side not in ("T","CT","BOTH"):
        raise LibraryError("Choose T, CT, or Both.")
    if (not isinstance(labels,(list,tuple)) or len(labels)>24
            or any(not isinstance(label,str) or len(label)>40 or not _STUDIO_LABEL.fullmatch(label)
                   for label in labels)
            or len(set(labels))!=len(labels)):
        raise LibraryError("Choose valid Tactical Studio labels.")
    if not (type(visibility_radius_sec) is int and 0<=visibility_radius_sec<=STUDIO_MAX_VISIBILITY_SEC):
        raise LibraryError("Choose a drawing visibility radius from 0 to 15 seconds.")
    return _studio_json(labels),_studio_json(_studio_strokes(strokes))


def _studio_filters(demo_hash, round_number=None):
    clauses,args=[],[]
    if demo_hash is not None:
        clauses.append("demo_hash=?")
        args.append(_sha(demo_hash))
    if round_number is not None:
        if not _studio_number(round_number,minimum=1):
            raise LibraryError("Choose a saved replay round.")
        clauses.append("round_number=?")
        args.append(round_number)
    return (" WHERE "+" AND ".join(clauses) if clauses else ""),args


def _studio_limit(limit,args):
    if limit is None:
        return ""
    if not _studio_number(limit,minimum=1):
        raise LibraryError("Invalid Tactical Studio result limit.")
    args.append(limit)
    return " LIMIT ?"


class ScoutStorage:
    def __init__(self, db_path):
        self.path = Path(db_path).expanduser().absolute()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._maintenance_lock = threading.RLock()
        with self._connection() as c:
            c.execute("BEGIN IMMEDIATE")
            version = c.execute("PRAGMA user_version").fetchone()[0]
            app = c.execute("PRAGMA application_id").fetchone()[0]
            if version == 0 and app == 0:
                if c.execute("SELECT 1 FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' LIMIT 1").fetchone():
                    raise LibraryError("This database is not an empty CS2.AI library.")
                for query in _SCHEMA:
                    c.execute(query)
                c.execute(f"PRAGMA application_id={_APPLICATION_ID}")
                version = 1
                app = _APPLICATION_ID
                c.execute("PRAGMA user_version=1")
            if app != _APPLICATION_ID or version not in (1, 2, 3, 4, SCHEMA_VERSION):
                raise LibraryError("This library uses an unsupported database version. Keep it and use a compatible CS2.AI version.")
            if version == 1:
                for query in _MIGRATION_1_TO_2:
                    c.execute(query)
                c.execute("PRAGMA user_version=2")
                version = 2
            if version == 2:
                for query in _MIGRATION_2_TO_3:
                    c.execute(query)
                c.execute("PRAGMA user_version=3")
                version = 3
            if version == 3:
                for query in _MIGRATION_3_TO_4:
                    c.execute(query)
                c.execute("PRAGMA user_version=4")
                version = 4
            if version == 4:
                for query in _MIGRATION_4_TO_5:
                    c.execute(query)
                c.execute("PRAGMA user_version=5")
            c.commit()
            c.execute("PRAGMA journal_mode=WAL")

    @contextmanager
    def _connection(self, *, write=False):
        c = sqlite3.connect(str(self.path), timeout=15.0, isolation_level=None)
        try:
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA foreign_keys=ON")
            if write:
                c.execute("BEGIN IMMEDIATE")
            yield c
            if c.in_transaction:
                c.commit()
        except BaseException:
            if c.in_transaction:
                c.rollback()
            raise
        finally:
            c.close()

    def get_setting(self, key):
        if key != "active_folder":
            raise LibraryError("Unknown library setting.")
        with self._connection() as c:
            return c.execute("SELECT active_folder FROM library_settings WHERE id=1").fetchone()[0]

    def set_setting(self, key, value):
        if key != "active_folder":
            raise LibraryError("Unknown library setting.")
        with self._connection(write=True) as c:
            c.execute("UPDATE library_settings SET active_folder=? WHERE id=1",
                      (str(value) if value is not None else None,))

    _FILE_SELECT = """SELECT f.*, d.map_name,
                 EXISTS(SELECT 1 FROM parsed_evidence e WHERE e.demo_sha256=f.current_sha256) AS cached,
                 EXISTS(SELECT 1 FROM parsed_evidence e WHERE e.demo_sha256=f.last_analyzed_sha256) AS previous_cached
                 FROM demo_files f LEFT JOIN demos d ON f.current_sha256=d.demo_sha256"""

    @staticmethod
    def _file_dict(row):
        if row is None:
            return None
        o = dict(row)
        if o["availability"] != "present":
            o["status"] = o["availability"]
        elif o["current_sha256"] and o["last_analyzed_sha256"] and o["current_sha256"] != o["last_analyzed_sha256"] and o["previous_cached"]:
            o["status"] = "changed"
        elif o["cached"]:
            o["status"] = "analyzed"
        else:
            o["status"] = "not_analyzed"
        return o

    @classmethod
    def _lookup(cls, c, path):
        row = c.execute(cls._FILE_SELECT + " WHERE f.path_key=?", (_key(path),)).fetchone()
        return cls._file_dict(row)

    def lookup_file(self, path, size_bytes=None, mtime_ns=None):
        with self._connection() as c:
            r = self._lookup(c, path)
        if r is not None:
            r["metadata_matches"] = ((size_bytes is None or size_bytes == r["size_bytes"])
                                   and (mtime_ns is None or mtime_ns == r["mtime_ns"]))
        return r

    def record_file(self, path, size_bytes, mtime_ns, demo_sha256=None, file_identity=None):
        """Register scan metadata; never parse/hash files. New or changed metadata may need hash verification."""
        if demo_sha256 is not None:
            _sha(demo_sha256)
        key = _key(path)
        display = os.path.abspath(path)
        with self._connection(write=True) as c:
            prior = self._lookup(c, path)
            same = (prior is not None and prior["size_bytes"] == size_bytes and
                    prior["mtime_ns"] == mtime_ns and
                    (file_identity is None or prior["file_identity"] == str(file_identity)))
            current = demo_sha256 if demo_sha256 is not None else (prior["current_sha256"] if same else None)
            previous = prior["last_analyzed_sha256"] if prior else None
            if prior and previous is None and prior["cached"]:
                previous = prior["current_sha256"]
            if current:
                c.execute("INSERT INTO demos(demo_sha256,first_seen_at) VALUES(?,?) ON CONFLICT DO NOTHING",
                          (current,_now()))
            c.execute("""INSERT INTO demo_files
              (path_key,display_path,filename,size_bytes,mtime_ns,file_identity,current_sha256,
               last_analyzed_sha256,last_seen_at,availability) VALUES(?,?,?,?,?,?,?,?,?,'present')
               ON CONFLICT(path_key) DO UPDATE SET display_path=excluded.display_path,
               filename=excluded.filename,size_bytes=excluded.size_bytes,mtime_ns=excluded.mtime_ns,
               file_identity=excluded.file_identity,current_sha256=excluded.current_sha256,
               last_analyzed_sha256=excluded.last_analyzed_sha256,last_seen_at=excluded.last_seen_at,
               availability='present'""",
                      (key,display,os.path.basename(display),size_bytes,mtime_ns,
                       None if file_identity is None else str(file_identity),current,previous,_now()))
            return self._lookup(c, path)

    def mark_availability(self, path, availability):
        if availability not in {"present","missing","unavailable"}:
            raise LibraryError("Invalid file availability.")
        with self._connection(write=True) as c:
            c.execute("UPDATE demo_files SET availability=? WHERE path_key=?", (availability,_key(path)))

    def has_analysis(self, sha, *, parser_version=None, evidence_version=None, coverage_key=None):
        if sha is None:
            return False
        sql, args = "SELECT 1 FROM parsed_evidence WHERE demo_sha256=?", [_sha(sha)]
        for col,value in (("parser_version",parser_version),("evidence_version",evidence_version),("coverage_key",coverage_key)):
            if value is not None:
                sql += f" AND {col}=?"
                args.append(value)
        with self._connection() as c:
            return bool(c.execute(sql+" LIMIT 1",args).fetchone())

    def has_older_evidence(self, sha, *, evidence_version, coverage_key):
        """Detect an upgrade for this exact byte identity and mode without reading a BLOB."""
        if sha is None:
            return False
        with self._connection() as c:
            return bool(c.execute("""SELECT 1 FROM parsed_evidence
                WHERE demo_sha256=? AND coverage_key=? AND evidence_version<? LIMIT 1""",
                                  (_sha(sha),str(coverage_key),evidence_version)).fetchone())

    def evidence_descriptors(self, sha, *, parser_version, evidence_version, coverage_keys):
        """Small inventory metadata: SQLite need not materialize any BLOBs."""
        if sha is None:
            return []
        with self._connection() as c:
            rows=c.execute("""SELECT evidence_id,parser_version,evidence_version,coverage_key,
                              length(payload) AS payload_bytes FROM parsed_evidence
                              WHERE demo_sha256=? AND parser_version=? AND evidence_version=?
                                AND coverage_key IN (?,?)""",
                           (_sha(sha),parser_version,evidence_version,*coverage_keys))
            return [dict(r) for r in rows]

    def read_matchup_evidence(self, sha, descriptor, *, max_compressed, max_decoded):
        """Budgeted old-library backfill from evidence only, not findings or demo data."""
        with self._connection() as c:
            row=c.execute("""SELECT payload FROM parsed_evidence
                             WHERE evidence_id=? AND demo_sha256=? AND parser_version=?
                               AND evidence_version=? AND coverage_key=? AND length(payload)<=?""",
                          (descriptor["evidence_id"],_sha(sha),descriptor["parser_version"],
                           descriptor["evidence_version"],descriptor["coverage_key"],max_compressed)).fetchone()
        if row is None:
            return None,0,False
        size=0
        try:
            stream=zlib.decompressobj()
            data=stream.decompress(row["payload"],max_decoded+1)
            size=len(data)
            if size>max_decoded:
                return None,size,True
            if not stream.eof or stream.unused_data:
                return None,size,False
            return json.loads(data),size,False
        except (ValueError,zlib.error,RecursionError):
            return None,size,False

    def known_size(self, size_bytes):
        with self._connection() as c:
            return bool(c.execute("""SELECT 1 FROM demo_files f WHERE size_bytes=? AND
                EXISTS(SELECT 1 FROM parsed_evidence e WHERE e.demo_sha256 IN (f.current_sha256,f.last_analyzed_sha256))
                LIMIT 1""",(size_bytes,)).fetchone())

    def save_analysis(self, sha, *, parser_version, evidence_version, rules_version,
                      evidence, findings, map_name=None, coverage_key="all", path=None):
        """Caller must have completed an entire successful parse of these same bytes."""
        _sha(sha)
        raw, derived, now = _pack(evidence), _pack(findings), _now()
        with self._maintenance_lock, self._connection(write=True) as c:
            if path is not None:
                file = self._lookup(c,path)
                if not file or file["availability"] != "present" or file["current_sha256"] != sha:
                    raise LibraryError("Recording changed during analysis; refresh and try again.")
            c.execute("""INSERT INTO demos(demo_sha256,map_name,first_seen_at) VALUES(?,?,?)
                ON CONFLICT(demo_sha256) DO UPDATE SET map_name=COALESCE(excluded.map_name,demos.map_name)""",
                      (sha,map_name,now))
            identity = (sha,str(parser_version),evidence_version,str(coverage_key))
            # On re-parse, remove obsolete derived versions rather than attaching them to new evidence.
            existing = c.execute("""SELECT evidence_id FROM parsed_evidence WHERE demo_sha256=?
               AND parser_version=? AND evidence_version=? AND coverage_key=?""",identity).fetchone()
            if existing:
                c.execute("DELETE FROM parsed_evidence WHERE evidence_id=?", (existing[0],))
            eid = c.execute("""INSERT INTO parsed_evidence(demo_sha256,parser_version,evidence_version,
                     coverage_key,codec,payload,analyzed_at) VALUES(?,?,?,?,'zlib-json-v1',?,?)""",
                            (*identity,raw,now)).lastrowid
            c.execute("""INSERT INTO rule_findings(evidence_id,rules_version,codec,payload,computed_at)
                      VALUES(?,?,'zlib-json-v1',?,?)""",(eid,str(rules_version),derived,now))
            if path is not None:
                c.execute("UPDATE demo_files SET last_analyzed_sha256=? WHERE path_key=?", (sha,_key(path)))
            return eid

    def save_findings(self, evidence_id, rules_version, findings):
        payload = _pack(findings)
        with self._connection(write=True) as c:
            c.execute("""INSERT INTO rule_findings(evidence_id,rules_version,codec,payload,computed_at)
                VALUES(?,?,'zlib-json-v1',?,?) ON CONFLICT(evidence_id,rules_version)
                DO UPDATE SET payload=excluded.payload,computed_at=excluded.computed_at""",
                      (evidence_id,str(rules_version),payload,_now()))

    def load_analysis(self, sha, *, parser_version, evidence_version, rules_version, coverage_key="all"):
        with self._connection() as c:
            c.execute("BEGIN")
            row = c.execute("""SELECT e.evidence_id,e.payload,e.analyzed_at,d.map_name,
                f.payload AS findings FROM parsed_evidence e JOIN demos d USING(demo_sha256)
                LEFT JOIN rule_findings f ON f.evidence_id=e.evidence_id AND f.rules_version=?
                WHERE e.demo_sha256=? AND e.parser_version=? AND e.evidence_version=?
                AND e.coverage_key=?""",(str(rules_version),_sha(sha),str(parser_version),
                                        evidence_version,str(coverage_key))).fetchone()
            if row is None:
                return None
            saved_state = self._state(c,sha)
        return {"evidence_id":row["evidence_id"],"evidence":_unpack(row["payload"]),
                "findings":_unpack(row["findings"]) if row["findings"] is not None else None,
                "replay_state":saved_state,"map_name":row["map_name"],"analyzed_at":row["analyzed_at"]}

    def save_replay_state(self, sha, state):
        _sha(sha)
        if not isinstance(state,dict):
            raise LibraryError("Invalid replay selection.")
        rnd = state.get("round_number",state.get("roundNumber"))
        tick = state.get("replay_tick",state.get("replayTick",state.get("tick")))
        if type(rnd) is not int or rnd<1 or type(tick) is not int or tick<0:
            raise LibraryError("Invalid round number or replay tick.")
        body = json.dumps(state,separators=(",",":"),ensure_ascii=False,allow_nan=False)
        if len(body.encode())>16_384:
            raise LibraryError("Replay selection is too large.")
        with self._connection(write=True) as c:
            if not c.execute("SELECT 1 FROM parsed_evidence WHERE demo_sha256=? LIMIT 1",(sha,)).fetchone():
                raise LibraryError("A saved analysis is required to remember a replay.")
            c.execute("""INSERT INTO replay_state VALUES(?,?,?,?,?) ON CONFLICT(demo_sha256)
                DO UPDATE SET round_number=excluded.round_number,replay_tick=excluded.replay_tick,
                selection_json=excluded.selection_json,updated_at=excluded.updated_at""",
                      (sha,rnd,tick,body,_now()))

    @staticmethod
    def _state(c, sha):
        row = c.execute("SELECT selection_json FROM replay_state WHERE demo_sha256=?",(sha,)).fetchone()
        return json.loads(row[0]) if row else None

    def get_replay_state(self, sha):
        with self._connection() as c:
            return self._state(c,_sha(sha))

    def mark_open(self, path, sha):
        """Associate a renamed/copied path on verified cache hit. Never change a hash."""
        with self._connection(write=True) as c:
            changed = c.execute("""UPDATE demo_files SET last_analyzed_sha256=current_sha256
                WHERE path_key=? AND current_sha256=? AND availability='present' AND EXISTS
                (SELECT 1 FROM parsed_evidence e WHERE e.demo_sha256=demo_files.current_sha256)""",
                                (_key(path),_sha(sha))).rowcount
        if not changed:
            raise LibraryError("Recording or saved analysis changed; refresh the library.")

    def list_files(self, folder=None):
        with self._connection() as c:
            root = _key(folder) if folder is not None else None
            # Avoid wildcard/prefix matching of unrelated siblings with similar folder names.
            rows = c.execute(self._FILE_SELECT + " ORDER BY f.path_key")
            return [self._file_dict(r) for r in rows if root is None or _key(os.path.dirname(r["display_path"])) == root]

    @staticmethod
    def _analyses(c):
        return [dict(r) for r in c.execute("""SELECT d.demo_sha256,d.map_name,
                MAX(e.analyzed_at) AS analyzed_at,MAX(e.analyzed_at) AS last_analyzed_at
              FROM demos d JOIN parsed_evidence e USING(demo_sha256)
              GROUP BY d.demo_sha256 ORDER BY analyzed_at DESC,d.demo_sha256""")]

    def list_analyses(self):
        with self._connection() as c:
            return self._analyses(c)

    def list_saved_coverages(self):
        """List all inspectable demo/coverage pairs, without reading payloads or files."""
        with self._connection() as c:
            rows = c.execute(f"""WITH ordered AS (
                    SELECT e.evidence_id,e.demo_sha256,e.parser_version,e.evidence_version,
                        e.coverage_key,e.analyzed_at,f.rules_version,f.computed_at,
                        ROW_NUMBER() OVER (PARTITION BY e.demo_sha256,e.coverage_key
                            ORDER BY e.evidence_version DESC,e.analyzed_at DESC,e.evidence_id DESC,
                                     f.computed_at DESC,f.rowid DESC) AS rank
                    FROM parsed_evidence e JOIN rule_findings f USING(evidence_id)
                )
                SELECT o.evidence_id,o.demo_sha256,d.map_name,{_CACHED_NAME},
                       o.parser_version,o.evidence_version,o.coverage_key,o.rules_version,
                       o.analyzed_at,o.computed_at,o.computed_at AS findings_computed_at
                FROM ordered o JOIN demos d ON d.demo_sha256=o.demo_sha256 WHERE o.rank=1
                ORDER BY o.analyzed_at DESC,o.demo_sha256,o.coverage_key""")
            return [dict(r) for r in rows]

    def get_audit_payload(self, sha, coverage_key):
        """Return one coherent, latest complete evidence/findings pair from the cache."""
        if not isinstance(coverage_key,str) or not 1 <= len(coverage_key) <= 128:
            raise LibraryError("Choose a saved analysis coverage.")
        with self._connection() as c:
            row = c.execute(f"""SELECT e.evidence_id,e.demo_sha256,d.map_name,{_CACHED_NAME},
                        e.parser_version,e.evidence_version,e.coverage_key,f.rules_version,
                        e.analyzed_at,f.computed_at,f.computed_at AS findings_computed_at,
                        e.payload AS evidence, f.payload AS findings
                    FROM parsed_evidence e JOIN rule_findings f USING(evidence_id)
                    JOIN demos d ON d.demo_sha256=e.demo_sha256
                    WHERE e.demo_sha256=? AND e.coverage_key=?
                    ORDER BY e.evidence_version DESC,e.analyzed_at DESC,e.evidence_id DESC,
                             f.computed_at DESC,f.rowid DESC LIMIT 1""",(_sha(sha),coverage_key)).fetchone()
        if row is None:
            return None
        out = dict(row)
        out["evidence"] = _unpack(out["evidence"])
        out["findings"] = _unpack(out["findings"])
        return out

    def get_review_source(self, sha, coverage_key):
        return self.get_audit_payload(sha,coverage_key)

    def list_review_labels(self, sha=None, *, limit=None):
        """Return all verdicts, including those whose analysis cache was evicted."""
        if limit is not None and (type(limit) is not int or limit<1):
            raise LibraryError("Invalid review row limit.")
        with self._connection() as c:
            where, args = ("", ()) if sha is None else ("WHERE demo_sha256=?", (_sha(sha),))
            suffix, cap = ("", ()) if limit is None else ("LIMIT ?", (limit,))
            rows = c.execute(f"SELECT {_REVIEW_FIELDS} FROM review_labels {where} ORDER BY {_REVIEW_ORDER} {suffix}",
                             (*args,*cap))
            return [dict(row) for row in rows]

    def save_review_label(self, sha, *, round_number, rule_key, target_tick,
                          bobby_label, verdict, note="", evidence_id=None):
        """Persist a selection and label already authorized by the replay service."""
        _sha(sha)
        if (type(round_number) is not int or not 1 <= round_number <= 0x7fff_ffff_ffff_ffff
                or type(target_tick) is not int or not 0 <= target_tick <= 0x7fff_ffff_ffff_ffff
                or not isinstance(rule_key,str) or not _RULE_KEY.fullmatch(rule_key)
                or not isinstance(bobby_label,str) or not 1 <= len(bobby_label) <= 512
                or not bobby_label.strip()
                or not isinstance(verdict,str) or verdict not in _VERDICTS
                or not isinstance(note,str) or len(note) > _MAX_REVIEW_NOTE
                or "\0" in bobby_label or "\0" in note):
            raise LibraryError("Invalid verdict or note. Notes must be 500 characters or fewer.")
        try:
            bobby_label.encode()
            note.encode()
        except UnicodeEncodeError as exc:
            raise LibraryError("Invalid text in verdict or note.") from exc
        key = (sha,round_number,rule_key,target_tick)
        with self._connection(write=True) as c:
            if not c.execute("SELECT 1 FROM demos WHERE demo_sha256=?",(sha,)).fetchone():
                raise LibraryError("This saved recording is no longer in the library.")
            if evidence_id is not None and not c.execute(
                    "SELECT 1 FROM parsed_evidence WHERE evidence_id=? AND demo_sha256=?",
                    (evidence_id,sha)).fetchone():
                raise LibraryError("Saved evidence changed. Refresh the review queue.")
            c.execute("""INSERT INTO review_labels
                (demo_sha256,round_number,rule_key,target_tick,bobby_label,verdict,note,updated_at)
                VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(demo_sha256,round_number,rule_key,target_tick)
                DO UPDATE SET bobby_label=excluded.bobby_label,verdict=excluded.verdict,
                              note=excluded.note,updated_at=excluded.updated_at""",
                      (*key,bobby_label,verdict,note,_now()))
            return dict(c.execute(f"""SELECT {_REVIEW_FIELDS} FROM review_labels WHERE demo_sha256=?
                                       AND round_number=? AND rule_key=? AND target_tick=?""",key).fetchone())

    @staticmethod
    def _studio_row(row):
        if row is None:
            return None
        out = dict(row)
        try:
            out["labels"] = json.loads(out.pop("labels_json"))
            out["strokes"] = _studio_strokes(json.loads(out.pop("strokes_json")))
            out["exclusions"] = json.loads(out.pop("exclusions_json"))
            out["custom_tags"] = json.loads(out.pop("custom_tags_json"))
            _studio_tags(out["beat"],out["exclusions"],out["custom_tags"])
            raw_players = out.pop("players_json")
            if raw_players is None:
                out["players"] = _studio_legacy_players(out["player_id"],out["player_name"])
            else:
                out["players"] = _studio_players(json.loads(raw_players),legacy=True)
                primary = out["players"][0] if out["players"] else {"player_id":None,"player_name":None}
                out.update(primary)
        except (ValueError,TypeError,RecursionError) as exc:
            raise LibraryError("A saved Tactical Studio annotation is unreadable.") from exc
        return out

    def list_studio_annotations(self, demo_hash=None, round_number=None, *, limit=None):
        where,args = _studio_filters(demo_hash,round_number)
        cap = _studio_limit(limit,args)
        with self._connection() as c:
            return [self._studio_row(r) for r in c.execute(
                f"SELECT {_STUDIO_FIELDS} FROM studio_annotations{where} "
                f"ORDER BY demo_hash,round_number,tick,id{cap}",args)]

    def get_studio_annotation(self, annotation_id):
        with self._connection() as c:
            return self._studio_row(c.execute(
                f"SELECT {_STUDIO_FIELDS} FROM studio_annotations WHERE id=?",(_studio_id(annotation_id),)).fetchone())

    def studio_annotation_count(self, demo_hash=None, round_number=None):
        where,args = _studio_filters(demo_hash,round_number)
        with self._connection() as c:
            return c.execute("SELECT COUNT(*) FROM studio_annotations"+where,args).fetchone()[0]

    def studio_labeled_rounds(self):
        """Metadata-only survey: any stored annotation or verdict counts once."""
        with self._connection() as c:
            return {tuple(row) for row in c.execute("""SELECT demo_hash,round_number FROM studio_annotations
                WHERE round_number BETWEEN 1 AND 24 UNION SELECT demo_hash,round_number FROM studio_round_verdicts
                WHERE round_number BETWEEN 1 AND 24""")}

    def studio_annotation_counts(self,demo_hash):
        """All eligible round counts for one demo; no annotation JSON is read."""
        with self._connection() as c:
            return {str(row[0]):row[1] for row in c.execute(
                """SELECT round_number,COUNT(*) FROM studio_annotations
                WHERE demo_hash=? AND round_number BETWEEN 1 AND 24
                GROUP BY round_number ORDER BY round_number""",(_sha(demo_hash),))}

    def list_studio_annotation_groups(self, demo_hash=None, *, limit=None):
        where,args = _studio_filters(demo_hash)
        cap = _studio_limit(limit,args)
        with self._connection() as c:
            return [dict(r) for r in c.execute(
                "SELECT demo_hash,map_name,round_number,COUNT(*) AS annotation_count "
                f"FROM studio_annotations{where} "
                "GROUP BY demo_hash,map_name,round_number ORDER BY demo_hash,map_name,round_number"
                +cap,args)]

    def save_studio_annotation(self, *, demo_hash, map_name, round_number, tick,
                               round_time_sec, side, labels, player_id=None,
                               player_name=None, players=None, note=None, strokes=(),
                               beat=None, exclusions=(), custom_tags=(), visibility_radius_sec=STUDIO_DEFAULT_VISIBILITY_SEC,
                               annotation_id=None, evidence_id=None):
        """Write an exact replay selection already verified by the Studio service."""
        _sha(demo_hash)
        _studio_text(map_name,120)
        if players is None:
            _studio_text(player_id,128,nullable=True)
            _studio_text(player_name,128,nullable=True)
            selected = _studio_players(_studio_legacy_players(player_id,player_name),legacy=True)
        else:
            selected = _studio_players(players)
        first = selected[0] if selected else {"player_id":None,"player_name":None}
        _studio_text(note,STUDIO_MAX_NOTE,nullable=True)
        if (not map_name.strip() or not _studio_number(round_number,minimum=1)
                or not _studio_number(tick) or type(round_time_sec) not in (int,float)
                or not -(2**53)<round_time_sec<2**53 or not isfinite(round_time_sec)):
            raise LibraryError("Choose an exact recorded Tactical Studio moment.")
        labels_json,strokes_json = _studio_values(side,labels,strokes,visibility_radius_sec)
        exclusions_json,custom_tags_json = _studio_tags(beat,exclusions,custom_tags)
        if not (labels or strokes or exclusions or custom_tags or (note and note.strip()) or selected):
            raise LibraryError("Add a Tactical Studio label, player, note, or drawing before saving.")
        identity = (demo_hash,map_name,round_number)
        value = (tick,round_time_sec,side,labels_json,first["player_id"],first["player_name"],note,
                 strokes_json,visibility_radius_sec,_studio_json(selected),beat,exclusions_json,custom_tags_json)
        with self._connection(write=True) as c:
            known = c.execute("SELECT 1 FROM parsed_evidence WHERE demo_sha256=? AND (? IS NULL OR evidence_id=?) LIMIT 1",
                              (demo_hash,evidence_id,evidence_id)).fetchone()
            if not known:
                raise LibraryError("The saved replay changed. Open a saved round and try again.")
            if annotation_id is None:
                created = _studio_now()
                annotation_id = c.execute("""INSERT INTO studio_annotations
                    (demo_hash,map_name,round_number,tick,round_time_sec,side,labels_json,player_id,
                     player_name,note,strokes_json,visibility_radius_sec,players_json,
                     beat,exclusions_json,custom_tags_json,created_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",(*identity,*value,created)).lastrowid
            else:
                changed = c.execute("""UPDATE studio_annotations SET tick=?,round_time_sec=?,side=?,labels_json=?,
                    player_id=?,player_name=?,note=?,strokes_json=?,visibility_radius_sec=?,players_json=?,
                    beat=?,exclusions_json=?,custom_tags_json=? WHERE id=? AND demo_hash=? AND map_name=? AND round_number=?""",
                                    (*value,_studio_id(annotation_id),*identity)).rowcount
                if not changed:
                    raise LibraryError("This Tactical Studio annotation is no longer available for that replay.")
            return self._studio_row(c.execute(
                f"SELECT {_STUDIO_FIELDS} FROM studio_annotations WHERE id=?",(annotation_id,)).fetchone())

    def delete_studio_annotation(self, annotation_id):
        with self._connection(write=True) as c:
            return bool(c.execute("DELETE FROM studio_annotations WHERE id=?",(_studio_id(annotation_id),)).rowcount)

    def list_studio_round_verdicts(self,demo_hash=None,round_number=None,*,limit=None):
        where,args=_studio_filters(demo_hash,round_number)
        cap=_studio_limit(limit,args)
        with self._connection() as c:
            return [dict(row) for row in c.execute(f"SELECT {_STUDIO_VERDICT_FIELDS} "
                        f"FROM studio_round_verdicts{where} ORDER BY demo_hash,round_number,side{cap}",args)]

    def save_studio_round_verdict(self,*,demo_hash,map_name,round_number,side,primary_tactic,
                                  summary_note=None,evidence_id=None):
        _sha(demo_hash)
        _studio_text(map_name,120)
        _studio_text(summary_note,STUDIO_MAX_NOTE,nullable=True)
        if (not map_name.strip() or not _studio_number(round_number,minimum=1)
                or round_number>24 or side not in ("T","CT","BOTH")):
            raise LibraryError("Choose a saved round and side.")
        tactic=studio_custom_text(primary_tactic)
        key=(demo_hash,round_number,side)
        with self._connection(write=True) as c:
            if not c.execute("SELECT 1 FROM parsed_evidence WHERE demo_sha256=? AND (? IS NULL OR evidence_id=?) LIMIT 1",
                             (demo_hash,evidence_id,evidence_id)).fetchone():
                raise LibraryError("The saved replay changed. Open a saved round and try again.")
            changed=c.execute("""INSERT INTO studio_round_verdicts
                (demo_hash,map_name,round_number,side,primary_tactic,summary_note,updated_at) VALUES(?,?,?,?,?,?,?)
                ON CONFLICT(demo_hash,round_number,side) DO UPDATE SET primary_tactic=excluded.primary_tactic,
                summary_note=excluded.summary_note,updated_at=excluded.updated_at
                WHERE studio_round_verdicts.map_name=excluded.map_name""",
                (demo_hash,map_name,round_number,side,tactic,summary_note,_studio_now())).rowcount
            if not changed:
                raise LibraryError("This round call belongs to a different saved map.")
            return dict(c.execute(f"SELECT {_STUDIO_VERDICT_FIELDS} FROM studio_round_verdicts "
                                  "WHERE demo_hash=? AND round_number=? AND side=?",key).fetchone())

    @staticmethod
    def _candidates(c,mode,days=None,sha=None):
        if mode == "individual":
            return [sha] if c.execute("SELECT 1 FROM parsed_evidence WHERE demo_sha256=? LIMIT 1",
                                      (_sha(sha),)).fetchone() else []
        if mode == "old":
            if type(days) is not int or days not in (30,60,90):
                raise LibraryError("Choose a retention period of 30, 60 or 90 days.")
            return [r[0] for r in c.execute("""SELECT demo_sha256 FROM parsed_evidence
                     GROUP BY demo_sha256 HAVING MAX(analyzed_at) < ? ORDER BY demo_sha256""",
                                             (_now()-days*86400,))]
        if mode != "missing":
            raise LibraryError("Unknown storage cleanup mode.")
        # A file on an unmounted volume is not known to be missing. A path in another
        # folder, or another alias with the same hash, still protects this recording.
        possible = [r[0] for r in c.execute("""SELECT kept.demo_sha256 FROM
            (SELECT demo_sha256 FROM parsed_evidence UNION SELECT demo_sha256 FROM review_labels) kept
            WHERE NOT EXISTS(SELECT 1 FROM demo_files f WHERE f.availability IN ('present','unavailable')
              AND (f.current_sha256=kept.demo_sha256 OR f.last_analyzed_sha256=kept.demo_sha256))
            ORDER BY kept.demo_sha256""")]
        candidates = []
        for candidate in possible:
            stale = c.execute("""SELECT display_path FROM demo_files WHERE availability='missing'
                AND (current_sha256=? OR last_analyzed_sha256=?)""",(candidate,candidate))
            if all(_disk_availability(path) == "missing" for (path,) in stale):
                candidates.append(candidate)
        return candidates

    @staticmethod
    def _reset_snapshot(c):
        # IDs are monotonic, so even a fresh analysis of the same bytes invalidates
        # confirmation rather than deleting something created after the preview.
        return tuple(tuple(r) for r in c.execute(
            "SELECT evidence_id,demo_sha256 FROM parsed_evidence ORDER BY evidence_id"))

    def reset_snapshot(self):
        with self._connection() as c:
            return self._reset_snapshot(c)

    def reset_analyses(self, expected):
        """Clear analysis, not Studio annotations, verdicts, identities, or the selected folder."""
        with self._maintenance_lock, self._connection(write=True) as c:
            current = self._reset_snapshot(c)
            if current != expected:
                raise LibraryError("Saved analyses changed. Preview the database reset again.")
            c.execute("DELETE FROM parsed_evidence")  # foreign key cascades to rule_findings
            c.execute("DELETE FROM replay_state")
            c.execute("UPDATE demo_files SET last_analyzed_sha256=NULL WHERE last_analyzed_sha256 IS NOT NULL")
            c.execute("UPDATE demos SET map_name=NULL WHERE map_name IS NOT NULL")
            return len({sha for _, sha in current})

    def cleanup_candidates(self, mode="missing", days=None, sha=None):
        with self._connection() as c:
            return self._candidates(c,mode,days,sha)

    @staticmethod
    def _remove_analyses(c,sha):
        if not c.execute("DELETE FROM parsed_evidence WHERE demo_sha256=?", (sha,)).rowcount:
            return 0
        c.execute("DELETE FROM replay_state WHERE demo_sha256=?", (sha,))
        c.execute("UPDATE demo_files SET last_analyzed_sha256=NULL WHERE last_analyzed_sha256=?",(sha,))
        return 1

    @staticmethod
    def _review_snapshot(c, hashes):
        return tuple(tuple(r) for h in hashes for r in c.execute(f"""SELECT {_REVIEW_FIELDS}
                     FROM review_labels WHERE demo_sha256=? ORDER BY {_REVIEW_ORDER}""",(h,)))

    def orphan_cleanup_preview(self):
        with self._connection() as c:
            c.execute("BEGIN")
            hashes = tuple(self._candidates(c,"missing"))
            snapshot = self._review_snapshot(c,hashes)
        return {"hashes":hashes, "count":len(hashes),"verdict_count":len(snapshot),
                "note_count":sum(bool(r[6].strip()) for r in snapshot),"review_snapshot":snapshot}

    @staticmethod
    def _delete_orphan(c, sha):
        # The parent DELETE is the one operation that may cascade human verdicts.
        return c.execute("""DELETE FROM demos WHERE demo_sha256=?
                  AND NOT EXISTS(SELECT 1 FROM demo_files WHERE availability IN ('present','unavailable')
                        AND (current_sha256=? OR last_analyzed_sha256=?))""",(sha,sha,sha)).rowcount

    def prune_missing_with_review_impact(self, hashes, review_snapshot):
        allowed = {_sha(h) for h in hashes}
        with self._maintenance_lock, self._connection(write=True) as c:
            candidates = tuple(h for h in self._candidates(c,"missing") if h in allowed)
            snapshot = self._review_snapshot(c,candidates)
            expected = tuple(r for r in review_snapshot if r[0] in candidates)
            if snapshot != expected:
                raise LibraryError("Review verdicts or notes changed. Preview orphan cleanup again.")
            removed = {h for h in candidates if self._delete_orphan(c,h)}
        affected = [r for r in snapshot if r[0] in removed]
        return {"count":len(removed),"verdict_count":len(affected),
                "note_count":sum(bool(r[6].strip()) for r in affected)}

    def _prune(self, mode, days=None, sha=None, allowed_hashes=None):
        allowed = {_sha(x) for x in allowed_hashes} if allowed_hashes is not None else None
        with self._maintenance_lock, self._connection(write=True) as c:
            candidates = self._candidates(c,mode,days,sha)
            n = 0
            for h in candidates:
                if allowed is not None and h not in allowed:
                    continue
                if mode != "missing":
                    n += self._remove_analyses(c,h)
                else:
                    if self._review_snapshot(c,(h,)):
                        raise LibraryError("Review notes require a new orphan cleanup preview.")
                    n += self._delete_orphan(c,h)
            return n

    def prune_missing(self, allowed_hashes=None):
        return self._prune("missing",allowed_hashes=allowed_hashes)

    def prune_older_than(self, days, allowed_hashes=None):
        return self._prune("old",days,allowed_hashes=allowed_hashes)

    def delete_analysis(self, sha):
        return self._prune("individual",sha=sha)

    def _sizes(self):
        result = {}
        for k,p in (("db_bytes",self.path),("wal_bytes",Path(str(self.path)+"-wal"))):
            try:
                result[k] = p.stat().st_size
            except FileNotFoundError:
                result[k] = 0
        result["total_bytes"] = result["db_bytes"]+result["wal_bytes"]
        return result

    def storage_sizes(self):
        """DB and WAL byte counts without touching any recording paths."""
        return self._sizes()

    def summary(self):
        with self._connection() as c:
            c.execute("BEGIN")
            n = c.execute("SELECT COUNT(DISTINCT demo_sha256) FROM parsed_evidence").fetchone()[0]
            missing = len(self._candidates(c,"missing"))
        return {**self._sizes(),"analyzed_count":n,"missing_count":missing}

    def optimize(self):
        # Server also gates Optimize vs active Scout jobs; local lock avoids overlapping saves.
        with self._maintenance_lock:
            before = self._sizes()["total_bytes"]
            with self._connection() as c:
                if c.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
                    raise LibraryError("Database is busy. Try Optimize after opening or scouting finishes.")
                c.execute("VACUUM")
                c.execute("ANALYZE")
                if c.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
                    raise LibraryError("Optimization completed; a busy reader deferred the last checkpoint.")
            after = self._sizes()["total_bytes"]
            return {"before_bytes":before,"after_bytes":after,"reclaimed_bytes":max(0,before-after),
                    **self.summary()}
