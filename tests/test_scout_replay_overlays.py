"""No interpolation or activation without audited same-recording, same-round evidence."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import json

from bobby.scout_extract import _point_evidence, _read_scout_events, _EVENT_NAMES
from bobby.scout_replay_overlays import RULE, SMOKE, EXPIRE, FLASH, BLIND, with_replay_overlays
from bobby.scout_server import _without_replay_overlays, _write_worker_response, ScoutRequestHandler

H="2"*64
def report(times=(500,501,532,563,564,627,628,629,701,900)):
    roster=[{"id":"1","side":"T"},{"id":"2","side":"CT"},{"id":"3","side":"T"}]
    return {"round":2,"source":{"roundNumber":2,"demoSha256":H,"parser":"demoparser2","tickRate":64,
        "tickClock":"demo","liveMatchStartTick":250,"freezeEndTick":500,"roundEndTick":900,
        "mapName":"de_mirage","patchVersion":"14166","scoreEndTick":900,"roundPhase":"regulation_buy"},
        "roster":roster,
        "moments":[{"id":"tick-"+str(t),"tick":t,"players":[{**p,"isAlive":True,"x":25,"y":28} for p in roster]} for t in times]}

def event(t,e=5,**kw):
    return {"tick":t,"entityid":e,"user_steamid":"1","user_team_num":2,"is_warmup_period":False,
            "is_match_started":True,"total_rounds_played":1,"x":-1011.0,"y":-566.0,"z":-165.0,**kw}
def blind(t=501,**kw):
    return {**event(t,7),"user_steamid":"2","user_team_num":3,"attacker_steamid":"1",
            "attacker_team_num":2,"blind_duration":2.0,**kw}
def stream():
    return {SMOKE:[event(501)],EXPIRE:[event(564)],FLASH:[event(501,7)],BLIND:[blind()]}
def run(st=None,r=None):
    s=stream() if st is None else st
    rs=report() if r is None else r
    return {m["tick"]:m.get("replayOverlay") for m in with_replay_overlays(rs,s,_point_evidence)}
def effects(o):return (o or {}).get("effects",[])
def smokes(o):return [p for p in effects(o) if p["kind"]=="smoke"]
def timers(o):return (o or {}).get("flashes",[])

class OverlayTests(unittest.TestCase):
    def test_explicit_native_smoke_lifetime_and_flash_only_on_detonation(self):
        o=run()
        self.assertIsNone(o[500])
        self.assertEqual([e["source"] for e in effects(o[501])],[SMOKE,FLASH])
        s,=smokes(o[563])
        self.assertEqual((s["tick"],s["expireTick"],s["expirySource"],s["expirySourceOrdinal"]),(501,564,EXPIRE,0))
        self.assertEqual((s["sourceOrdinal"],s["entityId"],s["side"]),(0,5,"T"))
        self.assertEqual(s["coordinateSource"],"native_effect_xyz")
        self.assertNotEqual(s["x"],s["world"]["x"]); self.assertEqual(s["world"],{"x":-1011.,"y":-566.,"z":-165.})
        self.assertEqual(o[501]["ruleset"],RULE)
        self.assertEqual((o[501]["tick"],o[501]["roundNumber"],o[501]["demoSha256"]),(501,2,H))
        self.assertFalse(effects(o[564]));self.assertIsNone(o[900])
    def test_victim_only_timer_strictly_positive_and_no_badge_after_end(self):
        o=run()
        for tick in (501,532,563,564,627,628):
            rec,=timers(o[tick]);self.assertEqual(rec["playerId"],"2")
            self.assertEqual(rec["effectId"],FLASH+":0"); self.assertEqual(rec["sourceOrdinal"],0)
            self.assertAlmostEqual(rec["remainingSeconds"],2.0-(tick-501)/64)
        self.assertIsNone(o[629]);self.assertIsNone(o[701])
    def test_late_smoke_and_missing_unmatched_or_reused_entity_is_exact_tick_only(self):
        for expiry in ([],[event(501)],[event(499)],[event(900)],[event(564,e=8)],
                       [event(564,x=-1010.)],[event(564,user_steamid="3")],[event(564),event(565)]):
            with self.subTest(expiry=expiry):
                st=stream();st[EXPIRE]=expiry;o=run(st)
                self.assertEqual(smokes(o[501])[0]["expireTick"],None)
                self.assertFalse(smokes(o[532]))
        st=stream();st[SMOKE].append(event(628))
        self.assertIsNone(smokes(run(st)[501])[0]["expireTick"])
    def test_bad_input_never_substitutes_thrower_coords_or_draws_an_invented_position(self):
        for key,val in (("x",None),("y",float("nan")),("x",1e7),("z",False),("x",1e5)):
            st=stream();r=st[FLASH][0];r.update(user_X=1,user_Y=2,user_Z=3,last_place_name="Window");r[key]=val
            self.assertFalse(any(e["kind"]=="flash" for e in effects(run(st)[501])))
        st=stream();st[SMOKE][0].update(x=0,y=0,z=0); self.assertFalse(smokes(run(st)[501]))
        st=stream();st[SMOKE][0]["z"]=0; self.assertTrue(smokes(run(st)[501]))
    def test_non_mutation_and_dup_point_no_badge_when_dead_or_outside(self):
        r=report();st=stream()
        for m in r["moments"]:
            victim=next(p for p in m["players"] if p["id"]=="2")
            if m["tick"]==532:victim["isAlive"]=False
            if m["tick"]==563:victim["x"]=None
            if m["tick"]==564:m["players"].append(victim.copy())
            if m["tick"]==627:m["players"].remove(victim)
        before=deepcopy((st,r));o=run(st,r)
        self.assertTrue(timers(o[501]))
        for t in (532,563,564,627):self.assertFalse(timers(o[t]))
        self.assertEqual(before,(st,r))
    def test_ambiguous_flash_reapply_replaces_by_latest_or_abstains(self):
        st=stream()
        st[FLASH].append(event(563,8));st[BLIND].append(blind(563,entityid=8,blind_duration=.125))
        o=run(st)
        self.assertEqual(timers(o[563])[0]["remainingSeconds"],.125)
        self.assertFalse(timers(o[627]))
        st[BLIND].append(blind(563,entityid=8,blind_duration=10))
        self.assertFalse(timers(run(st)[563]))
        st[BLIND].pop();st[BLIND][-1]["entityid"]=17
        self.assertFalse(timers(run(st)[563]))
    def test_wrong_round_warmup_wrong_epoch_and_malformed_rows(self):
        for values in ({"is_warmup_period":True},{"is_match_started":False},{"total_rounds_played":2},
                       {"user_team_num":3},{"match_epoch_tick":999},{"demo_sha256":"a"*64},{"tick_clock":"server"},
                       {"event_name":"grenade_thrown"},{"entityid":True},{"entityid":2.2}):
            with self.subTest(values=values):
                st=stream();st[SMOKE][0].update(values)
                self.assertFalse(smokes(run(st)[501]))
        st=stream();st[SMOKE].append({**event(501),"x":None});self.assertFalse(smokes(run(st)[501]))
        st=stream();st[FLASH].append(event(501,7,user_steamid="3"));self.assertFalse(timers(run(st)[501]))
    def test_unclocked_same_round_identity_disputes_only_its_timer_or_expiry(self):
        st=stream()
        st[BLIND].append(blind(user_steamid="3",user_team_num=2))
        st[BLIND].append(blind(t=None))
        st[EXPIRE].append(event(None))
        o=run(st)
        self.assertEqual([v["playerId"] for v in timers(o[501])],["3"])
        self.assertIsNone(smokes(o[501])[0]["expireTick"]);self.assertFalse(smokes(o[532]))
        st[EXPIRE][-1]["total_rounds_played"]=0;st[BLIND][-1]["total_rounds_played"]=0
        o=run(st)
        self.assertEqual({v["playerId"] for v in timers(o[532])},{"2","3"})
        self.assertEqual(smokes(o[532])[0]["expireTick"],564)

    def test_no_player_timer_from_duration_guesses_wrong_target_or_unlinked_rows(self):
        for values in ({"blind_duration":None},{"blind_duration":float("nan")},{"blind_duration":0},
                       {"blind_duration":-1},{"blind_duration":True},{"entityid":17},{"user_steamid":"4"},
                       {"user_team_num":2},{"attacker_team_num":3},{"attacker_steamid":"3"},{"total_rounds_played":0}):
            st=stream();st[BLIND][0].update(values);self.assertFalse(timers(run(st)[501]))
        st=stream();st.pop(BLIND);self.assertFalse(timers(run(st)[501]))
    def test_read_fallback_preserves_old_flash_and_does_not_expose_extra_data_to_old_modules(self):
        import pandas as pd
        class Reader:
            def __init__(self,fail):self.fail=fail;self.calls=[]
            def parse_events(self,names,**_):
                self.calls.append(names[:])
                if self.fail and EXPIRE in names: raise RuntimeError("optional unavailable")
                return [(name,pd.DataFrame([event(501)])) for name in names if name in (SMOKE,EXPIRE,FLASH,BLIND)]
        r=Reader(False);events=_read_scout_events(r,[],replay=True)
        self.assertEqual(len(r.calls),1);self.assertNotIn(SMOKE,events);self.assertNotIn(EXPIRE,events)
        self.assertEqual(set(events["_replayEvents"]),{SMOKE,EXPIRE,BLIND,FLASH})
        r=Reader(True);events=_read_scout_events(r,[],replay=True)
        self.assertEqual(len(r.calls),2);self.assertNotIn(EXPIRE,r.calls[1]);self.assertIn(BLIND,events);self.assertIn(FLASH,events)
    def test_strip_is_exact_and_newest_overlay_is_first_dropped_for_worker_and_http(self):
        enc=lambda p:json.dumps(p,ensure_ascii=True,separators=(",",":")).encode()
        old={"mode":"regulation","rounds":[{**report(times=(501,)),"tactics":{"batch3":{"proof":"keep"}}}]}
        new=deepcopy(old)
        new["rounds"][0]["moments"]=with_replay_overlays(new["rounds"][0],stream(),_point_evidence)
        self.assertEqual(enc(_without_replay_overlays(new)),enc(old))
        class Handler:
            def _finish(self,status,body,mime): self.output=body
        with TemporaryDirectory() as d,patch("bobby.scout_server.MAX_REGULATION_RESPONSE_BYTES",len(enc(old))):
            path=Path(d,"out")
            _write_worker_response(path,new,"regulation")
            self.assertEqual(path.read_bytes(),enc(old))
            h=Handler();ScoutRequestHandler._json(h,200,new);self.assertEqual(h.output,enc(old))

if __name__=="__main__": unittest.main()
