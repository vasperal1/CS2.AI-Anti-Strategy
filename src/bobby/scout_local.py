"""Authenticated native-folder analysis coordinator. Stored content never leaves localhost."""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from importlib.metadata import PackageNotFoundError, version
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import RLock
from time import monotonic

from .scout_folders import ScoutFolders
from .scout_library import LibraryError
from .scout_saved_rules import EVIDENCE_VERSION
from . import scout_matchups as matchup
from .scout_studio import TacticalStudio
from .scout_storage import LibraryError as StorageError

RULES_VERSION = "scout-tactics-5.3-v2"
EVIDENCE_UPGRADE = "Updated evidence format required"
MODES = ("pistols","regulation")
# Catalog & queue stay bounded even if a user accumulates many seasons of demos.
MAX_REVIEW_COVERAGES = 160
MAX_ITEMS_PER_COVERAGE = 250
MAX_VERDICTS = 10000
_AUDIT_FIELDS = ("demo_sha256","map_name","filename","coverage_key","parser_version","evidence_version",
                 "rules_version","analyzed_at")


def _decoder_id():
    try:
        return "demoparser2-" + version("demoparser2")
    except PackageNotFoundError:
        return "demoparser2-unavailable"


class LocalLibrary:
    def __init__(self, service, storage, picker, server):
        self.service,self.db,self.picker,self.server = ScoutFolders(service),storage,picker,server
        self.lock = RLock()
        self.pool = ThreadPoolExecutor(1, thread_name_prefix="bobby-scout")
        self.jobs = {}
        self.direct_work = 0
        self.failures = {}
        self.plans = {}
        self.opened = {}
        self.decoder = _decoder_id()
        self.rules = RULES_VERSION
        self.evidence = EVIDENCE_VERSION
        self._review_rows=OrderedDict()
        self.matchups=matchup.MatchupCache(service)
        self.saved_team_names=matchup.SavedTeamNames(storage,self.matchups)
        self.studio=TacticalStudio(storage,self.saved_team_names)
        self._counters={"parser_calls_this_session":0,"cache_hits_this_session":0,"rescouts_this_session":0,
                        "team_identifications_this_session":0}

    def note_parser_start(self, *, rescout=False):
        with self.lock:
            self._counters["parser_calls_this_session"]+=1
            if rescout:
                self._counters["rescouts_this_session"]+=1

    def _note_team_identification(self):
        with self.lock:
            self._counters["team_identifications_this_session"]+=1

    def _note_cache_hit(self):
        with self.lock:
            self._counters["cache_hits_this_session"]+=1

    def diagnostics(self):
        from .scout_storage import SCHEMA_VERSION
        size=self.db.storage_sizes()
        with self.lock:
            return {**self._counters,"schema_version":SCHEMA_VERSION,
                    "db_bytes":size["db_bytes"],"wal_bytes":size["wal_bytes"],"total_db_bytes":size["total_bytes"]}

    def scope(self, mode):
        return mode + (":overlay:"+self.server.overlay[1] if self.server.overlay else "")

    def versions(self, mode):
        return dict(parser_version=self.decoder, evidence_version=self.evidence, coverage_key=self.scope(mode))

    def fingerprint(self, entry_id):
        from .scout_server import _expand_zst
        path, size, _, _ = self.service.entry_info(entry_id)
        if path.name.lower().endswith(".dem.zst"):
            with TemporaryDirectory(prefix="bobby-fingerprint-") as tmp:
                source = Path(tmp,"source.zst")
                self.service.snapshot(entry_id,source)
                return _expand_zst(source, Path(tmp,"unpacked.dem"))
        digest = hashlib.sha256()
        with self.service.verified_reader(entry_id) as stream:
            count = 0
            while count < size:
                block = stream.read(min(1048576,size-count))
                if not block:
                    raise LibraryError("Recording changed. Refresh the library.")
                digest.update(block)
                count += len(block)
        return digest.hexdigest()

    def _register(self, entry_id, sha=None):
        path,size,mtime,fid = self.service.entry_info(entry_id)
        return self.db.record_file(path,size,mtime,sha,file_identity=fid)

    @staticmethod
    def _alias_key(file_identity,size,mtime):
        try:
            identity,_=json.loads(file_identity)
            return (tuple(identity),size,mtime)
        except (ValueError,TypeError):
            return None

    def _matchup_descriptors(self,digest):
        rows=self.db.evidence_descriptors(digest,parser_version=self.decoder,evidence_version=self.evidence,
                                         coverage_keys=tuple(self.scope(m) for m in MODES))
        return {row["coverage_key"]:row for row in rows}

    def _requires_evidence_upgrade(self,digest,mode):
        return self.db.has_older_evidence(
            digest,evidence_version=self.evidence,coverage_key=self.scope(mode))

    def _remember_matchup(self,digest,mode,eid,evidence):
        desc={"evidence_id":eid,**self.versions(mode)}
        key=self.matchups.key(digest,desc)
        names=self.saved_team_names.observe({**desc,"demo_sha256":digest,"evidence":evidence})
        self.matchups.add(key,names if len(names)==2 else None)
        self.matchups.flush()

    def _hint_key(self,path,size,mtime,fid):
        token=json.dumps(("v1",self.decoder,str(path),size,mtime,fid),separators=(",",":")).encode()
        return "identify|"+hashlib.sha256(token).hexdigest()

    @staticmethod
    def _hint_result(value):
        return ({"teamMatchup":value["teamMatchup"],"identificationStatus":"identified",
                 "identificationEvidence":{"atTick":value["atTick"],"source":value["source"]}} if value else
                {"teamMatchup":None,"identificationStatus":"unknown"})

    def identify(self,entry_id):
        from .scout_server import DEMO_MAGIC, _expand_zst, _run_identify_worker
        path,size,mtime,fid=self.service.entry_info(entry_id)
        self.service.check_ticket(entry_id)
        with self.lock:
            if self.direct_work or any(j["status"]=="analyzing" for j in self.jobs.values()):
                raise LibraryError("Wait until Scout has finished before identifying teams.")
        indexed=self.db.lookup_file(path,size,mtime)
        if indexed and indexed["metadata_matches"] and indexed["file_identity"]==fid:
            if indexed["status"]=="changed" or indexed["previous_cached"] and not indexed["current_sha256"]:
                raise LibraryError("This recording changed. Choose Re-scout instead.")
            digest=indexed["current_sha256"]
            if self._matchup_descriptors(digest):
                raise LibraryError("This recording already has a saved analysis.")
            if any(self._requires_evidence_upgrade(digest,m) for m in MODES):
                raise LibraryError(f"{EVIDENCE_UPGRADE}. Choose Re-scout.")
        key=self._hint_key(path,size,mtime,fid)
        found,value=self.matchups.get(key)
        if not found:
            with TemporaryDirectory(prefix="bobby-identify-") as tmp:
                compressed=path.name.lower().endswith(".dem.zst")
                demo=Path(tmp,"selected.dem")
                source=Path(tmp,"selected.dem.zst") if compressed else demo
                self.service.snapshot(entry_id,source)
                if compressed:
                    _expand_zst(source,demo)
                with demo.open("rb") as stream:
                    if stream.read(8)!=DEMO_MAGIC:
                        raise LibraryError("This file is not a CS2 recording.")
                value=matchup.clean_identification(_run_identify_worker(demo,on_start=self._note_team_identification))
                self.service.check_ticket(entry_id)
            self.matchups.add(key,value)
            self.matchups.flush()
        return self._hint_result(value)

    def inventory(self, mode="pistols", initial=None, *, change=None):
        """Enrich only the token-authenticated native desktop inventory."""
        value = self.service.inventory(change) if initial is None else initial
        active = self.service.active_path()
        ready=value.get("status")=="ready"
        if ready or initial is not None and value.get("status")=="not-configured":
            active_name=str(active) if active else None
            if active_name != self.db.get_setting("active_folder"):
                self.db.set_setting("active_folder",active_name)
        elif value.get("status") == "not-configured" and self.db.get_setting("active_folder"):
            # Missing or broken folder trust metadata: never authorize a path from its name alone.
            return {**value,"status":"stale","message":"Choose your demo folder again to reconnect this library."}
        if not ready:
            return value
        paths = set()
        backfill_rows=0
        backfill_bytes=0
        matchups_pending=False
        # Identify known recent aliases by trusted scan metadata only. In-place
        # edits do not qualify; Open still independently verifies content.
        aliases={}
        for saved in self.db.list_files():
            key=self._alias_key(saved["file_identity"],saved["size_bytes"],saved["mtime_ns"])
            if key is not None and saved["cached"] and saved["current_sha256"]:
                aliases.setdefault(key,[]).append((saved["path_key"],saved["current_sha256"]))
        for row in value["entries"]:
            entry_id=row["id"]
            path,size,mtime,fid=self.service.entry_info(entry_id)
            paths.add(os.path.normcase(str(path)))
            prior=self.db.lookup_file(path,size,mtime)
            same=bool(prior and prior["metadata_matches"] and prior["file_identity"]==fid)
            sha=None
            if not same and prior is None:
                possible={h for alias,h in aliases.get(self._alias_key(fid,size,mtime),())
                          if alias!=os.path.normcase(str(path))}
                if len(possible)==1:
                    sha=possible.pop()
            indexed=prior if same and prior["availability"]=="present" else self._register(entry_id,sha)
            digest=indexed["current_sha256"]
            descriptors=self._matchup_descriptors(digest)
            modes=[m for m in MODES if self.scope(m) in descriptors]
            status="analyzed" if mode in modes else "not_analyzed"
            if indexed["status"]=="changed" or (not digest and indexed["previous_cached"]):
                status="changed"
            replay=self.db.get_replay_state(digest) if modes else None
            why=None
            if status=="not_analyzed" and self._requires_evidence_upgrade(digest,mode):
                status="needs_rescout"
                why=EVIDENCE_UPGRADE
            elif status=="not_analyzed" and not modes and self.db.has_analysis(digest):
                why="Saved analysis uses a different parser, evidence version, or callout overlay. Scout this version."
            with self.lock:
                if (entry_id,mode) in self.failures:
                    status="failed"
                    why=self.failures[(entry_id,mode)]
                if any(j["id"]==entry_id and j["mode"]==mode and j["status"]=="analyzing" for j in self.jobs.values()):
                    status="analyzing"
            from .scout_zones import has_zone_timings
            map_name=indexed.get("map_name")
            row.update(status=status,availableModes=modes,mapName=map_name,
                       has_zone_timings=has_zone_timings(map_name) if map_name else None,
                       lastViewedMode=(replay or {}).get("mode"))
            if modes and status in ("analyzed","not_analyzed") and indexed["last_analyzed_sha256"]==digest:
                desc=descriptors[self.scope(mode if mode in modes else modes[0])]
                key=self.matchups.key(digest,desc)
                found,pair=self.matchups.get(key)
                if not found and desc["payload_bytes"]<=matchup.MAX_BACKFILL_COMPRESSED:
                    remaining=matchup.MAX_BACKFILL_TOTAL-backfill_bytes
                    if backfill_rows>=matchup.MAX_BACKFILL_ROWS or remaining<1:
                        matchups_pending=True
                    else:
                        cap=min(remaining,matchup.MAX_BACKFILL_DECODED)
                        data,used,oversized=self.db.read_matchup_evidence(
                            digest,desc,max_compressed=matchup.MAX_BACKFILL_COMPRESSED,max_decoded=cap)
                        backfill_rows+=1
                        backfill_bytes+=used
                        if oversized:
                            if cap<matchup.MAX_BACKFILL_DECODED:
                                matchups_pending=True
                            else:
                                # Negative memo avoids repeat inflate; explicit Open can replace it.
                                self.matchups.add(key,None)
                        else:
                            pair=matchup.matchup_from_evidence(data,digest)
                            self.matchups.add(key,pair)
                if pair:
                    row["teamMatchup"]=list(pair)
            elif not modes and status=="not_analyzed" and not why:
                row["canIdentifyTeams"]=True
                found,hint=self.matchups.get(self._hint_key(path,size,mtime,fid))
                if found:
                    row.update(self._hint_result(hint))
            if why:
                row["error"]=why
        self.matchups.flush()
        if matchups_pending:
            value["matchupsPending"]=True
        # A truncated listing or inaccessible drive is not proof of deletion.
        if not value.get("limited"):
            # Only verified, scanned roots are eligible for missing-file bookkeeping.
            # A nested directory skipped for safety or access is never proof of deletion.
            for root in self.service.active_paths():
                for saved in self.db.list_files(root):
                    if saved["path_key"] in paths:
                        continue
                    p=Path(saved["display_path"])
                    try:
                        p.lstat()
                    except FileNotFoundError:
                        availability="missing" if root.is_dir() else "unavailable"
                    except OSError:
                        availability="unavailable"
                    else:
                        availability="unavailable"  # skipped or not safely accessible
                    self.db.mark_availability(p,availability)
        return value

    def add_folder(self, folder, mode):
        return self.inventory(mode,self.service.add(folder))

    def remove_folder(self, root_id, mode):
        return self.inventory(mode,self.service.remove(root_id))

    def _digest_open(self, entry_id, mode):
        indexed = self._register(entry_id,self.fingerprint(entry_id))
        if indexed["status"]=="changed":
            raise LibraryError("This recording changed. Refresh and choose Re-scout.")
        return indexed["current_sha256"]

    def _cached(self, digest, mode):
        from .scout_saved_rules import join_report, refresh_report_findings
        row = self.db.load_analysis(digest, rules_version=self.rules, **self.versions(mode))
        if row is None:
            return None,None
        findings=row["findings"]
        if findings is None:
            findings=refresh_report_findings(row["evidence"])
            self.db.save_findings(row["evidence_id"],self.rules,findings)
        payload=join_report(row["evidence"],findings)
        self._remember_matchup(digest,mode,row["evidence_id"],row["evidence"])
        return payload,row["replay_state"]

    def open(self, entry_id, mode):
        digest=self._digest_open(entry_id,mode)
        path = self.service.entry_info(entry_id)[0]
        try:
            payload,state = self._cached(digest,mode)
        except ValueError as exc:
            self.failures[(entry_id,mode)]="Saved evidence is insufficient for these rules. Choose Retry to re-scout."
            raise LibraryError(self.failures[(entry_id,mode)]) from exc
        if payload is None:
            if self._requires_evidence_upgrade(digest,mode):
                raise LibraryError(f"{EVIDENCE_UPGRADE}. Choose Re-scout.")
            raise LibraryError("No compatible saved analysis for this mode. Scout it first.")
        self.service.check_ticket(entry_id)
        self.db.mark_open(path,digest)
        payload.update(sourceName=path.name)
        payload["recording"].update(sourceName=path.name)
        pins={row["round"]:{m["tick"] for m in row["moments"] if type(m.get("tick")) is int}
              for row in payload["rounds"]}
        if len(self.opened)>512:
            self.opened.pop(next(iter(self.opened)))
        self.opened[(entry_id,mode)]=(digest,pins)
        if state and state.get("mode")==mode:
            if state.get("tick") in pins.get(state.get("roundNumber"),()):
                payload["replayState"]=state
            else:
                payload["replayState"]=None
                payload["restoreMessage"]="The previously saved tick is not available in this replay."
        else:
            payload["replayState"]=None
        self._note_cache_hit()
        return payload

    def remember(self, args):
        entry_id,mode=args["id"],args["mode"]
        opened=self.opened.get((entry_id,mode))
        if (not opened or type(args.get("roundNumber")) is not int or type(args.get("tick")) is not int
                or args["tick"] not in opened[1].get(args["roundNumber"],())):
            raise LibraryError("Choose a recorded moment in the open demo.")
        # Do not read/hash a whole recording every time the scrubber moves. Bind to the exact
        # previously opened bytes, not whichever different data later appears at the same name.
        sel=args.get("selection",{})
        if not isinstance(sel,dict) or set(sel)-{"map","team","side","view","firstKill","economy","mode","momentId"} or (
            "momentId" in sel and (not isinstance(sel["momentId"],str) or len(sel["momentId"])>160)) or any(
            not isinstance(v,(str,bool,int,type(None))) or isinstance(v,str) and len(v)>255 for v in sel.values()
        ):
            raise LibraryError("Invalid saved replay selection.")
        self.db.save_replay_state(opened[0],dict(mode=mode,roundNumber=args["roundNumber"],tick=args["tick"],selection=sel))
        return {"ok":True}

    def _analyze(self, entry_id, mode, force=False, *, count_cache=False, refresh_telemetry=False,
                 expected_sha=None, expected_round=None):
        from .scout_server import DEMO_MAGIC, _expand_zst, _recording_payload, _run_worker
        from .scout_saved_rules import split_report
        path,size,mt,fid=self.service.entry_info(entry_id)
        with TemporaryDirectory(prefix="bobby-local-scout-") as tmp:
            comp=path.name.lower().endswith(".dem.zst")
            demo=Path(tmp,"selected.dem")
            staged=Path(tmp,"selected.dem.zst") if comp else demo
            self.service.snapshot(entry_id,staged)
            if comp:
                digest=_expand_zst(staged,demo)
            else:
                with demo.open("rb") as stream:
                    digest=hashlib.file_digest(stream,"sha256").hexdigest()
            if expected_sha is not None and digest!=expected_sha:
                raise LibraryError("The recording changed. Player stats were not refreshed.")
            with demo.open("rb") as stream:
                if stream.read(8)!=DEMO_MAGIC:
                    raise LibraryError("The file is not a CS2 PBDEMS2 recording.")
            indexed=self.db.record_file(path,size,mt,digest,file_identity=fid)
            if not force:
                try:
                    cached,_=self._cached(digest,mode)
                except ValueError:
                    cached=None
                if cached is not None:
                    self.service.check_ticket(entry_id)
                    self.db.mark_open(path,digest)
                    cached["sourceName"]=path.name
                    cached["recording"]["sourceName"]=path.name
                    if count_cache:
                        self._note_cache_hit()
                    return cached
            rescout=indexed["status"]=="changed" or self.db.has_analysis(digest,coverage_key=self.scope(mode))
            def start_parser():
                self.note_parser_start(rescout=rescout)
            if self.server.strict_map:
                rows,capture=_run_worker(demo,None,overlay=self.server.overlay,mode=mode,save_inputs=True,on_start=start_parser)
            else:
                start_parser()
                rows=(self.server.analyzer(demo,None,mode=mode) if mode!="pistols" else self.server.analyzer(demo,None))
                capture={}
            payload=_recording_payload(rows,digest,path.name,None,strict_map=self.server.strict_map,mode=mode)
            if refresh_telemetry and not any((row.get("player_states") or {}).get("samples")
                                             for row in payload["rounds"] if expected_round is None or row.get("round")==expected_round):
                raise LibraryError("No exact HP or loadout samples were available. Existing analysis was kept.")
            evidence,findings=split_report(payload,capture)
            self.service.check_ticket(entry_id)
            evidence_id=self.db.save_analysis(digest,rules_version=self.rules,evidence=evidence,findings=findings,
                                              map_name=payload.get("mapKey") or payload.get("map"),path=path,**self.versions(mode))
            self._remember_matchup(digest,mode,evidence_id,evidence)
            return payload

    def _invalidate_reset(self):
        self.plans={token:entry for token,entry in self.plans.items() if entry[0]!="reset"}

    def scout_sync(self, entry_id, mode):
        """Guard library maintenance for the legacy synchronous path too."""
        self.service.entry_info(entry_id)
        with self.lock:
            self._invalidate_reset()
            self.direct_work+=1
        try:
            return self._analyze(entry_id,mode,count_cache=True)
        finally:
            with self.lock:
                self.direct_work-=1

    def start(self, entry_id, mode, *, refresh_telemetry=False, expected_sha=None, expected_round=None):
        self.service.entry_info(entry_id)
        with self.lock:
            for job_id,job in self.jobs.items():
                if job["status"]=="analyzing" and (job["id"],job["mode"])==(entry_id,mode):
                    if refresh_telemetry and (not job.get("refreshTelemetry") or
                            expected_sha is not None and (job.get("expectedSha"),job.get("expectedRound"))!=(expected_sha,expected_round)):
                        raise LibraryError("This demo is already being analyzed. Let it finish before refreshing telemetry.")
                    return {"jobId":job_id,"status":"analyzing"}
            if sum(j["status"]=="analyzing" for j in self.jobs.values())>=5:
                raise LibraryError("Five demos are already queued. Wait for one to finish.")
            while len(self.jobs)>=32:
                old=next(k for k,v in self.jobs.items() if v["status"]!="analyzing")
                del self.jobs[old]
            self._invalidate_reset()
            job_id=secrets.token_hex(16)
            force=refresh_telemetry or (entry_id,mode) in self.failures
            self.failures.pop((entry_id,mode),None)
            self.jobs[job_id]={"id":entry_id,"mode":mode,"status":"analyzing","stage":"queued",
                               "refreshTelemetry":refresh_telemetry,"expectedSha":expected_sha,"expectedRound":expected_round}
            self.pool.submit(self._execute,job_id,entry_id,mode,force,refresh_telemetry,expected_sha,expected_round)
            return {"jobId":job_id,"status":"analyzing"}

    def _execute(self, job,entry_id,mode,force,refresh_telemetry=False,expected_sha=None,expected_round=None):
        with self.lock:
            self.jobs[job]["stage"]="processing"
        try:
            self._analyze(entry_id,mode,force,refresh_telemetry=refresh_telemetry,expected_sha=expected_sha,expected_round=expected_round)
        except Exception as exc:
            from .scout_server import RequestError
            msg=(str(exc) if isinstance(exc,(RequestError,LibraryError,StorageError)) else
                 "CS2.AI could not finish analyzing this demo. Refresh or retry.")
            with self.lock:
                self.jobs[job].update(status="failed",stage="failed",error=msg)
                if not refresh_telemetry:
                    if len(self.failures)>512:
                        self.failures.pop(next(iter(self.failures)))
                    self.failures[(entry_id,mode)]=msg
        else:
            with self.lock:
                self.jobs[job].update(status="complete",stage="complete")

    def job(self,job_id):
        with self.lock:
            job=self.jobs.get(job_id)
            if job is None:
                raise LibraryError("This analysis job expired. Refresh your folder.")
            return {k:v for k,v in job.items() if k in ("status","stage","error")}

    @staticmethod
    def _audit_meta(row):
        return {k:row.get(k) for k in _AUDIT_FIELDS}

    def _audit_source(self,args):
        row=self.db.get_audit_payload(args["demo_sha256"],args["coverage_key"])
        if row is None:
            raise LibraryError("No saved analysis exists for this recording and coverage.")
        return row

    @staticmethod
    def _extract_review_rows(row):
        from .scout_review import iter_items
        return iter_items(**{k:row.get(k) for k in ("demo_sha256","map_name","filename","coverage_key",
                                                   "evidence","findings")})

    def _queue_rows(self, meta):
        from itertools import islice
        cache_key=tuple(meta.get(k) for k in ("demo_sha256","coverage_key","evidence_id","rules_version",
                                              "findings_computed_at","filename"))
        stored=self._review_rows.get(cache_key)
        if stored is not None:
            self._review_rows.move_to_end(cache_key)
            return stored
        row=self._audit_source(meta)
        self.saved_team_names.observe(row)
        rows=list(islice(self._extract_review_rows(row),MAX_ITEMS_PER_COVERAGE+1))
        stored=(rows[:MAX_ITEMS_PER_COVERAGE],len(rows)>MAX_ITEMS_PER_COVERAGE)
        self._review_rows[cache_key]=stored
        while len(self._review_rows)>MAX_REVIEW_COVERAGES:
            self._review_rows.popitem(last=False)
        return stored

    def studio_refresh_player_states(self,args):
        digest,number=args["demo_hash"],args["round_number"]
        mode=args["coverage_key"].partition(":")[0]
        from .scout_studio import _round_for
        try:
            if _round_for(self.studio._saved(digest,args["coverage_key"]),number) is None:
                raise ValueError
        except (ValueError,KeyError,TypeError,AttributeError) as exc:
            raise LibraryError("The exact saved round is unavailable. Nothing was refreshed.") from exc
        for entry_id in self.service.current_entry_ids():
            try:
                path,size,mtime,identity=self.service.entry_info(entry_id)
            except LibraryError:
                continue
            row=self.db.lookup_file(path,size,mtime)
            if (row and row["metadata_matches"] and row["file_identity"]==identity and
                    row["availability"]=="present" and row["current_sha256"]==digest):
                return self.start(entry_id,mode,refresh_telemetry=True,expected_sha=digest,expected_round=number)
        raise LibraryError("Open the demo’s folder or All folders from Home, then retry. No recording was changed.")

    def studio_open(self,args):
        result=self.studio.open(args)
        self._note_cache_hit()
        return result

    def review_queue(self,args):
        from .scout_review import merge_items, review_map_filters, review_map_matches, review_map_options
        map_name,hide=review_map_filters(args)
        catalogs=self.db.list_saved_coverages()
        coverage_truncated=len(catalogs)>MAX_REVIEW_COVERAGES
        visible=catalogs[:MAX_REVIEW_COVERAGES]  # Full Inspector catalog, not queue filters.
        # Apply the scope before the queue's per-request coverage cap, so a
        # large unrelated map cannot crowd out a specifically requested map.
        # Older rows without catalog map metadata can still be verified by
        # their saved report (never by the filename or the original demo).
        selected=[row for row in catalogs if not row.get("map_name")
                  or review_map_matches(row["map_name"],map_name,hide)]
        items=[]
        unreadable=0
        truncated=len(selected)>MAX_REVIEW_COVERAGES
        for row in selected[:MAX_REVIEW_COVERAGES]:
            try:
                batch,cut=self._queue_rows(row)
                items.extend({**item,"flags":list(item["flags"])} for item in batch)
                truncated|=cut
            except (KeyError,TypeError,ValueError):
                unreadable+=1
        labels=self.db.list_review_labels(limit=MAX_VERDICTS+1)
        truncated|=len(labels)>MAX_VERDICTS
        group=args.get("filter","unsure")
        if group=="reviewed":
            # Historical labels survive cleanups which removed replay payloads.
            # Keep their known leaf name without opening or even stat'ing the source.
            names={}
            for f in sorted(self.db.list_files(),key=lambda f:f["availability"]!="present"):
                for digest in (f["current_sha256"],f["last_analyzed_sha256"]):
                    if digest:
                        names.setdefault(digest, (f["filename"],f["map_name"]))
            labels=[{**rec,"filename":names.get(rec["demo_sha256"],(None,None))[0],
                     "map_name":names.get(rec["demo_sha256"],(None,None))[1]} for rec in labels]
        rows=[row for row in merge_items(items,labels[:MAX_VERDICTS])
              if group in row["flags"] and review_map_matches(row.get("map_name"),map_name,hide)]
        start,size=args.get("offset",0),args.get("limit",50)
        end=start+size
        return {"items":rows[start:end],"next_offset":end if end<len(rows) else None,
                "total_count":len(rows),"truncated":truncated,"unreadable_count":unreadable,
                "demos":[{**self._audit_meta(row),"team_names":row["team_names"]}
                         for row in self.saved_team_names.decorate(visible)],"demos_truncated":coverage_truncated,
                "maps":review_map_options()}

    def _review_anchor(self,args):
        from .scout_review import review_key
        from .scout_saved_rules import join_report
        row=self._audit_source(args)
        try:
            candidates=[item for item in self._extract_review_rows(row) if review_key(item)==review_key(args)]
            if len(candidates)!=1 or not candidates[0]["reviewable"] or not candidates[0]["can_jump"]:
                raise ValueError
            item=candidates[0]
            report=join_report(row["evidence"],row["findings"])
            rounds=[r for r in report["rounds"] if type(r.get("round")) is int and r["round"]==args["round_number"]]
            if report.get("demoSha256")!=args["demo_sha256"] or len(rounds)!=1:
                raise ValueError
            ticks=[m for m in rounds[0]["moments"] if type(m.get("tick")) is int and
                   m["tick"]==args["target_tick"] and m.get("id")==item["moment_id"]]
            if len(ticks)!=1 or not isinstance(item["moment_id"],str) or not item["moment_id"]:
                raise ValueError
        except (KeyError,TypeError,ValueError):
            raise LibraryError("The exact saved finding or replay marker is unavailable. Refresh the queue.") from None
        return row,item,report

    def review_open(self,args):
        source,item,report=self._review_anchor(args)
        # Only the trusted saved payload, never the original demo or its current pathname.
        name=source.get("filename")
        if name:
            report["sourceName"]=name
            report["recording"]={**report["recording"],"sourceName":name}
        self._note_cache_hit()
        return {"report":report,**{k:item.get(k) for k in ("moment_id","round_number","target_tick","side","team")}}

    def review_save(self,args):
        source,item,_=self._review_anchor(args)
        label=self.db.save_review_label(args["demo_sha256"],round_number=args["round_number"],
                                        rule_key=args["rule_key"],target_tick=args["target_tick"],
                                        bobby_label=item["bobby_label"],verdict=args["verdict"],
                                        note=args.get("note",""),evidence_id=source["evidence_id"])
        return {"label":label}

    def export_audit(self,args):
        from .scout_review import coverage_summary
        if args["mode"]=="verdicts":
            rows=self.db.list_review_labels(limit=MAX_VERDICTS+1)
            if len(rows)>MAX_VERDICTS:
                raise LibraryError("Too many saved verdicts for a single export. The complete data was kept.")
            return {"review_labels":rows}
        row=self._audit_source(args)
        summary={**self._audit_meta(row),"coverage_summary":coverage_summary(row["evidence"])}
        if args.get("metadata_only"):
            return summary
        return {**summary,"parsed_evidence":row["evidence"],"rule_findings":row["findings"]}

    def storage(self):
        summary=self.db.summary()
        # Leaf labels only, prefer a present path over a missing alias; never return full paths.
        names={}
        for f in sorted(self.db.list_files(),key=lambda f:f["availability"]!="present"):
            for h in (f["current_sha256"],f["last_analyzed_sha256"]):
                if h:
                    names.setdefault(h,f["filename"])
        return {"dbBytes":summary["total_bytes"],"dbFileBytes":summary["db_bytes"],"walBytes":summary["wal_bytes"],
                "analyzedCount":summary["analyzed_count"],"missingCount":summary["missing_count"],
                "analyses":[{"sha256":r["demo_sha256"],"name":names.get(r["demo_sha256"]),"mapName":r["map_name"],"analyzedAt":r["analyzed_at"]}
                            for r in self.db.list_analyses()]}

    def maintenance(self,action,args):
        if action=="storage":
            return self.storage()
        with self.lock:
            if self.direct_work or any(j["status"]=="analyzing" for j in self.jobs.values()):
                raise LibraryError("Wait for active Scout jobs to finish before managing storage.")
            if action=="optimize":
                result=self.db.optimize()
                return {**self.storage(),"reclaimedBytes":result["reclaimed_bytes"]}
            if action=="cleanup-preview":
                kind=args.get("kind")
                if kind not in ("missing","old","individual","reset"):
                    raise LibraryError("Choose a cleanup type.")
                if kind=="individual" and not isinstance(args.get("sha256"),str):
                    raise LibraryError("Choose a saved analysis.")
                if kind=="missing":
                    removal=self.db.orphan_cleanup_preview()
                    token=secrets.token_hex(16)
                    snapshot=(removal["hashes"],removal["review_snapshot"])
                    self.plans={token:(kind,None,snapshot,monotonic()+180)}
                    return {"count":removal["count"],"token":token,
                            "review_labels_count":removal["verdict_count"],"review_notes_count":removal["note_count"]}
                if kind=="reset":
                    snapshot=self.db.reset_snapshot()
                    count=len({sha for _,sha in snapshot})
                else:
                    snapshot=tuple(self.db.cleanup_candidates(kind,days=args.get("days"),sha=args.get("sha256")))
                    count=len(snapshot)
                token=secrets.token_hex(16)
                self.plans={token:(kind,args.get("days"),snapshot,monotonic()+180)}
                return {"count":count,"token":token}
            entry=self.plans.pop(args.get("token"),None)
            if not entry or monotonic()>entry[3]:
                raise LibraryError("Preview the cleanup again before confirming.")
            kind,days,hashes,_=entry
            if kind=="missing":
                counts=self.db.prune_missing_with_review_impact(*hashes)
                if counts["count"]:
                    self.matchups.forget(hashes[0])
                self._review_rows.clear()
                return {"removed":counts["count"],"review_labels_count":counts["verdict_count"],
                        "review_notes_count":counts["note_count"]}
            if kind=="reset":
                count=self.db.reset_analyses(hashes)
                self.matchups.forget()
                self._review_rows.clear()
                self.opened.clear()
                self.failures.clear()
                self.jobs.clear()
                return {"removed":count}
            count=(self.db.prune_older_than(days,hashes) if kind=="old" else
                   self.db.delete_analysis(hashes[0]) if hashes else 0)
            if count:
                self.matchups.forget(hashes)
                self._review_rows.clear()
            return {"removed":count}

    def close(self):
        self.pool.shutdown(wait=True,cancel_futures=True)
