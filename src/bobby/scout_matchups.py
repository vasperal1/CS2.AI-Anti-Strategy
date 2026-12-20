"""Small, discardable library index of verified matchup names from saved evidence."""
from collections import OrderedDict
import json
import os
import unicodedata
from threading import RLock

from .scout_library import LibraryError

MAX_BACKFILL_ROWS = 8
MAX_BACKFILL_COMPRESSED = 2 * 1024 * 1024
MAX_BACKFILL_DECODED = 12 * 1024 * 1024
MAX_BACKFILL_TOTAL = 32 * 1024 * 1024
_MAX_PICKER_READS = 32
_CACHE_BYTES = 1024 * 1024
_CACHE_ENTRIES = 1400
_NAME = "matchups-v1.json"
_UNNAMED = frozenset({
    "ct","t","ctteam","tteam","teamct","teamt","unknown","unknownteam","team","team1","team2",
    "recordedctteam","recordedtteam","ctteamnameunavailable","tteamnameunavailable",
    "counterterrorists","counterterrorist","terrorists","terrorist","unassigned","default",
    "none","na","spectator","bot",
})


def _name(value):
    if (not isinstance(value,str) or not 0<len(value)<=128 or value!=value.strip()
            or any(unicodedata.category(c)[0]=="C" or unicodedata.category(c) in ("Zl","Zp") for c in value)):
        return False
    folded="".join(c for c in value.casefold() if c.isalnum())
    return bool(folded) and folded not in _UNNAMED


def clean_identification(value):
    if type(value) is not dict or set(value)!={"teamMatchup","atTick","source"}:
        return None
    names=value["teamMatchup"]
    if (not isinstance(names,(list,tuple)) or len(names)!=2 or not all(_name(n) for n in names)
            or names[0].casefold()==names[1].casefold() or type(value["atTick"]) is not int
            or not 0<=value["atTick"]<2**53 or value["source"]!="verified_opening_freeze"):
        return None
    return {"teamMatchup":list(names),"atTick":value["atTick"],"source":value["source"]}


def saved_team_names(report, digest):
    """Verify known starting sides against stored roster, never the filename."""
    try:
        if report["demoSha256"]!=digest or report["recording"]["sha256"]!=digest:
            return ()
        starts=[r for r in report["rounds"] if type(r.get("round")) is int and r["round"]==1]
        if len(starts)!=1:
            return ()
        start=starts[0]
        native=start["source"]
        if (native["demoSha256"]!=digest or native["regulationHalf"]!=1 or
                native["tickClock"]!="demo" or native.get("roundNumber",1)!=1):
            return ()
        views=start["teamOptions"]
        sides={v["side"]:v for v in views}
        if len(sides)!=len(views) or not sides or not sides.keys()<={"CT","T"}:
            return ()
        names={side:sides[side].get("team") for side in sides}
        if len(names)==2 and all(_name(n) for n in names.values()) and (
                names["CT"].casefold()==names["T"].casefold()):
            return ()
        verified=[]
        for side,other in (("CT","T"),("T","CT")):
            name=names.get(side)
            if not _name(name):
                continue
            observed={p.get("team") for p in start["roster"] if p.get("side")==side and p.get("team")}
            if observed!={name}:
                continue
            opponent=names.get(other)
            if _name(opponent) and sides[side].get("opponent",opponent)!=opponent:
                continue
            verified.append(name)
        return tuple(verified)
    except (AttributeError,KeyError,TypeError,ValueError):
        return ()


def matchup_from_evidence(evidence, digest):
    """Existing folder matchup display requires a verified pair, not a partial."""
    if not isinstance(evidence,dict) or evidence.get("format")!=1:
        return None
    names=saved_team_names(evidence.get("report"),digest)
    return names if len(names)==2 else None


class SavedTeamNames:
    """Bounded read-only picker enrichment. Only compact names enter the LRU."""

    def __init__(self, db, matchup_cache=None):
        self.db=db
        self.matchup_cache=matchup_cache
        self.lock=RLock()
        self.rows=OrderedDict()

    @staticmethod
    def _key(meta):
        return MatchupCache.key(meta["demo_sha256"],meta)

    def _remember(self,key,saved):
        with self.lock:
            self.rows[key]=saved
            self.rows.move_to_end(key)
            while len(self.rows)>_CACHE_ENTRIES:
                self.rows.popitem(last=False)
        return saved

    def _lookup(self,key):
        with self.lock:
            stored=self.rows.get(key)
            if stored is not None:
                self.rows.move_to_end(key)
            return stored

    @staticmethod
    def _from_evidence(evidence,digest):
        if not isinstance(evidence,dict) or evidence.get("format")!=1:
            return (),None
        report=evidence.get("report")
        if not isinstance(report,dict) or report.get("demoSha256")!=digest:
            return (),None
        recording=report.get("recording")
        if not isinstance(recording,dict) or recording.get("sha256")!=digest:
            return (),None
        leaf=report.get("sourceName") or recording.get("sourceName")
        if (not isinstance(leaf,str) or not 0<len(leaf)<=255
                or any(c in leaf for c in ("/","\\",":")) or not leaf.isprintable()):
            leaf=None
        return saved_team_names(report,digest),leaf

    def observe(self,meta):
        """Reuse evidence already decoded for a saved review or replay."""
        names,_=self._remember(self._key(meta),self._from_evidence(meta.get("evidence"),meta["demo_sha256"]))
        return names

    def decorate(self,rows):
        """Decorate catalog rows with cache metadata, without opening any demo.

        Ask SQLite for evidence (not findings) only on memo misses. Limit
        compressed and decoded reads individually and cap total decoded bytes.
        A skipped item deterministically keeps its safe fallback label.
        """
        budget=MAX_BACKFILL_TOTAL
        reads=0
        result=[]
        for meta in rows:
            key=self._key(meta)
            cached=self._lookup(key)
            names,recorded_leaf=cached or ((),None)
            pair=self.matchup_cache.get(key)[1] if not names and self.matchup_cache is not None else None
            leaf=meta.get("filename")
            if cached is None and (not pair or not leaf) and budget>0 and reads<_MAX_PICKER_READS:
                cap=min(budget,MAX_BACKFILL_DECODED)
                reads+=1
                try:
                    evidence,used,oversized=self.db.read_matchup_evidence(
                        meta["demo_sha256"],meta,max_compressed=MAX_BACKFILL_COMPRESSED,max_decoded=cap)
                except ValueError:
                    evidence,used,oversized=None,0,False
                budget-=used
                if not oversized or cap==MAX_BACKFILL_DECODED:
                    # Keep invalid or over-per-record-budget negatives, too.
                    # A normal replay open can replace the negative memo.
                    names,recorded_leaf=self._remember(key,self._from_evidence(evidence,meta["demo_sha256"]))
            result.append({**meta,"team_names":list(names or pair or ()),"filename":leaf or recorded_leaf})
        return result


class MatchupCache:
    """Per-evidence revision memo, persisted in the existing private settings directory."""

    def __init__(self, library):
        self.library=library
        self.lock=RLock()
        self.rows=None
        self.dirty=False

    @staticmethod
    def key(digest, descriptor):
        return "|".join(map(str,(digest,descriptor["evidence_id"],descriptor["parser_version"],
                                 descriptor["evidence_version"],descriptor["coverage_key"])))

    def _load(self):
        if self.rows is not None:
            return
        self.rows=OrderedDict()
        try:
            with self.library._settings_dir() as folder:
                with folder.source(_NAME) as (stream, stat):
                    info=stat()
                    if os.name!="nt" and (info.owner!=os.getuid() or info.mode & 0o077):
                        return
                    raw=stream.read(_CACHE_BYTES+1)
            if len(raw)>_CACHE_BYTES:
                return
            rows=json.loads(raw)
            if type(rows) is not dict or len(rows)>_CACHE_ENTRIES:
                return
            for key,value in rows.items():
                if len(key)>512 or "|" not in key:
                    continue
                if key.startswith("identify|"):
                    verified=clean_identification(value)
                    if verified is not None or value is None:
                        self.rows[key]=verified
                elif value is None or (isinstance(value,list) and len(value)==2 and all(_name(n) for n in value)
                                       and value[0].casefold()!=value[1].casefold()):
                    self.rows[key]=None if value is None else tuple(value)
        except (OSError,LibraryError,ValueError,RecursionError):
            # This metadata is optional and can always be rebuilt from SQLite.
            pass

    def get(self,key):
        with self.lock:
            self._load()
            if key not in self.rows:
                return False,None
            self.rows.move_to_end(key)
            return True,self.rows[key]

    def add(self,key,pair):
        with self.lock:
            self._load()
            if key in self.rows and self.rows[key]==pair:
                self.rows.move_to_end(key)
                return
            self.rows[key]=pair
            self.rows.move_to_end(key)
            self.dirty=True
            while len(self.rows)>_CACHE_ENTRIES:
                self.rows.popitem(last=False)

    def forget(self, hashes=None):
        with self.lock:
            self._load()
            discard=set(hashes or ())
            for key in tuple(self.rows):
                if hashes is None or key.partition("|")[0] in discard:
                    del self.rows[key]
                    self.dirty=True
            self.flush()

    def flush(self):
        with self.lock:
            if not self.dirty:
                return
            try:
                data=json.dumps(self.rows,separators=(",",":"),ensure_ascii=False).encode()
                while len(data)>_CACHE_BYTES:
                    self.rows.popitem(last=False)
                    data=json.dumps(self.rows,separators=(",",":"),ensure_ascii=False).encode()
                with self.library._settings_dir(create=True) as folder:
                    folder.save_settings(_NAME,data)
                self.dirty=False
            except (OSError,LibraryError,UnicodeError):
                pass
