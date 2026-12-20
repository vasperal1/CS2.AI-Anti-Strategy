import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from bobby.scout_extract import _moment_label, _read_scout_events
from bobby.scout_plant import bind_plant, reserve_plant_pin, select_plant
from http import HTTPStatus

from bobby.scout_server import ScoutRequestHandler, _without_tactical_summary, _write_worker_response

WINDOW = {"freezeEndTick": 200, "roundEndTick": 1220, "scoreEndTick": 1200,
          "roundNumber": 2, "tickRate": 64}
ROSTER = [{"id": "627", "side": "T"}, {"id": "628", "side": "CT"}]


def event(tick=320, **changes):
    return {
        "tick": tick, "is_warmup_period": False, "total_rounds_played": 1,
        "user_steamid": 627, "user_team_num": 2, "user_last_place_name": "BombsiteA",
        "site": 573, **changes,
    }


def select(*rows, map_key="de_mirage", window=WINDOW):
    return select_plant({"bomb_planted": list(rows)}, window, ROSTER, map_key,
                        label_time=_moment_label)


class NativePlantTests(unittest.TestCase):
    def test_existing_core_event_request_includes_native_bomb_event(self):
        class Native:
            def __init__(self):
                self.calls = []
            def parse_events(self, names, **properties):
                self.calls.append((names, properties))
                return [("bomb_planted", self)]
            def to_dict(self, shape):
                assert shape == "records"
                return [event()]
        source = Native()
        got = _read_scout_events(source, ["is_warmup_period"])
        self.assertEqual(got, {"bomb_planted": [event()]})
        self.assertEqual(len(source.calls), 1)
        requested, props = source.calls[0]
        self.assertEqual(requested.count("bomb_planted"), 1)
        self.assertEqual(props["player"], ["team_num", "last_place_name"])

    def test_public_contract_and_no_numeric_site_guess(self):
        plant, coverage = select(event(site=999))
        self.assertEqual(plant, {
            "tick": 320, "time": "+1.88 s", "moment": None, "site": "A", "planterId": "627",
            "nativeCallout": "BombsiteA", "evidence": {
                "source": "bomb_planted", "sitePrecision": "native_event_planter_callout",
                "actorCoverage": "historical_t_roster", "anchorCoverage": "event_only",
            },
        })
        self.assertEqual(coverage["status"], "observed")
        for numeric in (0, 1, 573, 161, -1):
            candidate, _ = select(event(site=numeric, user_last_place_name=None))
            self.assertIsNone(candidate["site"], numeric)
        candidate, _ = select(event(), map_key="de_anubis")
        self.assertIsNone(candidate["site"])  # No new map/site calibration.

    def test_warmup_outside_score_and_coverage_distinctions(self):
        for native in (event(199), event(1201), event(1299), event(390, is_warmup_period=True)):
            self.assertEqual(select(native)[1]["status"], "none_observed")
        for native in (event(390, is_warmup_period=None), event(390, is_match_started=False),
                       event(390, total_rounds_played=5), event(tick="320")):
            plant, coverage = select(native)
            self.assertIsNone(plant)
            self.assertEqual(coverage["status"], "partial")
        self.assertEqual(select_plant({}, WINDOW, ROSTER, "de_mirage", label_time=_moment_label)[1]["status"],
                         "unavailable")
        for edge in (200, 1200):
            self.assertEqual(select(event(edge))[0]["tick"], edge)

    def test_conflicting_same_tick_actor_site_and_multiple_plant_fail_closed(self):
        for rows in ((event(), event(user_last_place_name="BombsiteB")),
                     (event(), event(user_steamid=628)),
                     (event(), event()),
                     (event(), event(321)),
                     (event(user_steamid=628),),
                     (event(user_team_num=3),)):
            plant, coverage = select(*rows)
            self.assertIsNone(plant, rows)
            self.assertEqual(coverage["status"], "partial")
        incomplete, coverage = select(event(user_steamid=None, user_team_num=None))
        self.assertIsNone(incomplete["site"])
        self.assertIsNone(incomplete["planterId"])
        self.assertEqual(coverage["status"], "observed")

    def test_cap_retains_only_exact_anchor_and_preserves_existing_priorities(self):
        plant, _ = select(event())
        pins = {200: "Existing opening evidence", 400: "Prior evidence"}
        requested = {200, 400}
        self.assertFalse(reserve_plant_pin(plant, pins, requested, 2))
        self.assertEqual(requested, {200, 400})
        self.assertIsNone(bind_plant(plant, pins, {}, "de_mirage")["moment"])
        requested.add(320)  # Already requested by another evidence lane.
        self.assertTrue(reserve_plant_pin(plant, pins, requested, 2))
        self.assertEqual(requested, {200, 320, 400})
        self.assertFalse(reserve_plant_pin(plant, pins, requested, 2))  # No repeat replacement.
        mismatch = {320: {"627": {"tick": 319, "steamid": 627, "team_num": 2, "is_alive": True}}}
        self.assertIsNone(bind_plant(plant, pins, mismatch, "de_mirage")["moment"])
        native = {"tick": 320, "steamid": 627, "team_num": 2, "is_alive": True,
                  "last_place_name": "BombsiteA"}
        bound = bind_plant(plant, pins, {320: {"627": native}}, "de_mirage")
        self.assertEqual(bound["moment"], "tick-320")
        self.assertEqual(bound["evidence"]["anchorCoverage"], "exact_tick_retained")
        conflict = bind_plant(plant, pins, {320: {"627": {**native, "last_place_name": "BombsiteB"}}}, "de_mirage")
        self.assertIsNone(conflict["site"])
        self.assertEqual(conflict["evidence"]["sitePrecision"], "conflicting_native_callouts")
        unknown, _ = select(event(user_last_place_name=None))
        self.assertEqual(bind_plant(unknown, pins, {320: {"627": native}}, "de_mirage")["site"], "A")

    def test_wire_cap_drops_only_additive_evidence_and_its_exact_pins(self):
        payload = {"rounds": [{
            "id": "round-1", "contacts": {"firstKill": [{"moment": "tick-10"}]},
            "flashFollowupEvidence": {"rule": "preexisting"},
            "plant": {"site": "A", "moment": "tick-11"},
            "plantEvidenceCoverage": {"status": "observed"},
            "tactics": {"detail": "x" * 220, "anchorMoment": "tick-11"},
            "tacticalAddedMomentIds": ["tick-11"],
            "teamOptions": [{"team": "Example", "tactics": {"anchorMoment": "tick-11"}}],
            "moments": [{"id": "tick-10", "tick": 10}, {"id": "tick-11", "tick": 11}],
        }]}
        frozen = copy.deepcopy(payload)
        prior = _without_tactical_summary(payload)
        row, = prior["rounds"]
        self.assertEqual(row["moments"], [{"id": "tick-10", "tick": 10}])
        self.assertEqual(row["contacts"], frozen["rounds"][0]["contacts"])
        self.assertEqual(row["flashFollowupEvidence"], {"rule": "preexisting"})
        self.assertEqual(row["teamOptions"], [{"team": "Example"}])
        self.assertEqual(payload, frozen)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "out.json"
            with patch("bobby.scout_server._response_limit", return_value=len(json.dumps(prior))):
                _write_worker_response(path, payload, "regulation")
            self.assertEqual(json.loads(path.read_bytes()), prior)
        class Handler:
            def _finish(self, status, body, content_type):
                self.result = (status, json.loads(body))
        handler = Handler()
        with patch("bobby.scout_server._response_limit", return_value=len(json.dumps(prior))):
            ScoutRequestHandler._json(handler, HTTPStatus.OK, payload)
        self.assertEqual(handler.result, (HTTPStatus.OK, prior))


if __name__ == "__main__":
    unittest.main()
