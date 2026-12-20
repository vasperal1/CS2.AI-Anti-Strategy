"""Allow only native-picker roots in the 5.2.1 desktop library.

The original one-folder settings record remains valid for rollback. A separate
user-private catalog remembers the approved roots and view preferences. Browser
messages may select opaque IDs, never path components.
"""

from contextlib import contextmanager
from itertools import zip_longest
import json
import os
import secrets
from threading import RLock

from .scout_library import (
    _ID, _STALE, _directory, _local_path, _none,
    LibraryError, MAX_ENTRIES, MAX_SCAN, ScoutLibrary,
)

MAX_ROOTS = 8
_CATALOG_CAP = 96 * 1024


def _empty():
    return {"version": 1, "includeSubfolders": False, "rootId": "all", "roots": []}


class _CatalogRoot(ScoutLibrary):
    def __init__(self, base, root):
        super().__init__(base.config_path, cap_bytes=base._cap, compressed_cap_bytes=base._compressed_cap)
        self.approved = (_local_path(root["folder"]), tuple(root["identity"]))

    def _settings(self):
        # ScoutFolders authenticated the private catalog, and ScoutLibrary
        # independently revalidates every filesystem handle and identity.
        return self.approved


class ScoutFolders:
    def __init__(self, legacy: ScoutLibrary):
        self.legacy = legacy
        self._name = legacy.config_path.name + ".roots.json"
        self._lock = RLock()
        self._children = {}
        self._tickets = {}
        self._available = ()
        self._active = None

    def _save(self, state):
        data = json.dumps(state,separators=(",",":"),ensure_ascii=False).encode()
        if len(data) > _CATALOG_CAP:
            raise LibraryError("The demo folder list exceeds the local settings limit.")
        with self.legacy._settings_dir(create=True) as parent:
            parent.save_settings(self._name,data)

    def _read(self):
        try:
            with self.legacy._settings_dir() as parent:
                with parent.source(self._name) as (stream, meta):
                    info=meta()
                    if os.name!="nt" and (info.owner!=os.getuid() or info.mode & 0o077):
                        raise LibraryError("Demo folder settings are not private.")
                    raw=stream.read(_CATALOG_CAP+1)
        except FileNotFoundError:
            # Migrate the existing trusted root, even if its disk is offline.
            state=_empty()
            try:
                path,identity=self.legacy._settings()
            except FileNotFoundError:
                return state
            state["roots"]=[{"id":secrets.token_hex(16),"folder":str(path),"identity":list(identity)}]
            self._save(state)
            return state
        try:
            if len(raw)>_CATALOG_CAP:
                raise ValueError
            state=json.loads(raw)
            if (type(state) is not dict or set(state)!=set(_empty()) or type(state["version"]) is not int
                    or state["version"]!=1 or type(state["includeSubfolders"]) is not bool
                    or type(state["roots"]) is not list or len(state["roots"])>MAX_ROOTS):
                raise ValueError
            ids=set()
            paths=set()
            for root in state["roots"]:
                if (type(root) is not dict or set(root)!={"id","folder","identity"}
                        or type(root["id"]) is not str or not _ID.fullmatch(root["id"])
                        or type(root["folder"]) is not str or str(_local_path(root["folder"]))!=root["folder"]
                        or type(root["identity"]) is not list or len(root["identity"]) not in (2,3)
                        or any(type(x) is not int and (type(x) is not str or len(x)>64) for x in root["identity"])):
                    raise ValueError
                key=os.path.normcase(root["folder"])
                if root["id"] in ids or key in paths:
                    raise ValueError
                ids.add(root["id"])
                paths.add(key)
            if type(state["rootId"]) is not str or (state["rootId"]!="all" and state["rootId"] not in ids):
                raise ValueError
            return state
        except (ValueError,TypeError,RecursionError):
            raise LibraryError("Saved demo folder settings are invalid.") from None

    def _change(self, args):
        if not args:
            return self._read()
        state=self._read()
        if "includeSubfolders" in args:
            state["includeSubfolders"]=args["includeSubfolders"]
        if "rootId" in args:
            root_id=args["rootId"]
            if root_id!="all" and not any(r["id"]==root_id for r in state["roots"]):
                raise LibraryError("This demo folder is no longer in the library.")
            state["rootId"]=root_id
        self._save(state)
        return state

    def inventory(self, change=None):
        with self._lock:
            try:
                state=self._change(change)
            except (OSError,LibraryError):
                if change:
                    raise
                self._tickets={}
                self._available=()
                self._active=None
                return {**_none("stale"),"roots":[],"rootId":"all","includeSubfolders":False}
            return self._scan(state)

    def add(self, folder):
        with self._lock:
            path=_local_path(folder)
            with _directory(path) as child:
                identity=list(child.meta.identity)
            state=self._read()
            duplicate=next((r for r in state["roots"]
                            if os.path.normcase(r["folder"])==os.path.normcase(str(path))),None)
            if duplicate is None:
                if len(state["roots"])>=MAX_ROOTS:
                    raise LibraryError(f"The library supports up to {MAX_ROOTS} folders. Remove one before adding another.")
                key=secrets.token_hex(16)
                state["roots"].append({"id":key,"folder":str(path),"identity":identity})
            else:
                # A user who explicitly picks a returning/replaced folder grants
                # fresh trust for that disk identity; old child tickets expire.
                key=duplicate["id"]
                duplicate.update(folder=str(path),identity=identity)
            if state["rootId"]!="all":
                state["rootId"]=key
            self._save(state)
            return self._scan(state)

    def remove(self, root_id=None):
        with self._lock:
            state=self._read()
            if root_id is None:
                root_id=state["rootId"]
                if root_id=="all":
                    if len(state["roots"])>1:
                        raise LibraryError("Select one demo folder before removing it.")
                    root_id=state["roots"][0]["id"] if state["roots"] else None
            if root_id is not None:
                roots=[r for r in state["roots"] if r["id"]!=root_id]
                if len(roots)==len(state["roots"]):
                    raise LibraryError("This demo folder is no longer in the library.")
                state["roots"]=roots
                if state["rootId"]==root_id:
                    state["rootId"]="all"
                self._save(state)
            return self._scan(state)

    def _scan(self,state):
        out={**_none("not-configured"),"roots":[],"rootId":state["rootId"],
             "includeSubfolders":state["includeSubfolders"]}
        self._tickets={}
        self._available=()
        self._active=None
        self._children={r["id"]:self._children[r["id"]] for r in state["roots"] if r["id"] in self._children}
        paths=set()
        available=[]
        selected=[]
        per_root=[]
        remaining_roots=sum(state["rootId"] in ("all",r["id"]) for r in state["roots"])
        for r in state["roots"]:
            path=_local_path(r["folder"])
            key=r["id"]
            label={"id":key,"name":path.name,"folderPath":str(path),"status":"unknown"}
            out["roots"].append(label)
            if state["rootId"] not in ("all",key):
                continue
            selected.append((label,path))
            # Each selected root gets a share of the metadata budget. An
            # early folder with thousands of other files cannot hide every later one.
            max_scan=(MAX_SCAN-out["scanned"]+remaining_roots-1)//remaining_roots
            remaining_roots-=1
            if max_scan<=0:
                out["limited"]=True
                continue
            child=self._children.get(key)
            if child is None or child.approved!=(path,tuple(r["identity"])):
                child=self._children[key]=_CatalogRoot(self.legacy,r)
            result=child.inventory(include_subfolders=state["includeSubfolders"],
                                   max_scan=max_scan,max_entries=MAX_ENTRIES)
            label["status"]=result["status"]
            if result["status"]!="ready":
                continue
            available.append(path)
            out["scanned"]+=result["scanned"]
            out["skipped"]+=result["skipped"]
            out["limited"]|=result["limited"]
            per_root.append([(key,child,row) for row in result["entries"]])
        # Pick rows round-robin, deduping canonical same-file paths. Keep the
        # final presentation alphabetical without starving any one root.
        for group in zip_longest(*per_root):
            for item in group:
                if item is None:
                    continue
                key,child,row=item
                ticket=row["id"]
                path_file=child.entry_info(ticket)[0]
                canonical=os.path.normcase(str(path_file))
                if canonical in paths:
                    continue
                if len(out["entries"])>=MAX_ENTRIES:
                    out["limited"]=True
                    break
                paths.add(canonical)
                self._tickets[ticket]=(key,child,state["includeSubfolders"])
                out["entries"].append({**row,"rootId":key,"filePath":str(path_file)})
            else:
                continue
            break
        if selected:
            out["status"]="ready" if available else "stale"
            if len(selected)==1:
                label,path=selected[0]
                out["folderName"]=label["name"]
                if label["status"]=="ready":
                    self._active=path
                    out["folderPath"]=str(path)
            else:
                out["folderName"]="All folders"
        self._available=tuple(available)
        out["entries"].sort(key=lambda r:(r["name"].casefold(),r["filePath"].casefold(),r["filePath"]))
        return out

    def active_path(self):
        return self._active

    def active_paths(self):
        return self._available

    def current_entry_ids(self):
        """Snapshot the existing trusted inventory without rescanning other roots."""
        with self._lock:
            return tuple(self._tickets)

    def entry_info(self,ticket):
        with self._lock:
            entry=self._tickets.get(ticket)
            if not entry:
                raise LibraryError(_STALE)
            return entry[1].entry_info(ticket)

    def _trusted(self,ticket):
        entry=self._tickets.get(ticket)
        if not entry:
            raise LibraryError(_STALE)
        key,child,includes=entry
        try:
            state=self._read()
            root=next((r for r in state["roots"] if r["id"]==key),None)
            valid=(root is not None and state["rootId"] in ("all",key)
                   and state["includeSubfolders"]==includes
                   and child.approved==(_local_path(root["folder"]),tuple(root["identity"])))
        except (OSError,LibraryError):
            raise LibraryError(_STALE) from None
        if not valid:
            raise LibraryError(_STALE)
        return child

    def snapshot(self,ticket,destination):
        with self._lock:
            return self._trusted(ticket).snapshot(ticket,destination)

    @contextmanager
    def verified_reader(self,ticket):
        # Root authorization is checked before and after the scoped read.
        with self._lock:
            with self._trusted(ticket).verified_reader(ticket) as source:
                yield source
                self._trusted(ticket)

    def check_ticket(self,ticket):
        with self._lock:
            self._trusted(ticket).check_ticket(ticket)
