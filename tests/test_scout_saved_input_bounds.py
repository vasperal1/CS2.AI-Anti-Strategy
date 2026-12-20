"""The private worker must never certify a truncated capture as evidence v2."""
from http import HTTPStatus
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from bobby import scout_server as server


class WorkerEvidenceBounds(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory(prefix="bobby-input-test-")
        self.addCleanup(tmp.cleanup)
        self.stage=Path(tmp.name)
        self.side=self.stage/"saved-rule-inputs.json"

    def test_overflow_leaves_no_partial_sidecar(self):
        data={"evidenceVersion":2,"rounds":{"r1":{"native":"v"*100}}}
        with patch.object(server,"MAX_SAVED_RULE_INPUT_BYTES",40):
            with self.assertRaisesRegex(ValueError,"No new analysis was saved"):
                server._write_saved_rule_inputs(self.side,data)
        self.assertFalse(self.side.exists())
        server._write_saved_rule_inputs(self.side,data)
        self.assertEqual(json.loads(self.side.read_bytes()),data)

    def test_worker_reader_requires_actual_current_evidence(self):
        demo=self.stage/"selected.dem"
        def source(payload):
            """Stub the native child only; exercise the real parent validation."""
            (self.stage/"result.json").write_text(json.dumps({"rounds":[{"id":"demo-r1"}]}))
            self.side.write_text(json.dumps(payload))
            class Done:
                returncode=0
                def __enter__(self):return self
                def __exit__(self,*args):pass
                def wait(self,timeout):pass
            return Done()

        native = {"schemaVersion":2,"spatial":{},"economy":{},"bomb":{},"utility":{},"combat":{
            "player_death":{"status":"none_observed","rows":[]},
            "player_hurt":{"status":"unavailable","rows":[]}}}
        def capture(body):
            return {"evidenceVersion":2,"rounds":{"demo-r1":{"native":body}}}
        for missing in ({}, {"evidenceVersion":1,"rounds":{"demo-r1":{}}},
                        {"evidenceVersion":2,"rounds":{}},[],{"evidenceVersion":2,"rounds":[]},
                        capture({}),capture({**native,"combat":{"player_death":native["combat"]["player_death"]}}),
                        capture({**native,"combat":{**native["combat"],"player_hurt":{"status":"limit_exceeded","rows":[]}}})):
            with patch.object(server.subprocess,"Popen",return_value=source(missing)):
                with self.assertRaises(server.RequestError) as err:
                    server._run_worker(demo,None,save_inputs=True)
                self.assertEqual(err.exception.status,HTTPStatus.UNPROCESSABLE_ENTITY)
        data=capture(native)
        with patch.object(server.subprocess,"Popen",return_value=source(data)):
            self.assertEqual(server._run_worker(demo,None,save_inputs=True),([{"id":"demo-r1"}],data))
