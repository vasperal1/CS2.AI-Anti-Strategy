"""Local Training Pack review sign-off: separate from import and production eligibility."""

import unittest
from copy import deepcopy

import test_dataset_api_ui as support


class TrainingRoundReviewRoutes(unittest.TestCase):
    def setUp(self):
        self.base = support.DatasetHttpTests()
        self.addCleanup(self.base.doCleanups)
        self.base.setUp()
        self.review = {
            "set_id": "agent",
            "demo_sha256": support.SHA,
            "round_number": 1,
            "replay_mode": "pistols",
            "confirm": "VERIFY_ROUND",
            "review_revision": "f" * 64,
            "confidence": 0.85,
        }

    def request(self, method, route, body=None, *, token=support.TOKEN, origin=None):
        return self.base.call(method, "/api/datasets/" + route, body,
                              token=token, origin=self.base.origin if origin is None else origin)

    def test_signoff_requires_local_session_exact_round_and_explicit_confirmation(self):
        for alternate in [
            {"confirm": "CLEAR_QUARANTINE"},
            {"replay_mode": []},
            {"confidence": True},
            {"confidence": 1.01},
            {"round_number": True},
            {"source_origin": "human"},
            {"review_revision": "../invalid"},
        ]:
            with self.subTest(alternate=alternate):
                code, result = self.request("POST", "review", {**self.review, **alternate})
                self.assertEqual(code, 400, result)
        self.assertEqual(self.request("POST", "review", self.review, token=None)[0], 403)
        self.assertEqual(self.request("POST", "review", self.review, origin="https://example.invalid")[0], 403)
        self.assertEqual(self.request("POST", "review", self.review)[0], 422)
        self.assertEqual(self.base.library_snapshot(), self.base.before)

    def exact_revision(self):
        args = {key: self.review[key] for key in ("set_id", "demo_sha256", "round_number", "replay_mode")}
        code, overlay = self.request("POST", "round", args)
        self.assertEqual(code, 200, overlay)
        return overlay["review_revision"]

    def test_mirage_lookup_is_not_production_geometry_even_after_signoff(self):
        row = deepcopy(support.ROUND)
        row.update(verdict_status="inferred", confidence=0.85)
        code, result = self.request("POST", "import", {
            "payload": row, "set_id": "agent", "origin": "agent", "dry_run": False,
        })
        self.assertEqual(code, 200, result)
        # A different/stale candidate cannot be signed off.
        self.assertEqual(self.request("POST", "review", self.review)[0], 422)
        self.review["review_revision"] = self.exact_revision()
        # An explicit action may record sign-off independently of promotion.
        code, result = self.request("POST", "review", self.review)
        self.assertEqual(code, 200, result)
        code, result = self.request("GET", "export?set_id=agent&profile=production")
        self.assertEqual(code, 200, result)
        self.assertEqual(result["rounds"], [])
        self.assertEqual(self.base.library_snapshot(), self.base.before)


if __name__ == "__main__":
    unittest.main()
