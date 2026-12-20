"""Read-only dataset overlays and explicit exact-demo telemetry refresh."""
from copy import deepcopy
import os
import unittest
from unittest.mock import patch

from bobby.dataset_store import DatasetStore
from bobby.scout_library import LibraryError
from bobby.scout_server import DEMO_MAGIC, _with_zone_timing_status
import test_dataset_api_ui as service_fixture
import test_scout_studio_browser as browser_fixture


class DatasetOverlayHttpTests(unittest.TestCase):
    def setUp(self):
        self.base=service_fixture.DatasetHttpTests()
        self.addCleanup(self.base.doCleanups)
        self.base.setUp()
        self.local=self.base.server.local

    def test_exact_overlay_reads_agent_and_human_without_library_mutation(self):
        base=self.base
        store=DatasetStore(base.datasets,library_path=base.library_db)
        human=deepcopy(service_fixture.ROUND)
        human["round_verdict"]["T"]["primary_tactic"]="a_rush"
        store.import_json(human,"human","human")
        store.import_json(service_fixture.ROUND,"agent","agent")
        args={"demo_sha256":service_fixture.SHA,"round_number":1,"set_id":"agent"}
        self.assertEqual(base.call("POST","/api/datasets/round",args)[0],403)
        status, result=base.call("POST","/api/datasets/round",args,origin=base.origin)
        self.assertEqual(status,200,result)
        self.assertTrue(result["has_round"])
        self.assertEqual(result["verdict_diffs"],{"T":{"human":"a_rush","agent":"a_split"}})
        self.assertEqual(result["human_match_count"],1)
        status, unavailable=base.call("POST","/api/datasets/round",{**args,"round_number":13},origin=base.origin)
        self.assertEqual(status,200,unavailable)
        self.assertFalse(unavailable["has_round"])
        self.assertEqual(unavailable["annotations"],[])
        self.assertEqual(base.library_snapshot(),base.before)
        self.assertEqual(self.local.diagnostics()["parser_calls_this_session"],0)

    def test_wrong_file_digest_aborts_before_parser_or_index_write(self):
        folder=self.base.root/"approved"
        folder.mkdir()
        path=folder/"swapped.dem"
        path.write_bytes(DEMO_MAGIC+b"new contents")
        listed=self.local.add_folder(folder,"pistols")
        entry=listed["entries"][0]["id"]
        before=self.base.library_snapshot()
        with self.assertRaisesRegex(LibraryError,"recording changed"):
            self.local._analyze(entry,"pistols",True,refresh_telemetry=True,expected_sha="a"*64,expected_round=1)
        self.assertEqual(self.local.diagnostics()["parser_calls_this_session"],0)
        self.assertEqual(self.base.library_snapshot(),before)

    def test_studio_refresh_validates_saved_round_and_uses_only_indexed_matching_digest(self):
        import hashlib
        folder=self.base.root/"approved"
        folder.mkdir()
        path=folder/"recording.dem"
        content=DEMO_MAGIC+b"original contents"
        path.write_bytes(content)
        digest=hashlib.sha256(content).hexdigest()
        listed=self.local.add_folder(folder,"pistols")
        entry=listed["entries"][0]["id"]
        self.local._register(entry,digest)
        args={"demo_hash":digest,"coverage_key":"pistols","round_number":1}
        route="/api/library/studio-refresh-player-states"
        with patch.object(self.local.studio,"_saved",return_value={"evidence":{}}), \
                patch.object(self.local,"start",return_value={"jobId":"a"*32,"status":"analyzing"}) as start, \
                patch("bobby.scout_studio._round_for",return_value={"verified":True}) as round_for:
            status, result=self.base.call("POST",route,args,origin=self.base.origin)
            self.assertEqual(status,200,result)
            start.assert_called_once_with(entry,"pistols",refresh_telemetry=True,expected_sha=digest,expected_round=1)
            round_for.assert_called_once_with({"evidence":{}},1)
            start.reset_mock()
            status, result=self.base.call("POST",route,{**args,"demo_hash":"a"*64},origin=self.base.origin)
            self.assertEqual(status,422,result)
            self.assertIn("Open the demo",result["error"])
            start.assert_not_called()
            round_for.return_value=None
            status, result=self.base.call("POST",route,args,origin=self.base.origin)
            self.assertEqual(status,422,result)
            self.assertIn("exact saved round",result["error"])
            start.assert_not_called()

    def test_catalog_map_capability_does_not_mutate_report(self):
        for map_name,available in (("de_cache",False),("de_anubis",False),("de_mirage",True)):
            report={"mapKey":map_name,"rounds":[{"round":1}]}
            annotated=_with_zone_timing_status(report)
            self.assertIs(annotated["has_zone_timings"],available)
            self.assertIs(annotated["rounds"][0]["has_zone_timings"],available)
            self.assertEqual(report,{"mapKey":map_name,"rounds":[{"round":1}]})


@unittest.skipUnless(os.getenv("BOBBY_TEST_CHROMIUM"),"Set BOBBY_TEST_CHROMIUM for Chromium checks.")
class DatasetOverlayBrowserTests(unittest.TestCase):
    def setUp(self):
        self.base=browser_fixture.TacticalStudioBrowserTests()
        self.addCleanup(self.base.doCleanups)
        self.base.setUp()
        self.base.native=True
        self.p,self.expect=self.base.page,self.base.expect
        self.calls=[]
        self.base.payload["rounds"][0]["has_zone_timings"]=False
        if self._testMethodName=="test_roster_refresh_requires_confirmation":
            r=self.base.payload["rounds"][0]
            r["player_states"]={"status":"partial","samples":{str(self.base.t):{
                self.base.player:{"side":"CT","health":98,"is_alive":True}
            }}}
        self.p.unroute("**/api/**")
        self.p.route("**/api/**",self.route)
        self.base.enter()

    def loc(self,s):
        return self.p.locator(s)

    def route(self,route):
        url=route.request.url
        if url.endswith("/api/health"):
            info=route.fetch().json()
            return route.fulfill(json={**info,"rememberedLibraryAvailable":True,
                                      "localDemoLibraryAvailable":True,"datasetOverlaysAvailable":True})
        if url.endswith("/api/datasets/sets"):
            self.assertEqual(route.request.headers.get("x-bobby-library-token"),"c"*64)
            self.assertEqual(route.request.method,"GET")
            return route.fulfill(json={"sets":[{"set_id":o,"origin":o,"name":o} for o in ("human","agent","corrected")]})
        if url.endswith("/api/datasets/round"):
            self.assertEqual(route.request.headers.get("x-bobby-library-token"),"c"*64)
            data=route.request.post_data_json
            self.calls.append(("dataset",data))
            self.assertEqual(data["demo_sha256"],self.base.demo_hash)
            source=data["set_id"]
            return route.fulfill(json={**data,"origin":source,"has_round":True,"map_name":"de_dust2",
                "annotations":[{"tick":self.base.t,"beat":"opening","side":"T","note":"imported "+source,
                                "labels":["a_split"],"exclusions":[],"custom_tags":[],"players":["P6"]}],
                "round_verdict":{"T":{"primary_tactic":"a_split","summary_note":"saved "+source}},
                "human_match_count":1,
                "verdict_diffs":{"T":{"human":"a_rush","agent":"a_split"}} if source=="agent" else {}})
        if url.endswith("/studio-refresh-player-states"):
            data=route.request.post_data_json
            self.calls.append(("refresh",data))
            self.assertEqual(data,{"demo_hash":self.base.demo_hash,"coverage_key":"regulation","round_number":1})
            return route.fulfill(json={"jobId":"a"*32,"status":"analyzing"})
        if url.endswith("/api/library/job"):
            return route.fulfill(json={"status":"complete"})
        return self.base.api(route)

    def test_read_only_switch_diff_and_zone_badge(self):
        self.expect(self.loc("[data-bobby-zone-status]")).to_have_text("Zones unavailable — position-only")
        self.loc("#studio-note").fill("keep this unsaved native draft")
        sets=self.loc("#studio-dataset-set")
        sets.select_option("agent")
        self.expect(self.loc("#studio-timeline")).to_contain_text("imported agent")
        self.expect(self.loc("#studio-timeline")).to_contain_text("Player-6")
        self.expect(self.loc("#studio-dataset-round-call")).to_contain_text("saved agent")
        self.expect(self.loc("#studio-dataset-diff")).to_contain_text("Differs from human")
        self.expect(self.loc("#studio-save")).to_be_hidden()
        self.expect(self.loc("#studio-timeline").get_by_role("button",name="Edit")).to_have_count(0)
        self.expect(self.loc("#studio-timeline").get_by_role("button",name="Delete")).to_have_count(0)
        self.loc("#studio-dataset-human").select_option("human")
        self.expect(self.loc("#studio-dataset-diff")).to_be_visible()
        sets.select_option("corrected")
        self.expect(self.loc("#studio-timeline")).to_contain_text("imported corrected")
        self.expect(self.loc("#studio-dataset-diff")).to_be_hidden()
        sets.select_option("")
        self.expect(self.loc("#studio-note")).to_have_value("keep this unsaved native draft")
        self.expect(self.loc("#studio-timeline")).not_to_contain_text("imported")
        self.assertFalse(any(name in ("studio-save","studio-verdict-save","studio-delete") for name,_ in self.base.calls))
        self.assertFalse(any(name=="refresh" for name,_ in self.calls))

    def test_roster_refresh_requires_confirmation(self):
        button=self.loc("#studio-viewer [data-bobby-hud-refresh]")
        self.expect(button).to_have_text("Refresh player stats")
        self.loc("#studio-note").fill("an unsaved draft")
        button.click()
        self.expect(self.loc("#studio-refresh-feedback")).to_contain_text("Save or reset")
        self.assertFalse(any(name=="refresh" for name,_ in self.calls))
        self.loc("#studio-cancel-edit").click()
        self.base.decisions.append(False)
        button.click()
        self.assertFalse(any(name=="refresh" for name,_ in self.calls))
        self.base.decisions.append(True)
        button.click()
        self.expect(self.loc("#studio-refresh-feedback")).to_contain_text("Player stats refreshed")
        self.assertEqual(sum(name=="refresh" for name,_ in self.calls),1)
        self.expect(self.loc("#studio-viewer [data-bobby-tick]")).to_have_text(f"Tick {self.base.t}")
