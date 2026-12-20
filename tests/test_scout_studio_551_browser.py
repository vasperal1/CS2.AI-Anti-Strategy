"""5.5.1 Studio codebook and keyboard UX through the authenticated entry."""
import copy
import os
import re
import unittest

from bobby.scout_studio_codebook import new_codebook
import test_scout_studio_browser as support


@unittest.skipUnless(os.environ.get("BOBBY_TEST_CHROMIUM"),"set BOBBY_TEST_CHROMIUM")
class Studio551BrowserTests(unittest.TestCase):
    def setUp(self):
        self.base=support.TacticalStudioBrowserTests()
        self.addCleanup(self.base.doCleanups)
        self.base.setUp()
        self.loc,self.expect=self.base.loc,self.base.expect

    def test_canonical_pills_post_plant_scope_and_legacy_custom_name(self):
        self.base.rows=[{"demo_hash":self.base.demo_hash,"round_number":1,"tick":self.base.t,"id":90,
                         "round_time_sec":5,"side":"T","labels":["a_split"],"beat":None,
                         "exclusions":[],"custom_tags":["Support Util"],"players":[],
                         "note":"Older custom label.","strokes":[],"visibility_radius_sec":5}]
        self.base.enter()
        entries=new_codebook()
        for category in ("t","ct","post_plant","exclusion"):
            ids=[key for key,row in entries.items() if row["category"]==category]
            attr="data-studio-exclusion" if category=="exclusion" else "data-studio-tag"
            for key in ids:
                prefix="✕ " if category=="exclusion" else ""
                self.expect(self.loc(f'[{attr}="{key}"]')).to_have_text(prefix+entries[key]["label"])
        post_group=self.loc('[data-studio-palette=post_plant]')
        self.expect(post_group).to_be_hidden()
        legacy=self.loc('#studio-timeline [data-studio-annotation="90"]')
        legacy.get_by_role("button",name="Edit").click()
        self.expect(self.loc('[data-studio-custom-tag="Support Util"]')).to_have_attribute("aria-pressed","true")
        execute=self.loc('[data-studio-tag=execute]')
        self.expect(self.loc('[data-studio-tag=gamble_stack]')).to_have_attribute("aria-disabled","true")
        execute.click()
        self.loc('[data-studio-beat=post_plant]').click()
        self.expect(post_group).to_be_visible()
        self.expect(self.loc('#studio-primary-tactic option[value=on_site_hold]')).to_have_count(0)
        self.loc('[data-studio-tag=on_site_hold]').click()
        self.loc('[data-studio-exclusion=staging_for_split]').click()
        self.loc('[data-studio-beat=opening]').click()
        self.expect(post_group).to_be_hidden()
        self.expect(self.loc('#studio-save')).to_be_disabled()
        self.loc('[data-studio-beat=retake]').click()
        self.expect(self.loc('[data-studio-tag=on_site_hold]')).to_have_attribute("aria-pressed","true")
        self.loc('#studio-save').click()
        self.expect(self.loc('#studio-status')).to_have_text("Annotation saved.")
        saved,=self.base.rows
        self.assertEqual(saved["labels"],["a_split","execute","on_site_hold"])
        self.assertEqual((saved["beat"],saved["custom_tags"],saved["exclusions"]),
                         ("retake",["Support Util"],["staging_for_split"]))
        self.assertEqual([name for name,_ in self.base.calls].count("studio-codebook"),1)
        self.assertFalse(self.base.base.errors)

    def test_shared_definition_appears_on_hover_and_keyboard_focus_including_disabled_side(self):
        self.base.enter()
        page=self.base.page
        codebook=new_codebook()
        execute=self.loc('[data-studio-tag=execute]')
        self.expect(execute).to_be_visible()
        execute.hover()
        tip=self.loc('#studio-tag-definition-execute')
        self.expect(execute).to_have_attribute('aria-describedby','studio-tag-definition-execute')
        self.expect(execute).not_to_have_attribute('title',re.compile(r'.+'))
        self.expect(tip).to_be_visible()
        self.expect(tip).to_have_text(codebook['execute']['definition'])
        tip.hover()
        self.expect(tip).to_be_visible()
        page.keyboard.press('Escape')
        self.expect(tip).to_be_hidden()

        # This pill is disabled for T annotations but remains accessible for its rubric.
        gamble=self.loc('[data-studio-tag=gamble_stack]')
        self.expect(gamble).to_have_attribute('aria-disabled','true')
        gamble.focus()
        ct_tip=self.loc('#studio-tag-definition-gamble_stack')
        self.expect(ct_tip).to_be_visible()
        self.expect(ct_tip).to_have_text(codebook['gamble_stack']['definition'])
        page.keyboard.press('Enter')
        self.expect(gamble).to_have_attribute('aria-pressed','false')
        page.keyboard.press('Escape')
        self.expect(ct_tip).to_be_hidden()
        self.expect(gamble).to_be_focused()

        self.loc('[data-studio-beat=retake]').click()
        post=self.loc('[data-studio-tag=off_site_crossfire]')
        post.focus()
        self.expect(self.loc('#studio-tag-definition-off_site_crossfire')).to_have_text(codebook['off_site_crossfire']['definition'])
        page.set_viewport_size({"width":320,"height":720})
        exclusion=self.loc('[data-studio-exclusion=dry_no_util]')
        exclusion.scroll_into_view_if_needed()
        exclusion.focus()
        final_tip=self.loc('#studio-tag-definition-dry_no_util')
        self.expect(final_tip).to_be_visible()
        self.expect(final_tip).to_have_text(codebook['dry_no_util']['definition'])
        box=final_tip.bounding_box()
        self.assertGreaterEqual(box['x'],7)
        self.assertLessEqual(box['x']+box['width'],314)
        self.base.loc('#workbench-back').click()
        self.expect(final_tip).to_be_hidden()
        self.assertFalse(self.base.base.errors)

    def test_pistol_sprint_preflights_cross_demo_and_preserves_dirty_draft(self):
        first=self.base.payload["rounds"][0]
        second=copy.deepcopy(first)
        second["round"]=13
        second["source"]["roundNumber"]=13
        self.base.payload["rounds"]=[first,second]
        other=copy.deepcopy(self.base.payload)
        digest="e"*64
        other["demoSha256"]=digest
        other["mode"]="pistols"
        other["rounds"]=other["rounds"][:1]
        other["rounds"][0]["source"]["demoSha256"]=digest
        self.base.additional_reports[(digest,"pistols")]=other
        exact=self.base.t+128
        same={"demo_hash":self.base.demo_hash,"round_number":13,"tick":exact,
              "filename":"first.dem","map_name":"de_dust2","coverage_key":"regulation"}
        cross={**same,"demo_hash":digest,"round_number":1,"filename":"second.dem","coverage_key":"pistols"}
        def result(target,labeled):
            return {"progress":{"labeled":labeled,"total":2},"next":target,"complete":labeled==2}
        self.base.sprint_data=result(same,0)
        self.base.enter()
        sprint=self.loc('#studio-next-unlabeled-pistol')
        status=self.loc('#studio-sprint-status')
        progress=self.loc('#studio-pistol-progress')
        note=self.loc('#studio-note')
        self.expect(progress).to_have_text('0 / 2 pistol rounds labeled')
        sprint.click()
        self.expect(self.loc('#studio-round')).to_have_value('13')
        self.expect(self.loc('#studio-viewer [data-bobby-tick]')).to_have_text(f'Tick {exact}')
        self.expect(status).to_have_text('Opened unlabeled pistol round R13.')
        self.assertEqual(len([x for x in self.base.calls if x[0]=="studio-open"]),1)

        self.base.sprint_data=result({**cross,"tick":exact+1},1)
        self.loc('#studio-primary-tactic').select_option('a_split')
        self.loc('#studio-save-round-call').click()
        self.expect(progress).to_have_text('1 / 2 pistol rounds labeled')
        note.fill('Keep this draft while the target is checked.')
        sprint.click()
        self.expect(status).to_contain_text('did not contain the exact saved tick')
        self.expect(note).to_have_value('Keep this draft while the target is checked.')
        self.expect(self.loc('#studio-round')).to_have_value('13')
        self.assertEqual(self.base.decisions,[])
        self.base.sprint_data=result(cross,1)
        self.base.decisions.extend([False,True])
        sprint.click()
        self.expect(sprint).to_be_enabled()
        self.expect(note).to_have_value('Keep this draft while the target is checked.')
        self.expect(self.loc('#studio-demo')).to_have_value(self.base.demo_hash)
        sprint.click()
        self.expect(self.loc('#studio-demo')).to_have_value(digest)
        self.expect(self.loc('#studio-round')).to_have_value('1')
        self.expect(self.loc('#studio-viewer [data-bobby-tick]')).to_have_text(f'Tick {exact}')
        self.expect(status).to_have_text('Opened unlabeled pistol round R1.')
        cached=[data for name,data in self.base.calls if name=="studio-open"]
        self.assertEqual(cached[-1],{"demo_hash":digest,"coverage_key":"pistols"})

        self.base.sprint_data=result(None,2)
        sprint.click()
        self.expect(status).to_have_text('All saved pistol rounds labeled')
        self.expect(progress).to_have_text('2 / 2 pistol rounds labeled')
        for width in (1280,320):
            self.base.page.set_viewport_size({"width":width,"height":720})
            nav_box=self.loc(".studio-sprint-nav").bounding_box()
            self.assertLessEqual(nav_box["x"]+nav_box["width"],width+.5)
            for item in (sprint,progress):
                item_box=item.bounding_box()
                self.assertGreaterEqual(item_box["x"],nav_box["x"]-.5)
                self.assertLessEqual(item_box["x"]+item_box["width"],nav_box["x"]+nav_box["width"]+.5)
        self.assertFalse(any(name in ("open","start","scout") for name,_ in self.base.base.calls))
        self.assertFalse(self.base.base.errors)
