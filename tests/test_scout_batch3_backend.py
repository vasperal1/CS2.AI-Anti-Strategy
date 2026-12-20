"""Opening utility cache, ownership, provenance and no-legacy-loss tests."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from bobby.scout_batch3_native import REQUIRED_COLUMNS, SOURCE, cached_native_smokes, native_landing_packet
from bobby.scout_extract import _UtilityParser, _attach_batch2
from bobby.scout_server import ScoutRequestHandler, _without_batch3, _write_worker_response


def encode(value):
    return json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode("ascii")


ROSTER = [{"id": str(i), "label": "Actor " + str(i), "side": "T" if i <= 5 else "CT"} for i in range(1,11)]
WINDOW = {"freezeEndTick": 100, "roundEndTick": 3000, "scoreEndTick": 3000, "roundNumber": 2,
          "mapName": "de_mirage", "tickRate": 64, "roundPhase": "regulation_buy"}
REQUEST = ("item_purchase", "weapon_fire", "flashbang_detonate", "hegrenade_detonate", SOURCE)


def row(tick=350, **additional):
    return {"tick": tick, "user_steamid": 2, "entityid": 313,
            "x": -247.375, "y": 49.375, "z": -131.5,
            "user_X": 1234, "user_Y": 44, "user_Z": 692,
            "user_last_place_name": "TSpawn", **additional}


class Frame:
    def __init__(self, rows, columns=REQUIRED_COLUMNS):
        self.rows = rows
        self.columns = columns
        self.reads = 0
    def __len__(self):
        return len(self.rows)
    def to_dict(self, mode):
        assert mode == "records"
        self.reads += 1
        return self.rows


class Batch3BridgeTests(unittest.TestCase):
    def test_no_parser_reads_from_bridge_and_exact_source_case(self):
        calls = []
        native = Frame([row()])
        def batch(names):
            calls.append(tuple(names))
            return [(SOURCE, native)]
        parser = _UtilityParser(SimpleNamespace(parse_events=batch))
        self.assertIsNone(parser.cached_smoke_rows())
        self.assertEqual(calls, [])
        parser.parse_events(list(REQUEST))
        for _ in range(3):
            self.assertEqual(parser.cached_smoke_rows(), [row()])
        self.assertEqual(calls, [REQUEST])
        self.assertEqual(native.reads, 1)
        self.assertIsNone(cached_native_smokes({REQUEST: [(SOURCE, Frame([row()], {"tick","user_X"}))]}, {}))
        self.assertIsNone(cached_native_smokes({REQUEST: [(SOURCE, native)]}, {SOURCE:native}))
        self.assertEqual(cached_native_smokes({}, {SOURCE: Frame([])}), [])

    def test_lowercase_effect_coordinates_and_historical_owner(self):
        raw = row(user_team_num=2, total_rounds_played=1, is_warmup_period=False)
        result = native_landing_packet([raw], ROSTER, WINDOW, "de_mirage")
        self.assertEqual(result["coverage"]["status"], "complete")
        landing, = result["landings"]
        self.assertEqual(landing["world"], {"x": -247.375, "y": 49.375, "z": -131.5})
        self.assertEqual(landing["coordinateSource"], "native_effect_xyz")
        self.assertEqual(landing["actorSource"], "native_user_steamid_historical_freeze_roster")
        self.assertEqual((landing["actorId"],landing["side"],landing["tick"]),("2","T",350))
        self.assertNotIn("TSpawn", str(landing))
        self.assertNotIn("user_X", str(landing))
        self.assertEqual(raw["user_X"],1234)

    def test_coverage_availability_boundaries_unknown_rows_and_duplicate_entity(self):
        interval = native_landing_packet([row(99), row(100), row(1700), row(1701)], ROSTER, WINDOW, "de_mirage")
        self.assertEqual(interval["coverage"]["windowStartTick"], 100)
        self.assertEqual(interval["coverage"]["windowEndTick"], 1700)
        self.assertEqual([e["tick"] for e in interval["landings"]], [100,1700])
        shortened = {**WINDOW,"roundEndTick":200,"scoreEndTick":200}
        self.assertEqual([e["tick"] for e in native_landing_packet([row(199), row(200)], ROSTER,
                                                                  shortened, "de_mirage")["landings"]],[199])
        for invalid in (row(user_steamid=99), row(x=None), row(x=float("nan")), row(is_warmup_period=True),
                        row(is_match_started=False), row(total_rounds_played=0), row(user_team_num=3),
                        row(entityid=None), row("350")):
            with self.subTest(row=invalid):
                outcome = native_landing_packet([invalid], ROSTER, WINDOW, "de_mirage")
                self.assertEqual(outcome["coverage"]["status"], "partial")
                self.assertEqual(outcome["landings"], [])
        duplicate = native_landing_packet([row(), row(), row(351)], ROSTER, WINDOW, "de_mirage")
        self.assertEqual(duplicate["coverage"]["status"], "partial")
        self.assertEqual([l["tick"] for l in duplicate["landings"]], [351])
        malformed_twin = native_landing_packet([row(), row(x=None), row(351)], ROSTER, WINDOW, "de_mirage")
        self.assertEqual(malformed_twin["coverage"]["status"], "partial")
        self.assertEqual([l["tick"] for l in malformed_twin["landings"]], [351])
        self.assertEqual(native_landing_packet(None,ROSTER,WINDOW,"de_mirage")["coverage"]["status"],"unavailable")
        self.assertEqual(native_landing_packet([],ROSTER,WINDOW,"de_mirage")["coverage"]["status"],"complete")
        self.assertEqual(native_landing_packet([],ROSTER[:-1],WINDOW,"de_mirage")["coverage"]["status"],"unavailable")
        self.assertEqual(native_landing_packet([],ROSTER,WINDOW,"de_dust2")["coverage"]["status"],"unavailable")
        with patch("bobby.scout_batch3_native.MAX_ROUND_LANDINGS", 1):
            cap = native_landing_packet([row(350), row(351)], ROSTER, WINDOW, "de_mirage")
            self.assertEqual(cap["coverage"]["status"], "unavailable")
            self.assertEqual(cap["landings"], [])

    def test_whole_float_event_fields_normalize_without_mutating_or_changing_receipts(self):
        old=row(350, entityid=313, total_rounds_played=1, user_team_num=2)
        upcast=row(350.0, entityid=313.0, total_rounds_played=1.0, user_team_num=2.0)
        before=deepcopy(upcast)
        want=native_landing_packet([old], ROSTER, WINDOW, "de_mirage")
        got=native_landing_packet([upcast], ROSTER, WINDOW, "de_mirage")
        self.assertEqual(encode(got),encode(want))
        landing,=got["landings"]
        self.assertIs(type(landing["tick"]),int)
        self.assertIs(type(upcast["tick"]),float)
        self.assertEqual(upcast,before)
        # Float/int aliases are the same native identity, not two receipts.
        duplicate=native_landing_packet([old,upcast], ROSTER, WINDOW, "de_mirage")
        self.assertEqual(duplicate["coverage"]["status"],"partial")
        self.assertEqual(duplicate["landings"],[])

    def test_invalid_native_integral_fields_retain_genuine_partial_coverage(self):
        invalid=(True, False, float("nan"), float("inf"), float("-inf"), 350.25, -350.0, 2.0**31, "350")
        for key, upper in (("tick",float(2**31)),("entityid",65536.0),
                           ("total_rounds_played",25.0),("user_team_num",4.0)):
            for value in (*invalid,upper):
                with self.subTest(field=key,value=value):
                    source={**row(),key:value}
                    got=native_landing_packet([source,row(351)],ROSTER,WINDOW,"de_mirage")
                    self.assertEqual(got["coverage"]["status"],"partial")
                    self.assertEqual([w["tick"] for w in got["landings"]],[351])
        # Steam IDs never take the float coercion path, even small exact floats.
        for bad_id in (2.0, True, float("nan"), float(76561197960265728)):
            out=native_landing_packet([row(user_steamid=bad_id)],ROSTER,WINDOW,"de_mirage")
            self.assertEqual(out["coverage"]["status"],"partial")
            self.assertEqual(out["landings"],[])
        # Product round metadata remains exact and is not decoder dataframe input.
        out=native_landing_packet([row()],ROSTER,{**WINDOW,"freezeEndTick":100.0},"de_mirage")
        self.assertEqual(out["coverage"]["status"],"unavailable")

    def test_zero_vector_is_withheld_but_individual_zero_axes_are_valid(self):
        bad=row(350.0,x=0.0,y=-0.0,z=0)
        good=row(351.0,x=0.0,y=0.0,z=-131.5)
        out=native_landing_packet([bad,good],ROSTER,WINDOW,"de_mirage")
        self.assertEqual(out["coverage"]["status"],"partial")
        kept,=out["landings"]
        self.assertEqual((kept["tick"], kept["world"]), (351,{"x":0.0,"y":0.0,"z":-131.5}))
        poison=native_landing_packet([bad,row(350),good],ROSTER,WINDOW,"de_mirage")
        self.assertEqual([r["tick"] for r in poison["landings"]],[351])
        outside=native_landing_packet([row(99.0,x=0,y=0,z=0),good],ROSTER,WINDOW,"de_mirage")
        self.assertEqual(outside["coverage"]["status"],"complete")

    def test_real_dataframe_upcast_keeps_valid_rows_and_scopes_unrelated_missing_values(self):
        try:
            import pandas as pd
        except ImportError:
            self.skipTest("optional pandas dataframe integration")
        valid=row(350, entityid=313, total_rounds_played=1, user_team_num=2)
        out_of_window=row(1701, entityid=None, total_rounds_played=None,user_team_num=None)
        # Explicit pandas-compatible dtype also covers decoders that use
        # floating tick columns even though this particular batch has no null ticks.
        frame=pd.DataFrame([valid,out_of_window]).astype({"tick":"float64"})
        frame_records=frame.to_dict("records")
        for key in ("tick","entityid","total_rounds_played","user_team_num"):
            self.assertIs(type(frame_records[0][key]),float)
        cached=cached_native_smokes({REQUEST:[(SOURCE,frame)]},{})
        out=native_landing_packet(cached,ROSTER,WINDOW,"de_mirage")
        self.assertEqual(out["coverage"]["status"],"complete")
        self.assertEqual([e["tick"] for e in out["landings"]],[350])

        absent_clock=pd.DataFrame([valid,{**out_of_window,"tick":None}])
        cached=cached_native_smokes({REQUEST:[(SOURCE,absent_clock)]},{})
        out=native_landing_packet(cached,ROSTER,WINDOW,"de_mirage")
        self.assertEqual(out["coverage"]["status"],"partial")
        self.assertEqual([e["tick"] for e in out["landings"]],[350])

    def test_attach_uses_existing_exact_unique_pins_and_does_not_serialize_landings(self):
        views = [{"side": side, "tactics": {"primaryLabel": "Earlier"}} for side in ("CT","T")]
        moments=[{"tick": 350,"id":"tick-350"},{"tick": 352,"id":"tick-352"},{"tick":352,"id":"tick-352"}]
        report={"teamOptions":views,"tactics":views[1]["tactics"],"routes":[],"contacts":{},"plant":None,"moments":moments}
        original=deepcopy(moments)
        inputs=native_landing_packet([row(350),row(351),row(352)],ROSTER,WINDOW,"de_mirage")
        def derive(**kwargs):
            self.assertEqual([p["moment"] for p in kwargs["landings"]],["tick-350",None,None])
            self.assertEqual(kwargs["retained_moments"],{350:"tick-350"})
            return {"side":kwargs["side"]}
        with patch.dict("sys.modules", {"bobby.scout_batch3":SimpleNamespace(derive_batch3=derive)}):
            _attach_batch2(report, ROSTER, [], {}, WINDOW, {"combat":{},"utility":[],"batch3":inputs})
        self.assertEqual(report["tactics"]["batch3"],{"side":"T"})
        self.assertEqual(report["teamOptions"][0]["tactics"]["batch3"],{"side":"CT"})
        self.assertEqual(report["moments"],original)
        self.assertNotIn("coordinateSource",str(report))

    def test_http_and_worker_model_discard_batch3_first_preserving_batch2_and_batch1(self):
        prior={"mode":"regulation","rounds":[{"tactics":{"primaryLabel":"Earlier","loadoutTier":"full",
                "batch2":{"postPlant":{"plantTick":350,"plantMoment":"tick-350"}}},
                "teamOptions":[{"tactics":{"primaryLabel":"Earlier","batch2":{"soloAnchors":[]}}}],
                "moments":[{"tick":350,"id":"tick-350"}]}]}
        current=deepcopy(prior)
        r,=current["rounds"]
        r["tactics"]["batch3"]=r["teamOptions"][0]["tactics"]["batch3"]={"results":["unchanged"]}
        snapshot=deepcopy(current)
        self.assertEqual(encode(_without_batch3(current)),encode(prior))
        self.assertIsNone(_without_batch3(prior))
        class Handler:
            def _finish(self,status,data,kind):
                self.result=(status,data)
        with TemporaryDirectory() as temp:
            path=Path(temp,"wire.json")
            for expect in (current,prior):
                with patch("bobby.scout_server.MAX_REGULATION_RESPONSE_BYTES",len(encode(expect))):
                    _write_worker_response(path,current,"regulation")
                    self.assertEqual(path.read_bytes(),encode(expect))
                    client=Handler()
                    ScoutRequestHandler._json(client,200,current)
                    self.assertEqual(client.result,(200,encode(expect)))
        self.assertEqual(current,snapshot)


if __name__ == "__main__":
    unittest.main()
