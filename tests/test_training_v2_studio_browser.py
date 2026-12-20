"""Exercise the map selector and explicit review confirmation through Tactical Studio."""
import os
import unittest

import test_scout_studio_browser as support


def make_review_harness():
    class _ReviewHarness(support.TacticalStudioBrowserTests):
        # This fixture is constructed directly by the new test.
        __test__ = False

        def api(self, route):
            name = route.request.url.rsplit("/", 1)[-1]
            if name == "health":
                return route.fulfill(json={**route.fetch().json(), "datasetOverlaysAvailable": True})
            if name not in {"sets", "round", "review"}:
                return super().api(route)
            self.assertEqual(route.request.headers.get("x-bobby-library-token"), "c"*64)
            if name == "sets":
                return route.fulfill(json={"sets": [{"set_id": "baseline", "origin": "agent", "needs_review_count": 1}]})
            args = route.request.post_data_json
            key = {"demo_sha256": self.demo_hash, "set_id": "baseline", "round_number": 1, "replay_mode": "regulation"}
            for field, value in key.items():
                self.assertEqual(args[field], value)
            if name == "review":
                self.assertEqual(args, {**key, "confirm": "VERIFY_ROUND", "review_revision": "a"*64})
                self.review_calls += 1
            return route.fulfill(json={**key, "map_name": "de_dust2", "origin": "agent", "has_round": True,
                                       "review_status": "needs_review", "human_signed_off": bool(self.review_calls),
                                       "can_sign_off": not self.review_calls, "review_revision": "a"*64,
                                       "round_verdict": {"CT": {"primary_tactic": "standard"}},
                                       "review_reasons": ["map_geometry_unverified"]})

    return _ReviewHarness()

@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"), "set BOBBY_TEST_CHROMIUM")
class TrainingV2StudioBrowserTests(unittest.TestCase):
    def setUp(self):
        self.harness = make_review_harness()
        self.addCleanup(self.harness.doCleanups)
        self.harness.setUp()
        self.harness.review_calls = 0

    def test_selected_badge_and_filter_keep_native_choices_text_only(self):
        h = self.harness
        h.additional_demos = [
            {"demo_hash": key * 64, "map_name": map_name, "filename": name,
             "coverage_key": None, "team_names": ["<Team Alpha>", "Team Beta"]}
            for key, map_name, name in (
                ("a", "de_mirage", "mirage-full-name.dem"),
                ("b", "de_inferno", "inferno-full-name.dem"),
                ("d", "de_nuke", "nuke-full-name.dem"),
            )
        ]
        h.loc("#tools-open").click()
        h.loc("#tool-card-studio").click()
        filter_select = h.loc("#studio-demo-map-filter")
        chooser = h.loc("#studio-demo")
        h.expect(filter_select.locator("option")).to_have_text(["All maps", "Dust II", "Inferno", "Mirage", "Nuke"])
        filter_select.select_option("de_inferno")
        h.expect(chooser.locator("option")).to_have_text(["Choose a saved demo…", "<Team Alpha> vs Team Beta · Inferno · inferno- · cache missing"])
        chooser.select_option("b"*64)
        h.expect(h.loc("#studio-selected-map")).to_have_text("Inferno")
        h.expect(h.loc("#studio-selected-match")).to_have_attribute("title", "inferno-full-name.dem")
        h.expect(chooser).to_have_attribute("title", "inferno-full-name.dem")
        self.assertEqual(chooser.locator("option:checked").evaluate("e=>e.children.length"), 0)
        filter_select.select_option("de_mirage")
        h.expect(chooser).to_have_value("")
        h.expect(h.loc("#studio-selected-map")).to_be_hidden()
        h.expect(filter_select).to_have_value("de_mirage")
        self.assertFalse(h.base.errors)

    def test_explicit_signoff_keeps_polygons_gate_pending(self):
        h = self.harness
        h.enter()
        h.loc("#studio-dataset-set").select_option("baseline")
        state = h.loc("#studio-dataset-review-status")
        signoff = h.loc("#studio-dataset-sign-off")
        h.expect(state).to_have_text("Needs review · Reviewed map polygons not pinned")
        h.decisions.append(False)
        signoff.click()
        self.assertEqual(h.review_calls, 0)
        h.decisions.append(True)
        signoff.click()
        h.expect(h.loc("#studio-dataset-review-feedback")).to_have_text("Human review recorded. Other production gates still apply.")
        h.expect(state).to_have_text("Needs review · Human signed off · Reviewed map polygons not pinned")
        h.expect(signoff).to_be_hidden()
        self.assertEqual(h.review_calls, 1)
        self.assertFalse(h.base.errors)


