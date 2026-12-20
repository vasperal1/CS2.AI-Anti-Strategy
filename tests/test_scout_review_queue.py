"""5.2 pure review projections. Fixtures represent the persisted wire boundary, not demos."""
from copy import deepcopy
import unittest

from bobby.scout_review import coverage_summary, iter_items, merge_items, review_key
from bobby.scout_saved_rules import split_report

SHA = 'a' * 64


def findings(**kw):
    return dict(dict(primaryLabel='Default', confidence='observed', openingDuel={
        'contactCoverage':'observed','killCoverage':'observed'}), **kw)


def saved(t=None, ct=None, **changes):
    sides = [dict(side=s, team=f'{s} team', tactics=rule) for s,rule in [
        ('T', t if t is not None else findings()), ('CT', ct if ct is not None else findings())]]
    row = dict(id='row-1',round=1,source={'roundStartTick':90,'roundEndTick':210,'demoSha256':SHA},
               moments=[{'tick':tick,'id':f'tick-{tick}'} for tick in (100,150,200)],
               openingMoment='tick-100',teamOptions=sides,**sides[0])
    row.update(changes)
    return {'demoSha256':SHA,'recording':{'sha256':SHA}, 'rounds':[row]}


def proj(report, scope='regulation', capture=None):
    e,f=split_report(report,capture)
    return list(iter_items(evidence=e,findings=f,demo_sha256=SHA,coverage_key=scope,
                           map_name='de_mirage',filename='one.dem'))


class ReviewQueueTests(unittest.TestCase):
    def test_separate_sides_skip_top_duplicate_and_never_mutate_inputs(self):
        t = findings(confidence='inferred',anchorTick=150,anchorMoment='tick-150')
        ct = findings(confidence='partial',anchorTick=150,anchorMoment='tick-150',
                      lurkCoverage='unknown')
        report=saved(t,ct)
        initial=deepcopy(report)
        rows=proj(report)
        self.assertEqual({i['rule_key'] for i in rows},{'primary_tactic:CT','primary_tactic:T'})
        self.assertEqual(len(rows),2)
        self.assertTrue(all(i['can_jump'] and i['target_tick']==150 for i in rows))
        self.assertEqual(report,initial)

    def test_group_distinct_lurk_players_with_names_in_label_and_do_not_count_nominee_twice(self):
        p1={'player':'Zeta','playerId':'42','tick':150,'moment':'tick-150','distanceVerified':False}
        p2={'player':'Alpha','playerId':'11','tick':150,'moment':'tick-150','distanceVerified':True}
        rows=proj(saved(findings(lurk=p1,lurkCandidates=[p1,p2],lurkCoverage='partial')))
        self.assertEqual(len(rows),1)
        i=rows[0]
        self.assertEqual((i['target_tick'],i['rule_key'],i['can_jump']),(150,'lurk:T',True))
        self.assertEqual(i['flags'],['unsure','lurk'])
        self.assertEqual(i['flagged_players'],['Alpha','Zeta'])
        self.assertEqual(i['bobby_label'],'Lurk candidates: Alpha, Zeta')
        self.assertIn('not verified',i['reason'])

    def test_oversize_non_native_call_never_saves_a_truncated_player_identity(self):
        name='a'*520
        rows=proj(saved(findings(lurk={'player':name,'tick':150},lurkCoverage='partial')))
        self.assertEqual(rows[0]['flagged_players'],[name])
        self.assertFalse(rows[0]['reviewable'])

    def test_lurk_coverage_only_on_applicable_t_side_no_fabricated_player(self):
        rows=proj(saved(findings(lurkCoverage='unknown'),findings(lurkCoverage='partial')))
        self.assertEqual([(i['rule_key'],i['anchor_kind']) for i in rows],[('lurk_coverage:T','review_point')])
        self.assertFalse(rows[0]['flagged_players'])
        self.assertEqual(proj(saved(findings(lurkCoverage='unknown',tempoBucket='uncommitted'))),[])

    def test_explicit_ties_preserve_tick_not_actor_and_none_observed_is_not_unknown(self):
        t=findings(openingDuel={'contactCoverage':'tied','killCoverage':'unknown'})
        ct=findings(openingDuel={'contactCoverage':'none_observed','killCoverage':'none_observed'})
        tied={'firstDamage':[{'tick':150,'tickClock':'demo','attackerId':v} for v in ('7','8')]}
        rows=proj(saved(t,ct,contacts=tied))
        self.assertEqual([(i['rule_key'],i['anchor_kind'],i['target_tick']) for i in rows],[
            ('opening_contact:T','event',150),('opening_kill:T','review_point',100)])
        self.assertTrue(all(not i['flagged_players'] for i in rows))
        self.assertIn('not the event time',rows[1]['reason'])

    def test_pruned_moment_stale_binding_duplicate_and_out_of_round_do_not_jump(self):
        for tick,pin,moments in [
              (151,'tick-151',[{'tick':150,'id':'tick-150'}]),
              (150,'tick-155',[{'tick':150,'id':'tick-150'}]),
              (150,'tick-150',[{'tick':150,'id':'tick-150'}]*2),
              (220,'tick-220',[{'tick':220,'id':'tick-220'}])]:
            with self.subTest(tick=tick,pin=pin,moments=moments):
                row=proj(saved(findings(confidence='partial',anchorTick=tick,anchorMoment=pin),moments=moments))[0]
                self.assertEqual(row['target_tick'],tick)
                self.assertIsNone(row['moment_id'])
                self.assertFalse(row['reviewable'] or row['can_jump'])
        row=proj(saved(findings(confidence='unknown'),moments=[]))[0]
        self.assertIsNone(row['target_tick'])
        self.assertFalse(row['reviewable'])

    def test_recording_coverage_does_not_claim_missing_rounds_were_played(self):
        report=saved()
        report['recording']['roundCoverage']={'state':'partial','complete':False,
                                             'unverifiedRoundNumbers':[1,2,2,3,25,True]}
        rows=proj(report)
        self.assertEqual([i['round_number'] for i in rows],[2,3])
        self.assertTrue(all(i['target_tick'] is None and i['can_jump'] is False and i['reviewable'] is False
                            and i['side'] is None and i['bobby_label']=='Not recorded' for i in rows))

    def test_missing_tactical_families_are_not_invented(self):
        report=saved()
        for v in [report['rounds'][0], *report['rounds'][0]['teamOptions']]:
            v.pop('tactics',None)
        self.assertEqual(proj(report),[])

    def test_dedup_scope_and_reviewed_stale_no_retargeting(self):
        r=saved(findings(confidence='partial',anchorTick=150,anchorMoment='tick-150'))
        a=proj(r,'pistols:overlay:same')[0]
        b=proj(r,'regulation:overlay:same')[0]
        key=review_key(a)
        label=dict(zip(('demo_sha256','round_number','rule_key','target_tick'),key),
                   bobby_label='Original label',verdict='false_positive',note='Late rotation',updated_at=7)
        for inputs in ([a,b],[b,a]):
            out=merge_items(inputs,[label])
            self.assertEqual(len(out),1)
            self.assertEqual((out[0]['coverage_key'],out[0]['existing_verdict'],out[0]['reviewed_label']),
                              ('regulation:overlay:same','false_positive','Original label'))
            self.assertIn('reviewed',out[0]['flags'])
            self.assertNotIn('reviewed',a['flags'])
        new=dict(b,target_tick=200,moment_id='tick-200')
        new,old=merge_items([new],[label])
        self.assertIsNone(new['existing_verdict'])
        self.assertEqual((old['flags'],old['target_tick'],old['bobby_label']),(['reviewed'],150,'Original label'))
        self.assertFalse(old['reviewable'] or old['can_jump'])
        self.assertEqual(old['note'],'Late rotation')

    def test_coverage_summary_native_exact_same_identity_coordinates_not_radar_xy(self):
        report=saved()
        report['rounds'].append({'id':'row-2','round':2,'moments':[{'tick':999,'players':[{'x':4,'y':4}]}]})
        a=['id',True,True,2,True,'Mid',100,200,None]
        actors=[a,['id2',True,True,2,True,None,None,None,10],['stale',False,True,2,True,'A',1,2,3]]
        cap={'format':1,'rounds':{'row-1':{'frames':[[100,actors],[150,[a]], [200,[['x',True,False,2,True,'A',1,2,3]]]]}}}
        e,_=split_report(report,cap)
        q=coverage_summary(e)
        self.assertEqual((q['sampled_tick_count'],q['sample_row_count'],q['native_coverage']),(2,3,'partial'))
        self.assertTrue(q['has_x'] and q['has_y'] and q['has_z'])
        self.assertEqual((q['has_xyz'],q['xyz_row_count'],q['last_place_name_row_count']),(False,0,2))
        self.assertEqual(q['round_count'],2)
        q2=coverage_summary(split_report(report)[0])
        self.assertIsNone(q2['sampled_tick_count'])
        self.assertIsNone(q2['has_xyz'])
        self.assertEqual(q2['native_coverage'],'not_captured')

    def test_mismatched_id_and_parallel_array_shape_fail_closed(self):
        report=saved()
        report['recording']['sha256']='b'*64
        with self.assertRaises(ValueError): proj(report)
        e,f=split_report(saved())
        f['rounds']=[]
        with self.assertRaises(ValueError):
            list(iter_items(evidence=e,findings=f,demo_sha256=SHA,coverage_key='pistols',map_name=None,filename=None))
