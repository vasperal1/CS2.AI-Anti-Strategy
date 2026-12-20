"""Native-authenticated folder service, synthetic fixtures. No user folders or network beyond loopback."""
from contextlib import closing
import http.client
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic, sleep
import unittest
from unittest.mock import patch

from bobby.scout_library import ScoutLibrary
from bobby.scout_server import DEMO_MAGIC, create_server
from bobby.scout_storage import ScoutStorage
from test_scout_batch_http import fixture_round, ROOT


class LocalHTTP(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="bobby-native-http-")
        self.addCleanup(tmp.cleanup)
        self.work=Path(tmp.name)
        self.folder=self.work/"Fixture Folder"
        self.folder.mkdir()
        self.demo=self.folder/"DifferentMap.dem"
        self.demo.write_bytes(DEMO_MAGIC+b"fixture")
        self.db=ScoutStorage(self.work/"settings"/"library.sqlite3")
        self.service=ScoutLibrary(self.work/"settings"/"folder.json",cap_bytes=4096)
        self.token="4"*64
        self.block=Event()
        self.block.set()
        self.started=Event()
        self.calls=[]
        self.inject_error=False

        def fake(demo,team,mode="pistols"):
            self.calls.append(mode)
            self.started.set()
            if not self.block.wait(4):
                raise RuntimeError("test timeout")
            if self.inject_error:
                raise ValueError(str(self.folder)) # private error must be sanitized
            return [fixture_round(1)]
        self.server=create_server(web_dir=ROOT/"web",analyzer=fake,
                                  library=(self.service,self.token,Path("mock.exe"),self.db))
        th=Thread(target=self.server.serve_forever,kwargs={"poll_interval":0.01},daemon=True)
        th.start()
        def stop():
            self.block.set(); self.server.shutdown(); th.join(5); self.server.server_close()
        self.addCleanup(stop)
        with patch("bobby.scout_server._pick_library_folder",return_value=self.folder):
            status,picked=self.post("pick")
        self.assertEqual(status,200)
        self.eid=picked["entries"][0]["id"]
        self.selector={"id":self.eid,"mode":"pistols"}

    def post(self,action,body=None,token=None,origin=None):
        headers={"Origin":origin or "http://"+self.server.authority,
                 "X-Bobby-Library-Token":self.token if token is None else token}
        if body is not None:
            headers["Content-Type"]="application/json"
            body=json.dumps(body)
        with closing(http.client.HTTPConnection("127.0.0.1",self.server.server_port,timeout=6)) as c:
            c.request("POST","/api/library/"+action,headers=headers,body=body)
            with c.getresponse() as r:
                out=json.load(r)
                # The authenticated native folder DTO alone can disclose these
                # paths, never an error, replay, Tools, summary, or download.
                if action not in ("pick","inventory","disconnect") or r.status!=200:
                    self.assertNotIn(json.dumps(str(self.folder))[1:-1],json.dumps(out))
                    self.assertNotIn("folderPath",out)
                    self.assertNotIn("filePath",json.dumps(out))
                return r.status,out

    def wait(self,job):
        end=monotonic()+5
        while monotonic()<end:
            status,out=self.post("job",{"jobId":job})
            self.assertEqual(status,200)
            if out["status"]!="analyzing":
                return out
            sleep(.005)
        self.fail("Scout did not finish")

    def test_paths_only_in_authorized_ready_native_inventory(self):
        # Use trusted native picker simulation: no paths in the browser body.
        # Unicode and spaces must round-trip without being treated as a URL.
        secondary=self.folder/"résumé replay.dem"
        secondary.write_bytes(DEMO_MAGIC+b"other fixture contents")
        with patch("bobby.scout_server._pick_library_folder",return_value=self.folder):
            status,picked=self.post("pick")
        self.assertEqual(status,200)
        self.assertEqual(picked["folderPath"],str(self.folder))
        entries={row["name"]:row for row in picked["entries"]}
        self.assertEqual(entries[secondary.name]["filePath"],str(secondary))
        self.assertEqual(entries[self.demo.name]["filePath"],str(self.demo))
        _,updated=self.post("inventory")
        self.assertEqual(updated["folderPath"],str(self.folder))
        self.assertEqual(updated["entries"],picked["entries"])
        for kwargs in ({"token":""},{"token":"f"*64},{"origin":"https://different-origin.invalid"}):
            self.assertEqual(self.post("inventory",**kwargs)[0],403)
            self.assertEqual(self.post("pick",**kwargs)[0],403)
        self.assertEqual(self.post("start",{"path":str(self.demo)})[0],400)
        self.assertEqual(self.post("open",{"id":str(self.demo)})[0],400)
        self.assertFalse(self.calls)
        new_location=self.work/"Former Fixture Folder"
        self.folder.rename(new_location)
        _,stale=self.post("inventory")
        self.assertEqual(stale["status"],"stale")
        self.assertNotIn("folderPath",stale)
        self.assertEqual(stale["entries"],[])
        self.assertNotIn(os.fspath(new_location),json.dumps(stale))

    def test_multi_root_and_recursive_settings_survive_restart_without_reading_bytes(self):
        from bobby.scout_folders import ScoutFolders
        # The primary folder and a nested root overlap once recursion is enabled.
        parent=self.folder
        nested=parent/"nested";nested.mkdir()
        (nested/"one.dem").write_bytes(DEMO_MAGIC+b"alpha")
        deep=nested/"inside";deep.mkdir()
        (deep/"two.dem").write_bytes(DEMO_MAGIC+b"beta")
        self.assertEqual(len(self.post("inventory")[1]["entries"]),1)
        with patch("bobby.scout_server._pick_library_folder",return_value=nested):
            status,added=self.post("pick")
        self.assertEqual(status,200)
        self.assertEqual(len(added["roots"]),2)
        ids={row["name"]:row["id"] for row in added["roots"]}
        self.assertEqual(added["rootId"],"all")
        self.assertFalse(added["includeSubfolders"])
        self.assertEqual({r["name"] for r in added["entries"]},{self.demo.name,"one.dem"})
        with patch.object(self.server.local,"fingerprint",side_effect=AssertionError("scan attempted hashing")):
            status,expanded=self.post("inventory",{"includeSubfolders":True})
            self.assertEqual(status,200)
            paths=[e["filePath"] for e in expanded["entries"]]
            self.assertEqual(len(paths),len(set(paths)))
            self.assertEqual(set(paths),{str(self.demo),str(nested/"one.dem"),str(deep/"two.dem")})
            self.assertTrue(expanded["includeSubfolders"])
            status,focused=self.post("inventory",{"rootId":ids["nested"]})
            self.assertEqual(status,200)
            self.assertEqual(focused["folderPath"],str(nested))
            self.assertEqual({r["name"] for r in focused["entries"]},{"one.dem","two.dem"})
            self.assertEqual(self.post("inventory",{"includeSubfolders":1})[0],400)
            self.assertEqual(self.post("inventory",{"rootId":str(nested)})[0],400)
        # Independent native service instance, same persisted configuration.
        reloaded=ScoutFolders(self.service).inventory()
        self.assertEqual((reloaded["includeSubfolders"],reloaded["rootId"]),(True,ids["nested"]))
        self.assertEqual(self.post("inventory",{"rootId":"all"})[0],200)
        self.assertGreaterEqual(self.post("disconnect")[0],400)
        self.assertEqual(self.post("disconnect",{"rootId":ids[parent.name]})[0],200)
        reloaded=ScoutFolders(self.service).inventory()
        self.assertEqual([r["name"] for r in reloaded["roots"]],["nested"])
        self.assertTrue(self.demo.is_file())
        self.assertTrue((deep/"two.dem").is_file())
        self.assertFalse(self.calls)

    def test_offline_root_stays_in_selector_and_other_root_still_loads(self):
        other=self.work/"Other folder";other.mkdir()
        source=other/"other.dem";source.write_bytes(DEMO_MAGIC+b"other")
        with patch("bobby.scout_server._pick_library_folder",return_value=other):
            self.assertEqual(self.post("pick")[0],200)
        gone=self.work/"Offline root"
        self.folder.rename(gone)
        _,state=self.post("inventory")
        self.assertEqual(state["status"],"ready")
        self.assertEqual({r["status"] for r in state["roots"]},{"ready","stale"})
        self.assertEqual([r["filePath"] for r in state["entries"]],[str(source)])
        job=self.post("start",{"id":state["entries"][0]["id"]})[1]
        self.assertEqual(self.wait(job["jobId"])["status"],"complete")
        self.assertEqual(self.post("open",{"id":state["entries"][0]["id"]})[0],200)
        self.assertEqual(self.calls,["pistols"])

    def test_legacy_root_migrates_and_same_size_copy_is_not_read_during_inventory(self):
        from bobby.scout_folders import ScoutFolders
        initial=self.work/"Legacy";initial.mkdir()
        underlying=ScoutLibrary(self.work/"old"/"folder.json",cap_bytes=4096)
        underlying.configure(initial)
        original_record=underlying.config_path.read_bytes()
        scan=ScoutFolders(underlying).inventory()
        self.assertEqual(scan["folderPath"],str(initial))
        self.assertFalse(scan["includeSubfolders"])
        self.assertEqual(underlying.config_path.read_bytes(),original_record)
        job=self.post("start",self.selector)[1]
        self.assertEqual(self.wait(job["jobId"])["status"],"complete")
        (self.folder/"duplicate.dem").write_bytes(self.demo.read_bytes())
        with patch.object(self.server.local,"fingerprint",side_effect=AssertionError("list read demo content")):
            rows=self.post("inventory")[1]["entries"]
            self.assertEqual({r["name"]:r["status"] for r in rows},
                             {self.demo.name:"analyzed","duplicate.dem":"not_analyzed"})
        duplicate=next(r for r in rows if r["name"]=="duplicate.dem")
        second=self.post("start",{"id":duplicate["id"]})[1]
        self.assertEqual(self.wait(second["jobId"])["status"],"complete")
        self.assertEqual(self.calls,["pistols"],"Explicit identical copy should reuse cached analysis")

    def test_all_folder_cap_is_visible_and_keeps_rows_from_each_root(self):
        other=self.work/"A second root";other.mkdir()
        (other/"other.dem").write_bytes(DEMO_MAGIC+b"other")
        for n in range(6):
            (self.folder/f"extra{n}.dem").write_bytes(DEMO_MAGIC+b"fixture")
        with patch("bobby.scout_server._pick_library_folder",return_value=other), \
                patch("bobby.scout_folders.MAX_ENTRIES",2),patch("bobby.scout_folders.MAX_SCAN",14):
            status,all_sources=self.post("pick")
            self.assertEqual(status,200)
            self.assertTrue(all_sources["limited"])
            self.assertEqual(len(all_sources["entries"]),2)
            self.assertEqual({r["rootId"] for r in all_sources["entries"]},
                             {r["id"] for r in all_sources["roots"]})
            self.assertLessEqual(all_sources["scanned"],14)
            self.assertFalse(self.calls)

    def test_open_never_enqueues_and_storage_requires_token(self):
        self.assertGreaterEqual(self.post("open",self.selector)[0],400)
        self.assertEqual(self.post("storage",token="f"*64)[0],403)
        self.assertEqual(self.post("start",{"id":self.eid,"mode":[]})[0],400)
        self.assertEqual(self.post("cleanup-preview",{"kind":"old","days":33})[0],422)
        self.assertFalse(self.calls)

    def test_queue_dedupes_concurrent_requests_and_retry(self):
        self.inject_error=True
        self.block.clear()
        _,one=self.post("start",self.selector)
        self.assertTrue(self.started.wait(2))
        _,two=self.post("start",self.selector)
        self.assertEqual(one,two)
        self.assertGreaterEqual(self.post("optimize")[0],400)
        self.block.set()
        self.assertEqual(self.wait(one["jobId"])["status"],"failed")
        self.assertEqual(self.post("inventory")[1]["entries"][0]["status"],"failed")
        self.inject_error=False
        retry=self.post("start",self.selector)[1]
        self.assertEqual(self.wait(retry["jobId"])["status"],"complete")
        _,payload=self.post("open",self.selector)
        rnd=payload["rounds"][0]; point=rnd["moments"][0]
        state=dict(self.selector,roundNumber=rnd["round"],tick=point["tick"],selection={"momentId":point["id"]})
        self.assertEqual(self.post("state",state)[0],200)
        self.assertGreaterEqual(self.post("state",dict(state,tick=987654))[0],400)
        self.assertEqual(self.post("open",self.selector)[1]["replayState"]["selection"]["momentId"],point["id"])
        self.assertEqual(self.post("storage")[1]["analyses"][0]["name"],self.demo.name)
        self.assertEqual(self.calls,["pistols","pistols"])

    def test_reset_requires_confirmation_and_preserves_folder_and_recordings(self):
        raw=self.demo.read_bytes()
        job=self.post("start",self.selector)[1]
        self.assertEqual(self.wait(job["jobId"])["status"],"complete")
        _,payload=self.post("open",self.selector)
        row=payload["rounds"][0]
        state=dict(self.selector,roundNumber=row["round"],tick=row["moments"][0]["tick"])
        self.assertEqual(self.post("state",state)[0],200)
        self.assertEqual(self.post("cleanup-preview",{"kind":"reset","days":30})[0],400)
        status,preview=self.post("cleanup-preview",{"kind":"reset"})
        self.assertEqual((status,preview["count"]),(200,1))
        self.assertEqual(self.post("storage")[1]["analyzedCount"],1, "Preview must not erase anything")
        self.assertEqual(self.post("cleanup",{"token":preview["token"]},token="f"*64)[0],403)
        self.assertGreaterEqual(self.post("cleanup",{"token":"b"*32})[0],400)
        self.assertEqual(self.post("cleanup",{"token":preview["token"]}),(200,{"removed":1}))
        self.assertGreaterEqual(self.post("cleanup",{"token":preview["token"]})[0],400)
        self.assertEqual(self.post("storage")[1]["analyzedCount"],0)
        self.assertEqual(self.post("inventory")[1]["entries"][0]["status"],"not_analyzed")
        self.assertEqual(self.db.get_setting("active_folder"),str(self.folder))
        self.assertFalse(self.db.get_replay_state(payload["demoSha256"]))
        self.assertEqual(self.demo.read_bytes(),raw)
        self.assertGreaterEqual(self.post("state",state)[0],400)
        self.assertGreaterEqual(self.post("open",self.selector)[0],400)
        self.assertEqual(self.calls,["pistols"])

    def test_reset_rejects_running_or_queued_scouts_and_invalidates_stale_preview(self):
        _,preview=self.post("cleanup-preview",{"kind":"reset"})
        self.assertEqual(preview["count"],0)
        self.block.clear()
        _,running=self.post("start",self.selector)
        self.assertTrue(self.started.wait(2))
        _,queued=self.post("start",dict(self.selector,mode="regulation"))
        self.assertEqual(self.post("job",{"jobId":queued["jobId"]})[1]["stage"],"queued")
        self.assertGreaterEqual(self.post("cleanup-preview",{"kind":"reset"})[0],400)
        self.assertGreaterEqual(self.post("cleanup",{"token":preview["token"]})[0],400)
        self.block.set()
        self.assertEqual(self.wait(running["jobId"])["status"],"complete")
        self.wait(queued["jobId"])
        self.assertGreaterEqual(self.post("cleanup",{"token":preview["token"]})[0],400)
        self.assertEqual(self.post("storage")[1]["analyzedCount"],1)

    def test_changed_during_scout_never_commits_as_analyzed(self):
        self.block.clear()
        _,job=self.post("start",self.selector)
        self.assertTrue(self.started.wait(2))
        self.demo.write_bytes(DEMO_MAGIC+b"replacement data")
        self.block.set()
        self.assertEqual(self.wait(job["jobId"])["status"],"failed")
        self.assertEqual(self.post("storage")[1]["analyzedCount"],0)
        self.assertEqual(self.post("inventory")[1]["entries"][0]["status"],"not_analyzed")
