"""Structured 5.5 Tactical Studio through the authorized local Tools route."""
import copy
import json
import os
import re
import unittest

import test_scout_studio_browser as support


@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"), "set BOBBY_TEST_CHROMIUM")
class TacticalStudioProBrowserTests(unittest.TestCase):
    def setUp(self):
        self.base=support.TacticalStudioBrowserTests()
        self.addCleanup(self.base.doCleanups)
        self.base.setUp()
        self.loc,self.expect=self.base.loc,self.base.expect

    def test_phase_exclusions_and_custom_tags_save_and_restore_with_edit(self):
        self.base.enter()
        opening=self.loc('[data-studio-beat=opening]')
        commit=self.loc('[data-studio-beat=commit_execute]')
        nope=self.loc('[data-studio-exclusion=not_rush]')
        input_field=self.loc('#studio-custom-tag')
        save=self.loc('#studio-save')
        opening.click()
        self.expect(opening).to_have_attribute("aria-pressed","true")
        self.expect(save).to_be_disabled()
        commit.click()
        self.expect(opening).to_have_attribute("aria-pressed","false")
        self.expect(commit).to_have_attribute("aria-pressed","true")
        nope.click()
        input_field.fill("shots/file")
        input_field.press("Enter")
        self.expect(self.loc("#studio-custom-status")).to_contain_text("short label")
        self.assertFalse(any(name=="studio-save" for name,_ in self.base.calls))
        input_field.fill("Cat Smoke")
        input_field.press("Enter")
        tag=self.loc('[data-studio-custom-tag="Cat Smoke"]')
        self.expect(tag).to_have_attribute("aria-pressed","true")
        save.click()
        self.expect(self.loc("#studio-status")).to_have_text("Annotation saved.")
        annotation,=self.base.rows
        self.assertEqual((annotation["beat"],annotation["exclusions"],annotation["custom_tags"]),
                         ("commit_execute",["not_rush"],["Cat Smoke"]))
        self.expect(tag).to_have_attribute("aria-pressed","false")
        row=self.loc('#studio-timeline [data-studio-annotation="11"]')
        row.get_by_role("button",name="Edit").click()
        self.expect(commit).to_have_attribute("aria-pressed","true")
        self.expect(nope).to_have_attribute("aria-pressed","true")
        self.expect(tag).to_have_attribute("aria-pressed","true")
        nope.click()
        self.loc('[data-studio-exclusion=not_lurk]').click()
        save.click()
        self.expect(self.loc("#studio-status")).to_have_text("Annotation saved.")
        self.assertEqual(self.base.rows[0]["exclusions"],["not_lurk"])
        self.assertEqual(self.base.page.evaluate("JSON.parse(localStorage.getItem('cs2ai.studio.recentTags.v1'))"),["Cat Smoke"])
        self.assertEqual(self.base.base.errors,[])

    def test_round_call_keeps_independent_side_values_and_custom_options(self):
        self.base.enter()
        side=self.loc('#studio-verdict-side')
        tactic=self.loc('#studio-primary-tactic')
        note=self.loc('#studio-round-summary')
        save=self.loc('#studio-save-round-call')
        feedback=self.loc('#studio-verdict-state')
        self.expect(save).to_be_disabled()
        self.loc('#studio-custom-tag').fill('Fast Cat')
        self.loc('#studio-add-tag').click()
        tactic.select_option('Fast Cat')
        note.fill('Pressure cat before the A hit.')
        save.click()
        self.expect(feedback).to_have_text('Round Call saved.')
        self.expect(save).to_be_disabled()
        side.select_option('CT')
        self.expect(tactic).to_have_value('')
        self.expect(tactic.locator('option[value=a_rush]')).to_have_count(0)
        tactic.select_option('retake')
        note.fill('Play retake from CT.')
        save.click()
        self.expect(feedback).to_have_text('Round Call saved.')
        self.assertEqual([(v["side"],v["primary_tactic"],v["summary_note"]) for v in self.base.verdicts],
                         [("T","Fast Cat","Pressure cat before the A hit."),
                          ("CT","retake","Play retake from CT.")])
        self.loc('#workbench-back').click()
        self.expect(self.loc('#tactical-studio')).to_be_hidden()
        self.loc('#workbench-forward').click()
        self.expect(note).to_have_value('Play retake from CT.')
        side.select_option('T')
        self.expect(tactic).to_have_value('Fast Cat')
        self.expect(note).to_have_value('Pressure cat before the A hit.')
        self.assertEqual(self.base.base.errors,[])
        self.assertFalse(any(name in ("start","scout","open") for name,_ in self.base.base.calls))

    def test_next_round_skips_missing_cache_and_counts_only_saved_annotations(self):
        base=self.base.payload["rounds"][0]
        missing=copy.deepcopy(base)
        missing["round"]=2
        missing["source"].update(roundNumber=2,tickClock="unverified")
        other=copy.deepcopy(base)
        other["round"]=3
        other["source"]["roundNumber"]=3
        self.base.payload["rounds"].extend((missing,other))
        self.base.rows=[{"demo_hash":self.base.demo_hash,"round_number":3,"tick":self.base.t,"id":91,"round_time_sec":5,
                        "side":"T","labels":["lurk"],"note":"Saved in round three.","strokes":[],"visibility_radius_sec":5}]
        self.base.enter()
        rounds=self.loc('#studio-round')
        next_round=self.loc('#studio-next-round')
        self.expect(rounds.locator('option[value="1"]')).to_have_text('R1 (0)')
        self.expect(rounds.locator('option[value="2"]')).to_have_text('R2 (0) · cache missing')
        self.expect(rounds.locator('option[value="3"]')).to_have_text('R3 (1)')
        self.loc('#studio-note').fill('Can keep working.')
        self.base.decisions.extend([False,True])
        next_round.click()
        self.expect(rounds).to_have_value('1')
        self.expect(self.loc('#studio-note')).to_have_value('Can keep working.')
        next_round.click()
        self.expect(rounds).to_have_value('3')
        self.expect(next_round).to_be_disabled()
        self.expect(self.loc('#studio-timeline [data-studio-annotation="91"]')).to_be_visible()
        marker=self.loc('#studio-viewer [data-bobby-pip=annotation]')
        self.expect(marker).to_have_attribute('data-bobby-pip-tick',str(self.base.t))
        self.loc('#studio-note').fill('A second independent annotation.')
        self.loc('#studio-save').click()
        self.expect(rounds.locator('option[value="3"]')).to_have_text('R3 (2)')
        self.expect(marker).to_have_count(1)
        self.expect(marker).to_have_attribute('title',re.compile(r'\(2 saved\)$'))
        self.base.decisions.append(True)
        self.loc('#studio-timeline [data-studio-annotation="11"] button').get_by_text('Delete',exact=True).click()
        self.expect(rounds.locator('option[value="3"]')).to_have_text('R3 (1)')
        self.expect(marker).not_to_have_attribute('title',re.compile(r'\(2 saved\)$'))
        self.base.page.set_viewport_size({"width":320,"height":720})
        self.expect(next_round).to_be_visible()
        self.assertLessEqual(self.base.page.evaluate("document.documentElement.scrollWidth"),320)
        self.assertFalse(self.base.base.errors)

    def test_studio_shortcuts_do_not_steal_editor_keys(self):
        self.base.enter()
        page=self.base.page
        map_slot=self.loc('#studio-viewer .bobby-viewer__map')
        gold=self.loc('[data-studio-marker=gold]')
        blue=self.loc('[data-studio-marker=blue]')
        move=self.loc('#studio-aim')
        note=self.loc('#studio-note')
        for key,button in (('1',gold),('2',blue),('5',move)):
            map_slot.focus()
            page.keyboard.press(key)
            self.expect(button).to_have_attribute('aria-pressed','true')
        note.fill('Keep native typing')
        note.press('End')
        note.press('1')
        self.expect(note).to_have_value('Keep native typing1')
        self.expect(move).to_have_attribute('aria-pressed','true')
        note.press('Control+Enter')
        self.assertFalse(self.base.rows)
        map_slot.focus()
        page.keyboard.press('Control+Enter')
        self.expect(self.loc('#studio-status')).to_have_text('Annotation saved.')
        self.assertEqual(self.base.rows[0]["note"],'Keep native typing1')
        self.assertFalse(self.base.base.errors)

    def test_arrows_and_ellipses_share_exact_normalized_canvas_and_undo(self):
        self.base.enter()
        page=self.base.page
        view=self.loc("#studio-viewer")
        canvas=view.locator("#studio-canvas")
        map_slot=view.locator(".bobby-viewer__map")
        arrow=self.loc("#studio-arrow")
        circle=self.loc("#studio-circle")

        def drag(a,b):
            canvas.scroll_into_view_if_needed()
            rect=canvas.bounding_box()
            p=[(round(rect["x"]+x*rect["width"]),round(rect["y"]+y*rect["height"])) for x,y in (a,b)]
            page.mouse.move(*p[0]);page.mouse.down();page.mouse.move(*p[1],steps=9);page.mouse.up()

        map_slot.focus()
        page.keyboard.press("2")
        page.keyboard.press("3")
        self.expect(arrow).to_have_attribute("aria-pressed","true")
        self.expect(arrow).to_have_attribute("data-side","CT")
        self.expect(self.loc('[data-studio-marker=blue]')).to_have_attribute("aria-pressed","false")
        drag((.46,.43),(.46,.43))
        self.expect(self.loc("#studio-save")).to_be_disabled()
        drag((.27,.39),(.56,.56))
        self.assertTrue(self.base.alpha())
        view.locator("[data-bobby-zoom-in]").click()
        map_slot.focus()
        page.keyboard.press("4")
        self.expect(circle).to_have_attribute("aria-pressed","true")
        self.expect(circle).to_have_attribute("data-side","CT")
        drag((.35,.36),(.57,.49))
        self.expect(self.loc("#studio-undo")).to_be_enabled()
        page.keyboard.press("Control+z")
        self.assertTrue(self.base.alpha())
        drag((.33,.38),(.59,.59))
        self.loc("#studio-save").click()
        self.expect(self.loc("#studio-status")).to_have_text("Annotation saved.")
        first,second=self.base.rows[0]["strokes"]
        self.assertEqual([(s["tool"],s["color"],len(s["points"])) for s in (first,second)],
                         [("arrow","blue",2),("circle","blue",2)])
        for stroke, want in ((first,[(.27,.39),(.56,.56)]),(second,[(.33,.38),(.59,.59)])):
            for pt,(x,y) in zip(stroke["points"],want):
                self.assertAlmostEqual(pt["x"],x,delta=.009)
                self.assertAlmostEqual(pt["y"],y,delta=.009)
        self.loc('#studio-timeline [data-studio-annotation="11"]').get_by_role("button",name="Edit").click()
        self.loc("#studio-clear").click()
        self.assertFalse(self.base.alpha())
        self.expect(self.loc("#studio-save")).to_be_disabled()
        self.assertEqual(len(self.base.rows[0]["strokes"]),2)  # clearing the draft alone does not write
        self.assertFalse(self.base.base.errors)

    def test_grouped_timeline_fields_jump_and_versioned_training_download(self):
        tick=self.base.t+128
        def annotation(id_value,sample,beat,extra):
            return {"demo_hash":self.base.demo_hash,"round_number":1,"tick":sample,"id":id_value,
                    "round_time_sec":(sample-self.base.t+320)/64,"side":"T","labels":["a_split"],"beat":beat,
                    "strokes":[],"visibility_radius_sec":5,**extra}
        self.base.rows=[annotation(67,tick,"commit_execute",{
            "exclusions":["not_rush"],"custom_tags":["Fast Cat"],
            "players":[{"player_id":self.base.actor,"player_name":self.base.player_names[self.base.actor]}],
            "note":"Wait for the second player.",
        }),annotation(68,self.base.t,None,{"note":"Earlier unstructured annotation."})]
        self.base.verdicts=[{"demo_hash":self.base.demo_hash,"map_name":"de_dust2","round_number":1,"side":"T",
                            "primary_tactic":"a_split","summary_note":"Control cat before the split."}]
        self.base.enter()
        group=self.loc('[data-studio-annotation-group=commit_execute]')
        self.expect(group.get_by_role("heading")).to_have_text("Commit / Execute (1)")
        row=group.locator('[data-studio-annotation="67"]')
        for field,wanted in (("tags","Fast Cat"),("exclusions","NOT Rush"),
                ("players",self.base.player_names[self.base.actor]),("note","Wait for the second player.")):
            self.expect(row.locator(f'[data-studio-annotation-field={field}]')).to_contain_text(wanted)
        self.expect(row.locator('[data-studio-annotation-beat]')).to_have_text("Commit / Execute")
        self.expect(self.loc('[data-studio-annotation-group=unmarked] [data-studio-annotation="68"]')).to_be_visible()
        row.get_by_role("button",name="Jump").click()
        self.expect(self.loc('#studio-viewer [data-bobby-tick]')).to_have_text(f"Tick {tick}")
        row.get_by_role("button",name="Edit").click()
        self.expect(self.loc('[data-studio-exclusion=not_rush]')).to_have_attribute("aria-pressed","true")
        with self.base.page.expect_download() as dl:self.loc("#studio-export").click()
        pack=json.loads(dl.value.path().read_text())
        self.assertEqual(pack["format"],"cs2ai-studio-training-v2")
        self.assertEqual(pack["evidence_version"],2)
        self.assertEqual(pack["rounds"][0]["round_verdict"]["T"]["primary_tactic"],"a_split")
        self.assertEqual(pack["rounds"][0]["annotations"][0]["exclusions"],["not_rush"])
        self.loc("#studio-export-omit-notes").check()
        with self.base.page.expect_download() as dl:self.loc("#studio-export").click()
        without=json.loads(dl.value.path().read_text())["rounds"][0]
        self.assertNotIn("summary_note",without["round_verdict"]["T"])
        self.assertNotIn("note",without["annotations"][0])
        self.assertEqual(without["annotations"][0]["beat"],"commit_execute")
        self.assertFalse(self.base.base.errors)
