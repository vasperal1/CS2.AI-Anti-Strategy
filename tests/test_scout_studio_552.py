"""One recorded roster authority for native replay, Studio, and Training Pack."""
from copy import deepcopy
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

from bobby.scout_saved_rules import join_report, split_report
from bobby.scout_studio import number_replay_players, round_player_numbers
import test_scout_studio as fixture


class Studio552(unittest.TestCase):
    setUp=fixture.StudioHTTP.setUp
    post=fixture.StudioHTTP.post
    seed=fixture.StudioHTTP.seed

    def cached_fixture(self,mode="pistols",*,disagree=False):
        row=self.seed()
        source=self.db.get_audit_payload(row["demo_hash"],"pistols")
        report=join_report(source["evidence"],source["findings"])
        prototype=report["rounds"][0]
        recipe=source["evidence"]["inputs"]["rounds"][prototype["id"]]
        digest=sha256(self.demo.read_bytes()).hexdigest()
        rounds=[]
        native={}
        ids=[f"76561197960000{i:03}" for i in range(10)]
        for number in (1,13):
            rnd=deepcopy(prototype)
            rnd["id"]=f"{digest}:r{number}"
            rnd["round"]=number
            rnd["source"].update(demoSha256=digest,roundNumber=number,roundPhase="regulation_pistol")
            # Intentionally not in alphabetic order: use the stored roster
            # order within side, not name ordering or selection order.
            roster=[]
            for i in (0,5,1,6,2,7,3,8,4,9):
                side="CT" if (i<5)==(number==1) else "T"
                name=(("Captain One" if number==1 else "After Swap") if i==0 else
                      "Player" if i==5 else f"Teammate {i:02}")
                roster.append({"id":ids[i],"side":side,"label":name,"team":"Confidential Team"})
            if disagree and number==1:
                roster[0],roster[2]=roster[2],roster[0]
            rnd["roster"]=roster
            a,b=roster[0],roster[1]
            rnd["contacts"]={"coverage":{"damage":"observed"},
                "firstDamage":[{"tick":190,"attackerId":a["id"],"victimId":b["id"],
                                "attackerSide":a["side"],"victimSide":b["side"],"weapon":"ak47"}],
                "firstKill":[]}
            rnd["player_states"]={"samples":{"190":{
                p["id"]:{"side":p["side"],"is_alive":True,"health":88} for p in roster}}}
            pack=deepcopy(recipe)
            pack["native"]["bomb"]={"plantCoverage":{"status":"observed"},
                                    "plant":{"tick":206,"site":"A","planterId":b["id"]}}
            pack["native"]["combat"]={
                "player_hurt":{"status":"observed","rows":[{"tick":190,"isWarmup":False,
                    "weapon":"ak47","damageHealth":25,"attacker":{"steamId":a["id"],"side":a["side"]},
                    "victim":{"steamId":b["id"],"side":b["side"]}}]},
                "player_death":{"status":"none_observed","rows":[]}}
            native[rnd["id"]]=pack
            rounds.append(rnd)
        report.update(rounds=rounds,mode=mode,demoSha256=digest,sourceName=self.demo.name)
        report["recording"].update(sha256=digest,sourceName=self.demo.name)
        evidence,findings=split_report(report,{"format":1,"evidenceVersion":2,"rounds":native})
        self.db.save_analysis(digest,**self.server.local.versions(mode),rules_version=self.server.local.rules,
                              evidence=evidence,findings=findings,map_name=report["mapKey"])
        return digest,ids

    def test_backend_replay_handoff_and_export_match_in_both_halves(self):
        digest,ids=self.cached_fixture()
        # Verify same two rounds exposed through ordinary and Studio replay,
        # with the byte-backed opening path and the cache-only Studio load.
        old=self.db.get_audit_payload(digest,"pistols")["evidence"]
        selector={"demo_hash":digest,"coverage_key":"pistols"}
        with patch("bobby.scout_server._run_worker",side_effect=AssertionError("parser called")):
            ordinary_status,ordinary=self.post("open",self.selector)
            studio_status,studio=self.post("studio-open",selector)
            self.assertEqual((ordinary_status,studio_status),(200,200))
            for live,saved in zip(ordinary["rounds"],studio["report"]["rounds"],strict=True):
                self.assertEqual(live["playerNumbers"],saved["playerNumbers"])
                self.assertEqual(set(live["playerNumbers"].values()),set(range(1,11)))
                if live["round"]==1:
                    self.assertEqual((live["playerNumbers"][ids[0]],live["playerNumbers"][ids[5]]),(1,6))
                else:
                    self.assertEqual((live["playerNumbers"][ids[0]],live["playerNumbers"][ids[5]]),(6,1))
                # Selection order cannot decide numbers. The alternate-round
                # nickname must be redacted, not borrowed as a false alias.
                label="Captain One" if live["round"]==1 else "After Swap"
                alternate="After Swap" if live["round"]==1 else "Captain One"
                note=f"{label} met Player and {alternate}; Player-7 and P7."
                saved_status,_=self.post("studio-save",{**selector,"round_number":live["round"],"tick":190,
                    "side":"BOTH","labels":["default"],"players":[{"player_id":ids[5]},{"player_id":ids[0]}],
                    "note":note})
                self.assertEqual(saved_status,200)
            status,pack=self.post("studio-export",{"scope":"demo","demo_hash":digest})
            self.assertEqual(status,200)
            self.assertEqual(pack["privacy"]["player_alias_scope"],"round")
            for live,round_out in zip(ordinary["rounds"],pack["rounds"],strict=True):
                expected=live["playerNumbers"]
                held,first=f"Player-{expected[ids[5]]}",f"Player-{expected[ids[0]]}"
                ann=round_out["annotations"][0]
                self.assertEqual(ann["players"],[held,first])
                self.assertEqual(ann["note"],f"{first} met {held} and [name]; Player-7 and P7.")
                self.assertEqual(round_out["evidence"]["first_gun_contact"]["events"][0]["attacker"],first)
                self.assertEqual(round_out["evidence"]["first_gun_contact"]["events"][0]["victim"],held)
                self.assertEqual(round_out["evidence"]["plant"]["planter"],held)
                self.assertEqual({p["player"] for p in ann["player_states"]["players"]},
                                 {f"Player-{n}" for n in expected.values()})
                self.assertEqual(round_out["roster"],
                     [{"number":i,"player":f"Player-{i}","side":"CT" if i<=5 else "T"} for i in range(1,11)])
        self.assertEqual(self.db.get_audit_payload(digest,"pistols")["evidence"],old)
        encoded=json.dumps(pack)
        for raw in (digest,*ids,"Captain One","After Swap","Confidential Team",self.demo.name):
            self.assertNotIn(raw,encoded)
        self.assertEqual(self.post("diagnostics")[1]["parser_calls_this_session"],0)

    def test_ambiguous_rosters_do_not_invent_aliases_or_shift_slots(self):
        rows=[{"id":"a","side":"T"},{"id":"b","side":"CT"},{"id":"a","side":"CT"},
              {"id":"c","side":"T"},{"id":"d","side":"CT"}]
        self.assertEqual(round_player_numbers(rows),{"b":1,"d":3,"c":7})
        too_many=[{"id":str(i),"side":"CT"} for i in range(6)]+[{"id":"good","side":"T"}]
        self.assertEqual(round_player_numbers(too_many),{"good":6})
        supplied={"rounds":[{"roster":rows,"playerNumbers":{"fixture":10}}]}
        self.assertEqual(number_replay_players(supplied)["rounds"][0]["playerNumbers"],{"b":1,"d":3,"c":7})
        self.assertEqual(supplied["rounds"][0]["playerNumbers"],{"fixture":10})

    def test_disagreeing_saved_modes_prevent_mislabeled_round_but_keep_data(self):
        digest,_=self.cached_fixture()
        self.cached_fixture("regulation",disagree=True)
        ident={"demo_hash":digest,"coverage_key":"pistols"}
        for number in (1,13):
            self.assertEqual(self.post("studio-verdict-save",{**ident,"round_number":number,
                           "side":"CT","primary_tactic":"standard","summary_note":"P1 waited in site."})[0],200)
        _,pack=self.post("studio-export",{"scope":"demo","demo_hash":digest})
        self.assertEqual(pack["alias_conflict_rounds"],1)
        self.assertEqual(pack["omitted_rounds"],1)
        self.assertEqual([r["round_number"] for r in pack["rounds"]],[13])
        self.assertEqual(pack["rounds"][0]["round_verdict"]["CT"]["summary_note"],"P1 waited in site.")
        self.assertEqual(len(self.db.list_studio_round_verdicts(digest)),2)
