"""Flash is optional even at native position and replay response caps."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from bobby.scout_extract import _regulation_position_samples
from bobby.scout_flash_followup import RULE
from bobby.scout_server import _without_flash_followup, _write_worker_response, ScoutRequestHandler, HTTPStatus


def encode(obj):
    return json.dumps(obj, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode("ascii")


def fixture():
    shared = [
        {"id": "tick-100", "tick": 100, "label": "Opening +5"},
        {"id": "tick-110", "tick": 110, "label": "Recorded flash detonation"},
        {"id": "tick-120", "tick": 120, "label": "Trade evidence"},
        {"id": "tick-140", "tick": 140, "label": "Opening follow-up"},
    ]
    core = {
        "round": 1, "moments": shared, "entryFollowup": {"response": {"tick": 140}},
        "tradeEvidence": {"evidence": [{"initial": {"tick": 110}, "response": {"tick": 120}}]},
    }
    extra = {"id": "tick-125", "tick": 125, "label": "Damage in recorded flash window"}
    packet = {"rule": RULE, "addedMomentIds": [extra["id"]], "evidence": [
        {"flashMomentId": "tick-110", "hitMomentId": "tick-125"},
        {"flashMomentId": "tick-120", "hitMomentId": "tick-140"},
    ]}
    candidate = {**core, "flashFollowupEvidence": packet, "moments": [*shared[:3], extra, shared[-1]]}
    return dict(rounds=[core], mode="regulation"), dict(rounds=[candidate], mode="regulation")


class WireCapsTests(unittest.TestCase):
    def worker_bytes(self, result, limit, mode="regulation"):
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "result.json"
            target = ("bobby.scout_server.MAX_REGULATION_RESPONSE_BYTES" if mode == "regulation"
                      else "bobby.scout_server.MAX_RESPONSE_BYTES")
            with patch(target, limit):
                _write_worker_response(p, result, mode)
            return p.read_bytes()

    def server_bytes(self, result, limit, mode="regulation"):
        class FakeConnection:
            def _finish(self, status, encoded, content_type):
                self.status, self.body, self.content = status, encoded, content_type
        handler = FakeConnection()
        target = ("bobby.scout_server.MAX_REGULATION_RESPONSE_BYTES" if mode == "regulation"
                  else "bobby.scout_server.MAX_RESPONSE_BYTES")
        with patch(target, limit):
            ScoutRequestHandler._json(handler, 200, result)
        self.assertEqual(handler.content, "application/json; charset=utf-8")
        return handler.status, handler.body

    def test_worker_whole_packet_kept_if_fits_and_only_flash_omitted_if_base_fits(self):
        prior, new = fixture()
        self.assertEqual(self.worker_bytes(new,len(encode(new))),encode(new))
        self.assertEqual(self.worker_bytes(new,len(encode(prior))),encode(prior))
        self.assertIn("exceeds",json.loads(self.worker_bytes(new,len(encode(prior))-1))["error"])
        self.assertIn("flashFollowupEvidence",new["rounds"][0])
        self.assertEqual(len(new["rounds"][0]["moments"]),5)

    def test_final_http_wrap_can_push_baseline_over_cap_and_not_expand_limit(self):
        prior,new = fixture()
        # Although opened successfully at the worker limit, recording wrapping
        # adds bytes. HTTP applies precisely the same fallback after wrapping.
        public_metadata = {"recording": {"caption": "placeholder" * 9}, "sourceName": "Example.dem"}
        wrapped_prior, wrapped_new = ({**value, **public_metadata} for value in (prior,new))
        self.assertEqual(self.server_bytes(wrapped_new,len(encode(wrapped_new))),(200,encode(wrapped_new)))
        self.assertEqual(self.server_bytes(wrapped_new,len(encode(wrapped_prior))),(200,encode(wrapped_prior)))
        status,result = self.server_bytes(wrapped_new,len(encode(wrapped_prior))-1)
        self.assertEqual(status,HTTPStatus.UNPROCESSABLE_ENTITY)
        self.assertIn("exceeds",json.loads(result)["error"])

    def test_existing_flash_utility_trade_entry_and_opening_labels_remain(self):
        prior,new = fixture()
        self.assertEqual(_without_flash_followup(new,"regulation"),prior)
        self.assertIsNone(_without_flash_followup(prior,"regulation"))
        self.assertIsNone(_without_flash_followup(new,"pistols"))
        wide = {**new, "mode": "pistols"}
        status, result = self.server_bytes(wide,len(encode(prior)),mode="pistols")
        self.assertEqual(status,HTTPStatus.UNPROCESSABLE_ENTITY)
        self.assertIn("exceeds",json.loads(result)["error"])

    def test_invalid_packet_does_not_prune_arbitrary_moments(self):
        _,new = fixture()
        packet = new["rounds"][0]["flashFollowupEvidence"]
        for names in (["../../fixtures/no"], [[42]], ["tick-200"]*321, None):
            packet["addedMomentIds"] = names
            self.assertIsNone(_without_flash_followup(new,"regulation"))

    def test_position_reads_one_batch_except_actual_new_ticks_with_read_failure(self):
        base, wide, freeze = {1,2}, {1,2,3}, {1: {}}
        good = {tick: {} for tick in wide}
        seam = "bobby.scout_extract._snapshot_rows"
        with patch(seam, return_value=good) as reader:
            self.assertEqual(_regulation_position_samples(None,wide,base,freeze),(good,"sampled",True))
            self.assertEqual(reader.call_count,1)
        original = {1:{},2:{}}
        with patch(seam,side_effect=[ValueError("flash-expanded read failed"),original]) as reader:
            self.assertEqual(_regulation_position_samples(None,wide,base,freeze),(original,"sampled",False))
            self.assertEqual([x.args[1] for x in reader.call_args_list],[wide,base])
        with patch(seam,side_effect=[{},original]):
            self.assertEqual(_regulation_position_samples(None,wide,base,freeze),(original,"sampled",False))
        with patch(seam,side_effect=[ValueError("original read failed")]) as reader:
            self.assertEqual(_regulation_position_samples(None,base,base,freeze),(freeze,"unavailable",False))
            self.assertEqual(reader.call_count,1)
        with patch(seam,side_effect=[ValueError("failed twice"),ValueError("failed twice")]) as reader:
            self.assertEqual(_regulation_position_samples(None,wide,base,freeze),(freeze,"unavailable",False))
            self.assertEqual(reader.call_count,2)
