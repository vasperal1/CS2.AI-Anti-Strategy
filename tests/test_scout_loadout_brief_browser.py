"""Local synthetic integration for the explicit, copy-only loadout brief."""

import os
import re
import unicodedata
import unittest
from radar_browser_checks import ensure_no_new_api_activity

from bobby.scout_server import DEMO_MAGIC
from test_scout_batch_http import InjectedServer
from test_scout_loadout_openings_browser import recordings


CHROMIUM = os.environ.get("BOBBY_TEST_CHROMIUM")
STEAM = "76561198" + "012345678"
TOKEN = "a7" * 32
URI = "https://fixture.invalid/private-replay"
REPLAY_PATH = "/local/example/private-replay.dem"
TEAM = "Fixture Redacted\u202e Team"
ACTOR = "Unshared Fixture Player"
FILENAME = f"NeverCopy-{STEAM}-fictional.dem"


def with_unshared_fields():
    data = recordings()
    for key in ("a", "c"):
        for row in data[key]:
            for field in ("team", "opponent", "ctTeam", "tTeam"):
                if row[field] == "Sample Team":
                    row[field] = TEAM
            row["source"].update(localPath=REPLAY_PATH, sourceUrl=URI, sourceToken=TOKEN,
                                 unsharedActorId=STEAM, caption="malicious\x01line")
            row["match"] = REPLAY_PATH
            for member in row["roster"]:
                if member["team"] == "Sample Team":
                    member.update(team=TEAM, label=ACTOR)
            for option in row["teamOptions"]:
                if option["team"] == "Sample Team":
                    option["team"] = TEAM
            for moment in row["moments"]:
                for player in moment["players"]:
                    if player["team"] == "Sample Team":
                        player.update(team=TEAM, label=ACTOR, callout=URI)
    return data


@unittest.skipUnless(CHROMIUM, "set BOBBY_TEST_CHROMIUM for synthetic clipboard/scoping checks")
class LoadoutBriefBrowserTests(unittest.TestCase):
    def open_page(self, *, outcome):
        from playwright.sync_api import expect, sync_playwright

        self.expect = expect
        self.data = with_unshared_fields()
        self.requests, self.errors, self.decoded = [], [], []

        def decode(path, team, *, mode="pistols"):
            self.assertIsNone(team)
            key = chr(path.read_bytes()[-1])
            self.decoded.append((key, mode))
            return self.data[key]

        app = InjectedServer(decode)
        self.addCleanup(app.stop)
        self.origin = app.origin + "/"
        pw = sync_playwright().start()
        self.addCleanup(pw.stop)
        browser = pw.chromium.launch(executable_path=CHROMIUM, headless=True,
                                     args=["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
        self.addCleanup(browser.close)
        self.page = browser.new_page(viewport={"width": 375, "height": 790},
                                     reduced_motion="reduce")
        self.page.set_default_timeout(7000)
        self.page.add_init_script(f"""(() => {{
          const outcome = {outcome!r};
          window.__loadoutWrites = [];
          Object.defineProperty(navigator, 'clipboard', {{configurable:true, value: {{
            writeText(value) {{
              const n=window.__loadoutWrites.push(value);
              if (outcome === 'pending-then-denied' && n === 1) {{
                return new Promise((_, reject) => {{
                  window.__rejectLoadout = () => reject(new DOMException('Synthetic late denial', 'NotAllowedError'));
                }});
              }}
              return outcome === 'accepted' ? Promise.resolve()
                : Promise.reject(new DOMException('Synthetic system denial', 'NotAllowedError'));
            }}
          }}}});
        }})();""")
        self.page.on("request", lambda req: self.requests.append((req.method, req.url)))
        self.page.on("pageerror", lambda err: self.errors.append(type(err).__name__))
        self.page.goto(self.origin)
        self.expect(self.loc("#parser-status")).to_have_text("Local parser ready")
        self.expect(self.loc("#loadout-prep-brief-controls")).to_be_hidden()
        self.assertEqual(self.writes(), [])

    def loc(self, selector):
        return self.page.locator(selector)

    def writes(self):
        return self.page.evaluate("window.__loadoutWrites")

    def submit(self, *, two_maps):
        files = [(FILENAME, "a")]
        if two_maps:
            files.append(("NeverCopy-mirage.dem", "c"))
        self.loc("#scout-mode").select_option("regulation")
        self.loc("#demo-files").set_input_files([
            {"name": name, "mimeType": "application/octet-stream", "buffer": DEMO_MAGIC + key.encode("ascii")}
            for name, key in files
        ])
        self.expect(self.loc("#scout-button")).to_be_enabled()
        self.assertEqual(self.decoded, [])
        self.loc("#scout-button").click()
        self.expect(self.loc("#source-pill")).to_have_text("Real demos" if two_maps else "Real demo")
        self.expect(self.loc("#library-edit")).to_have_attribute("aria-expanded", "false")
        self.assertEqual(self.decoded, [(key, "regulation") for _, key in files])
        self.expect(self.loc("#loadout-prep-brief-controls")).to_be_hidden()
        self.assertEqual(self.writes(), [])

    def open_kit(self):
        maps, teams = self.loc("#batch-map"), self.loc("#batch-team")
        if maps.input_value() != "de_dust2":
            maps.select_option("de_dust2")
        teams.select_option(TEAM)
        more = self.loc("#regulation-filters")
        if not more.evaluate("(el) => el.open"):
            more.locator(":scope > summary").click()
        self.loc("#regulation-side").select_option("CT")
        self.expect(self.loc("#loadout-prep-brief-controls")).to_be_hidden()
        self.loc("#regulation-economy").select_option("full")
        self.expect(self.loc("#loadout-setups")).to_have_js_property("open", False)
        self.expect(self.loc("#copy-loadout-prep-brief")).to_be_hidden()
        self.open_card()

    def open_card(self):
        card = self.loc("#loadout-setups")
        self.expect(card).to_be_visible()
        if not card.evaluate("(el) => el.open"):
            card.locator(":scope > summary").click()

    def privacy(self, text):
        for markers in (TEAM, "Fixture Redacted", FILENAME, "NeverCopy", ACTOR, REPLAY_PATH,
                        URI, "fixture.invalid", TOKEN, STEAM, ".dem", "malicious"):
            self.assertNotIn(markers, text)
        self.assertNotIn("://", text)
        self.assertNotIn("\\", text)
        self.assertTrue(all(not unicodedata.category(c).startswith("C") or c == "\n" for c in text))

    def assert_exact_dust_brief(self, text):
        self.privacy(text)
        self.assertTrue(text.startswith("Dust II | Selected team CT | Rifle-heavy\n"))
        self.assertIn("Freeze-end gear: 6/11 readable (5 unknown).", text)
        self.assertIn("+5 s setups: 2/3 verified (1 unknown).", text)
        self.assertIn("1 recording (1 partial). Source rounds, not unique matches.", text)
        self.assertNotRegex(text, r"Most observed|dominant")
        primary = re.search(r"^Example \(tie\): (?P<formation>.+?) · 1/2 verified · Recording 01 · R(?P<round>[23]) · demo tick (?P<tick>\d+)\.$", text, re.M)
        alternative = re.search(r"^Alternative: (?P<formation>.+?) · Recording 01 · R(?P<round>[23]) · demo tick (?P<tick>\d+)\.$", text, re.M)
        self.assertIsNotNone(primary, text)
        self.assertIsNotNone(alternative, text)
        self.assertNotEqual(primary["formation"], alternative["formation"])
        self.assertEqual({primary["round"], alternative["round"]}, {"2", "3"})
        for entry in (primary, alternative):
            source = self.data["a"][int(entry["round"])-1]["source"]
            self.assertEqual(int(entry["tick"]), source["snapshotTick"])
            self.assertEqual(int(entry["tick"]), source["freezeEndTick"] + 5 * source["tickRate"])

    def no_side_effects(self, start):
        ensure_no_new_api_activity(self, self.requests, self.origin, start)
        self.assertEqual(self.page.url, self.origin)
        self.assertEqual(len(self.page.context.pages), 1)
        self.assertEqual(self.errors, [])

    def test_explicit_clipboard_has_exact_tied_alternative_and_ignores_direction_for_counts(self):
        self.open_page(outcome="accepted")
        self.submit(two_maps=True)
        request_start = len(self.requests)
        self.open_kit()
        button = self.loc("#copy-loadout-prep-brief")
        self.expect(button).to_be_visible()
        self.expect(button).to_be_enabled()
        self.expect(self.loc("#copy-prep-brief")).to_be_hidden()  # Original pistol action is independent.
        self.expect(self.loc("#loadout-prep-brief-fallback")).to_be_hidden()
        self.assertEqual(self.writes(), [])
        initial_tick = self.loc("#viewer [data-bobby-tick]").inner_text()
        button.evaluate("(el) => el.click()")  # A scripted click is not authority to copy.
        self.assertEqual(self.writes(), [])
        self.expect(self.loc("#loadout-prep-brief-status")).to_have_text("")
        button.focus()
        self.page.keyboard.press("Enter")
        self.expect(self.loc("#loadout-prep-brief-status")).to_have_text("Loadout brief copied.")
        [first] = self.writes()
        self.assert_exact_dust_brief(first)
        self.expect(self.loc("#loadout-prep-brief-fallback")).to_be_hidden()
        self.expect(self.loc("#viewer [data-bobby-tick]")).to_have_text(initial_tick)

        direction = self.loc("#regulation-first-kill")
        direction.select_option("against")
        self.expect(self.loc("#loadout-setups-example")).to_be_hidden()
        self.expect(self.loc("#loadout-setups-example-note")).to_contain_text("First kill filter hides")
        self.expect(button).to_be_visible()
        self.assertEqual(self.writes(), [first])
        before_click = self.loc("#viewer [data-bobby-tick]").inner_text()
        button.click()
        self.expect(self.loc("#loadout-prep-brief-status")).to_have_text("Loadout brief copied.")
        self.assertEqual(self.writes(), [first, first])
        self.expect(direction).to_have_value("against")
        self.expect(self.loc("#viewer [data-bobby-tick]")).to_have_text(before_click)
        self.no_side_effects(request_start)

    def test_denied_mobile_clipboard_manual_text_is_readonly_and_stale_denial_drops_on_scope_change(self):
        self.open_page(outcome="pending-then-denied")
        self.submit(two_maps=True)
        request_start = len(self.requests)
        self.open_kit()
        button = self.loc("#copy-loadout-prep-brief")
        status = self.loc("#loadout-prep-brief-status")
        fallback = self.loc("#loadout-prep-brief-fallback")
        textfield = self.loc("#loadout-prep-brief-text")
        self.expect(button).to_be_visible()
        button.click()
        [first] = self.writes()
        self.assert_exact_dust_brief(first)
        self.expect(status).to_have_text("")
        self.expect(fallback).to_be_hidden()
        gear = self.loc("#regulation-economy")
        gear.select_option("strict_eco")
        self.expect(self.loc("#loadout-setups")).to_have_js_property("open", False)
        self.page.evaluate("async () => { window.__rejectLoadout(); await Promise.resolve(); }")
        self.open_card()
        self.expect(status).to_have_text("")
        self.expect(fallback).to_be_hidden()
        self.expect(textfield).to_have_value("")
        self.assertEqual(self.writes(), [first])

        gear.select_option("full")
        self.open_card()
        button.click()
        self.expect(status).to_have_text("Clipboard unavailable. Copy the text below manually.")
        self.expect(fallback).to_be_visible()
        self.expect(textfield).to_have_js_property("readOnly", True)
        self.expect(textfield).to_be_focused()
        self.assertTrue(textfield.evaluate("field => field.selectionStart === 0 && field.selectionEnd === field.value.length"))
        self.assertEqual(textfield.input_value(), first)
        self.assertEqual(self.writes(), [first, first])
        self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), 375)

        self.loc("#batch-map").select_option("de_mirage")
        self.expect(self.loc("#loadout-prep-brief-controls")).to_be_hidden()
        self.expect(status).to_have_text("")
        self.expect(textfield).to_have_value("")
        self.expect(fallback).to_be_hidden()
        self.loc("#batch-team").select_option(TEAM)
        self.open_card()
        self.expect(button).to_be_visible()
        self.expect(fallback).to_be_hidden()
        self.assertEqual(self.writes(), [first, first])
        self.no_side_effects(request_start)
