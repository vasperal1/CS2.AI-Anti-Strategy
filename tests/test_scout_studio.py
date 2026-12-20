"""Exact cache-only Tactical Studio routes, privacy, and edit persistence."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from bobby.scout_saved_rules import split_report
from bobby.scout_storage import ScoutStorage
import test_scout_local_service as fixture
from test_scout_batch_http import fixture_round


class StudioHTTP(unittest.TestCase):
    setUp=fixture.LocalHTTP.setUp
    post=fixture.LocalHTTP.post

    def seed(self, marker="a", *, version=2, player_states=None, native_combat=True):
        digest=marker*64
        rnd=fixture_round(2)
        rnd.update(id=f"{digest}:r13",map="Ancient")
        window={"roundStartTick":100,"freezeEndTick":110,"roundEndTick":1000,"tickRate":64}
        rnd["source"].update(**window,demoSha256=digest,mapName="de_ancient",tickClock="demo")
        rnd["moments"]=[{"id":f"tick-{tick}","tick":tick,"label":"Moment","time":"0:01","players":[]}
                        for tick in (110,190,206)]
        rnd["openingMoment"]="tick-190"
        players=[{"id":"00000000000000001","label":"Real Runner","side":"T","team":"Private Squad"},
                 {"id":"00000000000000002","label":"Real Anchor","side":"CT","team":"Other Squad"},
                 {"id":"fixture-third-player","label":"Real Support","side":"T","team":"Private Squad"}]
        rnd["roster"]=players
        if player_states is not None:
            rnd["player_states"]=player_states
        rnd["contacts"]={"coverage":{"damage":"observed"},"firstDamage":[
            {"tick":170,"attackerId":players[0]["id"],"victimId":players[1]["id"],
             "attackerSide":"T","victimSide":"CT","weapon":"ak47"}],"firstKill":[]}
        payload={"rounds":[rnd],"mode":"pistols","mapKey":"de_ancient",
                 "demoSha256":digest,"sourceName":"private-demo.dem",
                 "recording":{"sha256":digest,"mapKey":"de_ancient","sourceName":"private-demo.dem"}}
        combat={"player_hurt":{"status":"observed","rows":[{"tick":170,"isWarmup":False,"weapon":"ak47",
                "damageHealth":22,"attacker":{"steamId":players[0]["id"],"side":"T"},
                "victim":{"steamId":players[1]["id"],"side":"CT"}}]},
                "player_death":{"status":"none_observed","rows":[]}} if native_combat else {}
        capture={"format":1,"evidenceVersion":version,"rounds":{rnd["id"]:{
            "native":{"schemaVersion":version,"tickClock":"demo","window":window,
                      "combat":combat,"economy":{},"utility":{},"bomb":{}},
            "frames":[[190,[[players[0]["id"],True,True,2,True,"BombsiteA",1.0,2.0,3.0,None]]]],
        }}}
        evidence,findings=split_report(payload,capture)
        versions={**self.server.local.versions("pistols"),"evidence_version":version}
        self.db.save_analysis(digest,**versions,rules_version=self.server.local.rules,
                              evidence=evidence,findings=findings,map_name="de_ancient")
        return {"demo_hash":digest,"coverage_key":"pistols","round_number":13,"tick":190,
                "side":"T","labels":["default","lurk"],"player_id":players[0]["id"],
                "strokes":[{"color":"gold","points":[{"x":0.1,"y":0.3},{"x":0.2,"y":0.4}]}]}

    def identity(self,data):
        return {k:data[k] for k in ("demo_hash","coverage_key")}

    def test_legacy_summary_does_not_supply_new_contact_tick(self):
        row=self.seed(native_combat=False)
        self.assertEqual(self.post("studio-save",row)[0],200)
        status,pack=self.post("studio-export",{"scope":"demo","demo_hash":row["demo_hash"]})
        self.assertEqual(status,200)
        facts=pack["rounds"][0]["evidence"]
        self.assertNotIn("first_contact",facts)
        for metric in ("first_damage","first_gun_contact"):
            self.assertEqual(facts[metric],{"status":"unknown","tick":None,"events":[]})

    def test_exact_authoritative_save_edit_list_delete_survive_store_reopen(self):
        row=self.seed()
        ident=self.identity(row)
        self.assertEqual(self.post("studio-catalog",{})[1]["demos"][0]["demo_hash"],row["demo_hash"])
        with patch.object(self.server.local.service,"snapshot",side_effect=AssertionError("demo source read")), \
             patch("bobby.scout_server._run_worker",side_effect=AssertionError("decoder called")):
            self.assertEqual(self.post("studio-open",ident)[1]["report"]["rounds"][0]["round"],13)
            code,written=self.post("studio-save",dict(row,note="Stayed A then moved."))
            self.assertEqual(code,200)
            note=written["annotation"]
            self.assertEqual(note["player_name"],"Real Runner")
            self.assertEqual(note["players"],[{"player_id":row["player_id"],"player_name":"Real Runner"}])
            self.assertEqual(note["map_name"],"de_ancient")
            self.assertEqual((note["tick"],note["round_time_sec"]),(190,1.25))
            newid=note["id"]
            code,changed=self.post("studio-save",dict(row,id=newid,tick=206,visibility_radius_sec=0))
            self.assertEqual(code,200)
            checked=changed["annotation"]
            self.assertEqual((checked["id"],checked["created_at"],checked["round_time_sec"]),
                             (newid,note["created_at"],1.5))
            self.server.local.studio.db=ScoutStorage(self.db.path)
            self.assertEqual(self.post("studio-list",{"demo_hash":row["demo_hash"],"round_number":13})[1]["annotations"],[checked])
            self.assertEqual(self.post("studio-delete",{"id":newid}),(200,{"deleted":True}))
            self.assertEqual(self.post("studio-list",{"demo_hash":row["demo_hash"]})[1]["annotations"],[])
        self.assertEqual(self.post("diagnostics")[1]["parser_calls_this_session"],0)

    def test_refuses_foreign_tick_player_bad_side_and_client_map_name(self):
        row=self.seed()
        for bad in (dict(row,tick=191),dict(row,round_number=12),dict(row,player_id="never-recorded"),
                    dict(row,side="CT",labels=["retake"]),dict(row,labels=["retake"]),
                    dict(row,map_name="de_mirage"),dict(row,player_name="Forger"),
                    dict(row,strokes=[{"color":"blue","points":[{"x":2,"y":0},{"x":1,"y":0}]}]),
                    dict(row,note="Two\nlines"),dict(row,visibility_radius_sec=16)):
            self.assertGreaterEqual(self.post("studio-save",bad)[0],400,bad)
        self.assertEqual(self.post("studio-save",row,token="b"*64)[0],403)
        self.assertEqual(self.post("studio-list",{"demo_hash":row["demo_hash"]})[1]["annotations"],[])
        self.assertEqual(self.post("studio-export",{"scope":"all","file_path":"anywhere"})[0],400)
        self.assertEqual(self.post("studio-export",{"scope":"all","omit_notes":1})[0],400)
        historical=self.seed("b",version=1)
        self.assertGreaterEqual(self.post("studio-open",self.identity(historical))[0],400)

    def test_multi_pins_canonical_deduped_with_same_round_edit_and_explicit_clear(self):
        row=self.seed()
        first,second=row.pop("player_id"),"fixture-third-player"
        canonical=[{"player_id":first,"player_name":"Real Runner"},
                   {"player_id":second,"player_name":"Real Support"}]
        with patch.object(self.server.local.service,"snapshot",side_effect=AssertionError("demo source read")), \
             patch("bobby.scout_server._run_worker",side_effect=AssertionError("decoder called")):
            self.assertEqual(self.post("studio-open",self.identity(row))[0],200)
            code,payload=self.post("studio-save",dict(row,players=[
                {"player_id":first,"player_name":"Wrong client name"},
                {"player_id":second},{"player_id":first}]))
            self.assertEqual(code,200)
            original=payload["annotation"]
            self.assertEqual(original["players"],canonical)
            self.assertEqual(original["player_id"],first)
            self.assertEqual(original["player_name"],"Real Runner")
            self.server.local.studio.db=ScoutStorage(self.db.path)
            stored=self.post("studio-list",{"demo_hash":row["demo_hash"]})[1]["annotations"]
            self.assertEqual(stored,[original])
            # The annotation may move to a different valid tick in the same
            # round. The ordered list is retained byte-for-byte in the DTO.
            code,payload=self.post("studio-save",dict(row,id=original["id"],tick=206,players=canonical))
            self.assertEqual(code,200)
            self.assertEqual(payload["annotation"]["players"],canonical)
            code,payload=self.post("studio-save",dict(row,id=original["id"],tick=206,
                                                     players=[],player_id=first))
            self.assertEqual(code,200)
            self.assertEqual(payload["annotation"]["players"],[])
            self.assertIsNone(payload["annotation"]["player_id"])
            self.assertIsNone(payload["annotation"]["player_name"])
            _,pack=self.post("studio-export",{"scope":"all"})
            exported=pack["rounds"][0]["annotations"][0]
            self.assertEqual((exported["players"],exported["player"]),([],None))
        self.assertEqual(self.post("diagnostics")[1]["parser_calls_this_session"],0)

    def test_multi_pins_reject_foreign_and_malformed_members_before_mutation(self):
        row=self.seed()
        first=row.pop("player_id")
        ct="00000000000000002"
        good=dict(row,players=[{"player_id":first}])
        status,payload=self.post("studio-save",good)
        self.assertEqual(status,200)
        original=payload["annotation"]
        for players in (
            [{"player_id":first},{"player_id":ct}],
            [{"player_id":first},{"player_id":"never-recorded"}],
            None,[{"player_id":first,"side":"T"}],["fixture-third-player"],
            [{"player_id":first,"player_name":["bad"]}],
            [{"player_id":first}]*33,[{"player_id":f"fixture-{i}"} for i in range(11)],
        ):
            self.assertGreaterEqual(self.post("studio-save",dict(row,id=original["id"],players=players))[0],400,players)
        self.assertEqual(self.post("studio-list",{"demo_hash":row["demo_hash"]})[1]["annotations"],[original])
        code,payload=self.post("studio-save",dict(row,id=original["id"],side="BOTH",players=[
            {"player_id":first},{"player_id":ct}]))
        self.assertEqual(code,200)
        self.assertEqual([p["player_name"] for p in payload["annotation"]["players"]],
                         ["Real Runner","Real Anchor"])
        self.assertFalse(self.calls)

    def test_pack_uses_aliases_and_removes_known_names_paths_and_identifiers(self):
        row=self.seed()
        note=("Real Runner of Private Squad held Cave; Real Anchor traded. Real Support waited. "
              "C:\\Users\\FixtureUser\\private-demo.dem; 00000000000000001 00000000000000099; "
              +row["demo_hash"]+"; Unnamed at B")
        self.assertEqual(self.post("studio-save",dict(row,note=note,players=[
            {"player_id":row["player_id"]},{"player_id":"fixture-third-player"}]))[0],200)
        status,pack=self.post("studio-export",{"scope":"demo","demo_hash":row["demo_hash"]})
        self.assertEqual(status,200)
        self.assertEqual(pack["format"],"cs2ai-studio-training-v2")
        self.assertEqual(pack["privacy"]["notes"],"redacted_free_text")
        self.assertIn("may still",pack["privacy"]["warning"])
        self.assertEqual(pack["omitted_rounds"],0)
        item=pack["rounds"][0]
        self.assertEqual(item["round_number"],13)
        self.assertEqual(item["evidence"]["buy"]["T"]["tier"],"pistol")
        self.assertEqual(item["evidence"]["zone_timings"][0]["macro_lane"],"A")
        self.assertEqual(item["evidence"]["first_gun_contact"]["tick"],170)
        ann=item["annotations"][0]
        self.assertEqual(ann["player"],item["evidence"]["first_gun_contact"]["events"][0]["attacker"])
        self.assertEqual(ann["player"],ann["players"][0])
        self.assertEqual(len(set(ann["players"])),2)
        self.assertEqual(ann["labels"],["default","lurk"])
        self.assertIn("held Cave",ann["note"])
        self.assertIn(ann["players"][1]+" waited",ann["note"])
        text=json.dumps(pack)
        for raw in (row["demo_hash"],row["player_id"],"Private Squad","Real Runner","Real Anchor","Real Support",
                    "fixture-third-player","Users","private-demo.dem","00000000000000099"):
            self.assertNotIn(raw,text)
        _,without=self.post("studio-export",{"scope":"all","omit_notes":True})
        self.assertNotIn("note",without["rounds"][0]["annotations"][0])
        self.assertEqual(without["privacy"]["notes"],"omitted")
        stored=self.post("studio-list",{"demo_hash":row["demo_hash"]})[1]["annotations"][0]
        self.assertEqual(stored["note"],note)  # Export doesn't mutate saved notes.
        self.assertFalse(self.calls)

    def test_export_joins_only_exact_player_states_with_privacy_and_nullable_derivations(self):
        runner,anchor="00000000000000001","00000000000000002"
        telemetry={"samples":{
            # Only the exact 190 snapshot may supply the 190 annotation.
            "110":{runner:{"health":99}},
            "190":{
                runner:{"is_alive":True,"health":58,"balance":4000,"armor_value":45,"has_helmet":True,
                        "has_defuser":False,"active_weapon_name":"ak47","yaw":-135,"is_walking":True,
                        "is_ducking":None,"flash_duration":0.8,"flash_remaining_seconds":0.6,
                        "is_scoped":False,"is_defusing":False,"last_place_name":"BombsiteA","spotted":None,
                        "primary":"ak47","secondary":"glock","utility":{"smoke":1,"flashbang":2,"decoy":0,
                                                                      "untrusted":"X:/Fixture/metadata"},
                        "has_c4":False,"steamId":runner,"filename":"private-metadata.dem"},
                anchor:{"is_alive":False,"health":0,"is_walking":False,"is_ducking":None,"flash_duration":0.1,
                        "last_place_name":"C:/Fixture/secret.loc","active_weapon_name":"C:/Fixture/secret.txt",
                        "spotted":None,"is_defusing":None},
                "foreign-roster":{"health":70},
            },
            # One tick before the second annotation must not be borrowed.
            "205":{runner:{"health":85,"is_walking":True}},
        },"team_economy":{
            "T":{"team_equip_value":4000,"buy_type":"pistol","sourcePath":"X:/Fixture/freeze"},
            "CT":{"team_equip_value":None,"buy_type":None},
        }}
        row=self.seed(player_states=telemetry)
        target=self.identity(row)
        old=self.db.get_audit_payload(row["demo_hash"],"pistols")
        self.assertEqual(self.post("studio-save",row)[0],200)
        self.assertEqual(self.post("studio-save",dict(row,tick=206))[0],200)
        with patch.object(self.server.local.service,"snapshot",side_effect=AssertionError("demo source read")), \
             patch("bobby.scout_server._run_worker",side_effect=AssertionError("decoder called")):
            code,pack=self.post("studio-export",{"scope":"demo","demo_hash":target["demo_hash"],"omit_notes":True})
        self.assertEqual(code,200)
        report=pack["rounds"][0]
        first,second=report["annotations"]
        states=first["player_states"]
        self.assertEqual(states["status"],"partial")
        self.assertEqual(len(states["players"]),2)
        ct,t=sorted(states["players"],key=lambda p:p["side"])
        self.assertEqual((t["player"],t["health"],t["last_place_name"],t["has_defuser"]),
                         (first["players"][0],58,"BombsiteA",False))
        self.assertEqual(t["utility"],{"smoke":1,"flashbang":2,"decoy":0})
        self.assertIs(t["is_alive"],True)
        self.assertIs(t["is_effectively_blind"],True)
        self.assertIs(t["is_stealth_moving"],True)
        self.assertNotIn("was_spotted_at_tick",t)
        self.assertIn("was_spotted_at_tick",states["missing_fields"])
        self.assertEqual(set(ct)-{"player","side","is_alive","balance","last_place_name"},set())
        self.assertIs(ct["is_alive"],False)
        self.assertEqual(second["player_states"],{"status":"unavailable","players":[],
                                                  "reason":"no_exact_player_state_at_tick"})
        self.assertEqual(report["evidence"]["team_economy"],{
            "T":{"status":"observed","team_equip_value":4000,"buy_type":"pistol"},
            "CT":{"status":"unavailable","team_equip_value":None,"buy_type":None}})
        serialized=json.dumps(pack)
        for raw in (runner,anchor,row["demo_hash"],"foreign-roster","Fixture","private-metadata.dem",
                    "Real Runner","Real Anchor","Private Squad","sourcePath","steamId"):
            self.assertNotIn(raw,serialized)
        self.assertEqual(self.db.get_audit_payload(target["demo_hash"],"pistols"),old)
        self.assertEqual(self.post("diagnostics")[1]["parser_calls_this_session"],0)

    def test_legacy_cache_pack_stays_available_but_marks_telemetry_unknown(self):
        row=self.seed()
        self.assertEqual(self.post("studio-save",row)[0],200)
        code,pack=self.post("studio-export",{"scope":"all"})
        self.assertEqual(code,200)
        report=pack["rounds"][0]
        self.assertEqual(report["annotations"][0]["player_states"],
                         {"status":"unavailable","players":[],"reason":"not_captured_in_saved_analysis"})
        self.assertEqual(report["evidence"]["first_gun_contact"]["tick"],170)
        self.assertEqual(report["evidence"]["buy"]["T"]["tier"],"pistol")
        self.assertEqual(report["evidence"]["team_economy"]["T"],
                         {"status":"unavailable","team_equip_value":None,"buy_type":None})
        self.assertEqual(self.post("diagnostics")[1]["parser_calls_this_session"],0)

    def test_structured_annotation_and_side_verdict_stay_exact_cache_only(self):
        row=self.seed()
        call={**self.identity(row),"round_number":13,"side":"T","primary_tactic":"a_split",
              "summary_note":"Used a late site pin."}
        with patch.object(self.server.local.service,"snapshot",side_effect=AssertionError("demo source read")), \
             patch("bobby.scout_server._run_worker",side_effect=AssertionError("decoder called")):
            code,payload=self.post("studio-save",dict(row,beat="commit_execute",exclusions=["not_fake"],
                                                     custom_tags=["Support Util","Éco Stack"]))
            self.assertEqual(code,200)
            ann=payload["annotation"]
            self.assertEqual((ann["beat"],ann["exclusions"],ann["custom_tags"]),
                             ("commit_execute",["not_fake"],["Support Util","Éco Stack"]))
            self.assertEqual(self.post("studio-save",dict(row,id=ann["id"],beat=None,exclusions=[],custom_tags=[]))
                             [1]["annotation"]["beat"],None)
            self.assertEqual(self.post("studio-verdict-save",call,token="b"*64)[0],403)
            self.assertGreaterEqual(self.post("studio-verdict-save",dict(call,round_number=1))[0],400)
            self.assertEqual(self.post("studio-verdict-save",dict(call,primary_tactic="retake"))[0],400)
            self.assertEqual(self.post("studio-verdict-save",dict(call,primary_tactic="C:/private/file"))[0],400)
            for bad in (dict(row,beat="overtime"),dict(row,exclusions=["not_fake","not_fake"]),
                        dict(row,custom_tags=["Foo","foo"]),dict(row,custom_tags=["/scratch/private"])):
                self.assertEqual(self.post("studio-save",bad)[0],400)
            first=self.post("studio-verdict-save",call)[1]["verdict"]
            revised=self.post("studio-verdict-save",dict(call,primary_tactic="Éco Stack"))[1]["verdict"]
            ct=self.post("studio-verdict-save",dict(call,side="CT",primary_tactic="retake"))[1]["verdict"]
            self.assertEqual((first["primary_tactic"],revised["map_name"]),("a_split","de_ancient"))
            self.server.local.studio.db=ScoutStorage(self.db.path)
            body={"demo_hash":row["demo_hash"],"round_number":13}
            self.assertEqual(self.post("studio-list",body)[1]["verdicts"],[ct,revised])
            self.assertEqual(self.post("studio-list",dict(body,round_number=1))[1]["verdicts"],[])
        self.assertEqual(self.post("diagnostics")[1]["parser_calls_this_session"],0)

    def test_round_counts_cover_the_demo_even_when_timeline_is_filtered_or_truncated(self):
        row=self.seed()
        other=self.seed("b")
        self.assertEqual(self.post("studio-save",row)[0],200)
        self.assertEqual(self.post("studio-save",dict(row,tick=206))[0],200)
        self.assertEqual(self.post("studio-save",other)[0],200)
        # Historical annotation from another saved coverage of these same bytes.
        self.db.save_studio_annotation(demo_hash=row["demo_hash"],map_name="de_ancient",
            round_number=1,tick=500,round_time_sec=11.0,side="T",labels=["default"])
        with patch("bobby.scout_studio.MAX_LIST",1), \
             patch.object(self.server.local.service,"snapshot",side_effect=AssertionError("demo source read")), \
             patch("bobby.scout_server._run_worker",side_effect=AssertionError("decoder called")):
            code,partial=self.post("studio-list",{"demo_hash":row["demo_hash"],"round_number":13})
            self.assertEqual(code,200)
            self.assertTrue(partial["truncated"])
            self.assertEqual(len(partial["annotations"]),1)
            self.assertEqual(partial["annotation_counts"],{"1":1,"13":2})
            empty=self.post("studio-list",{"demo_hash":row["demo_hash"],"round_number":2})[1]
            self.assertEqual(empty["annotations"],[])
            self.assertEqual(empty["annotation_counts"],partial["annotation_counts"])
            isolated=self.post("studio-list",{"demo_hash":other["demo_hash"],"round_number":13})[1]
            self.assertEqual(isolated["annotation_counts"],{"13":1})
        self.assertEqual(self.post("diagnostics")[1]["parser_calls_this_session"],0)

    def test_drawing_tools_roundtrip_through_cache_only_save_and_edit(self):
        row=self.seed()
        points=[{"x":0.1,"y":0.4},{"x":0.5,"y":0.7}]
        shapes=[{"tool":"arrow","color":"gold","points":points},
                {"tool":"circle","color":"blue","points":points}]
        with patch.object(self.server.local.service,"snapshot",side_effect=AssertionError("demo source read")), \
             patch("bobby.scout_server._run_worker",side_effect=AssertionError("decoder called")):
            legacy=self.post("studio-save",row)[1]["annotation"]
            self.assertEqual(legacy["strokes"],[{**row["strokes"][0],"tool":"freehand"}])
            code,saved=self.post("studio-save",dict(row,id=legacy["id"],strokes=shapes))
            self.assertEqual(code,200)
            self.assertEqual(saved["annotation"]["strokes"],shapes)
            reading={"demo_hash":row["demo_hash"],"round_number":13}
            self.assertEqual(self.post("studio-list",reading)[1]["annotations"][0]["strokes"],shapes)
            broken={**shapes[0],"points":[*points,points[0]]}
            self.assertGreaterEqual(self.post("studio-save",dict(row,id=legacy["id"],strokes=[broken]))[0],400)
            self.assertEqual(self.post("studio-list",reading)[1]["annotations"][0]["strokes"],shapes)
        self.assertEqual(self.post("diagnostics")[1]["parser_calls_this_session"],0)

    def test_training_v2_exports_structured_labels_and_verdict_only_rounds_with_privacy(self):
        row=self.seed()
        verdict_only=self.seed("b")
        c4_points=[{"x":0.2,"y":0.1},{"x":0.6,"y":0.9}]
        markers=[{"tool":"arrow","color":"gold","points":c4_points},
                 {"tool":"circle","color":"blue","points":c4_points}]
        steam="76561198" + str(99).zfill(9)  # Generated synthetic redaction fixture.
        note=("Real Runner played Cave. C:\\Users\\FixtureUser\\private-demo.dem; "+steam+
              "; Private Squad.")
        summary="Real Anchor ran late. /home/FixtureUser/custom-round-note.md; "+steam
        full=dict(row,beat="commit_execute",exclusions=["not_fake","not_lurk"],
                  custom_tags=["Support Util","Real Runner",steam],strokes=markers,note=note)
        self.assertEqual(self.post("studio-save",full)[0],200)
        def call(target,side,tactic,comment=None):
            return self.post("studio-verdict-save",{**self.identity(target),"round_number":13,"side":side,
                                                    "primary_tactic":tactic,"summary_note":comment})
        self.assertEqual(call(row,"T","a_split",summary)[0],200)
        self.assertEqual(call(row,"CT","Real Anchor")[0],200)
        self.assertEqual(call(verdict_only,"BOTH",steam,"As recorded.")[0],200)
        with patch.object(self.server.local.service,"snapshot",side_effect=AssertionError("demo source read")), \
             patch("bobby.scout_server._run_worker",side_effect=AssertionError("decoder called")):
            code,pack=self.post("studio-export",{"scope":"all"})
            self.assertEqual(code,200)
            self.assertEqual(pack["format"],"cs2ai-studio-training-v2")
            self.assertEqual(pack["evidence_version"],2)
            self.assertEqual(pack["omitted_rounds"],0)
            reviewed,only=pack["rounds"]
            item=reviewed["annotations"][0]
            self.assertEqual((item["beat"],item["exclusions"]),("commit_execute",["not_fake","not_lurk"]))
            self.assertEqual(item["labels"],["default","lurk"])
            self.assertEqual(item["custom_tags"],["Support Util",item["player"],"[id]"])
            self.assertEqual(item["strokes"],markers)
            first=reviewed["evidence"]["first_gun_contact"]["events"][0]
            self.assertEqual(item["player"],first["attacker"])
            self.assertEqual(reviewed["round_verdict"]["CT"],
                             {"primary_tactic":first["victim"],"summary_note":None})
            self.assertIn(first["victim"]+" ran late",reviewed["round_verdict"]["T"]["summary_note"])
            self.assertEqual(reviewed["round_verdict"]["T"]["primary_tactic"],"a_split")
            self.assertEqual((only["annotations"],only["round_verdict"]),
                             ([],{"BOTH":{"primary_tactic":"[id]","summary_note":"As recorded."}}))
            self.assertEqual(only["evidence"]["first_gun_contact"]["tick"],170)
            text=json.dumps(pack)
            for raw in ("Real Runner","Real Anchor","Private Squad","FixtureUser","private-demo.dem",steam,
                        row["demo_hash"],verdict_only["demo_hash"],row["player_id"],"custom-round-note.md"):
                self.assertNotIn(raw,text)

            _,without=self.post("studio-export",{"scope":"all","omit_notes":True})
            self.assertEqual(without["privacy"]["notes"],"omitted")
            self.assertTrue(without["privacy"]["warning"],"Custom text remains even with notes excluded.")
            for child in without["rounds"]:
                self.assertTrue(all("note" not in a for a in child["annotations"]))
                self.assertTrue(all("summary_note" not in call for call in child["round_verdict"].values()))
            self.assertEqual(without["rounds"][0]["annotations"][0]["custom_tags"],item["custom_tags"])
            self.assertEqual(self.post("studio-list",{"demo_hash":row["demo_hash"]})[1]["annotations"][0]["note"],
                             note)
            self.assertEqual(self.post("diagnostics")[1]["parser_calls_this_session"],0)

        # A verdict-only record without the paired cache is retained locally,
        # but not exported with fabricated/placeholder evidence.
        self.db.delete_analysis(verdict_only["demo_hash"])
        _,missing=self.post("studio-export",{"scope":"all"})
        self.assertEqual((len(missing["rounds"]),missing["omitted_rounds"]),(1,1))
        self.assertEqual(len(self.db.list_studio_round_verdicts(verdict_only["demo_hash"])),1)

    def test_analysis_reset_keeps_annotations_but_export_requires_paired_evidence(self):
        row=self.seed()
        self.assertEqual(self.post("studio-save",row)[0],200)
        _,preview=self.post("cleanup-preview",{"kind":"reset"})
        self.assertEqual(self.post("cleanup",{"token":preview["token"]})[0],200)
        self.assertIsNone(self.post("studio-catalog",{})[1]["demos"][0]["coverage_key"])
        self.assertGreaterEqual(self.post("studio-open",self.identity(row))[0],400)
        self.assertEqual(len(self.post("studio-list",{"demo_hash":row["demo_hash"]})[1]["annotations"]),1)
        _,pack=self.post("studio-export",{"scope":"all"})
        self.assertEqual((pack["rounds"],pack["omitted_rounds"]),([],1))

    def test_native_export_uses_only_trusted_picker_and_never_overwrites(self):
        row=self.seed()
        self.assertEqual(self.post("studio-save",row)[0],200)
        out=self.work/"Native Export"
        out.mkdir()
        first=out/"CS2.AI Training Pack.json"
        first.write_text("Do not overwrite.",encoding="utf-8")
        payload={"scope":"all","save_to_folder":True}
        with patch("bobby.scout_server._native_studio_save_available",return_value=False):
            self.assertEqual(self.post("studio-export",payload)[0],400)
        with patch("bobby.scout_server._native_studio_save_available",return_value=True), \
             patch("bobby.scout_server._pick_library_folder",side_effect=[None,out]) as picker:
            self.assertEqual(self.post("studio-export",payload),(200,{"status":"cancelled"}))
            code,result=self.post("studio-export",payload)
            self.assertEqual(code,200)
            self.assertEqual(result["status"],"saved")
            self.assertEqual(result["filename"],"CS2.AI Training Pack (1).json")
            self.assertEqual(picker.call_count,2)
        self.assertEqual(first.read_text(encoding="utf-8"),"Do not overwrite.")
        path=out/result["filename"]
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["format"],"cs2ai-studio-training-v2")
        self.assertEqual(path.stat().st_size,result["bytes"])
