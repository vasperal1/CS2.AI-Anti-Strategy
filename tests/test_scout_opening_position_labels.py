"""Pure fixture tests for spawn observations and repeated pistol labels."""
import unittest
from copy import deepcopy

from bobby.scout_extract import _opening_labels


FREEZE, SCORE, RATE = 300, 1500, 64
FIRST, SECOND = FREEZE + 5 * RATE, FREEZE + 10 * RATE
ROSTER = [{"id":str(i),"side":"CT"} for i in range(1,6)]
PLAYED = ["LongA","LongA","TopofMid","BombsiteB","BombsiteB"]


def fixture(a=PLAYED,b=PLAYED):
    return {tick:{p["id"]:{"steamid":p["id"],"team_num":3,"is_alive":True,
                             "tick":tick,"last_place_name":label} for p,label in zip(ROSTER,labels)}
            for tick,labels in ((FIRST,a),(SECOND,b))}


def read(indexed,score=SCORE,repeated=True):
    return _opening_labels(ROSTER,"CT",indexed,freeze=FREEZE,score=score,rate=RATE,
                            map_name="de_dust2",repeated=repeated)


class OpeningPositionLabelTests(unittest.TestCase):
    def test_all_spawn_is_never_a_setup_even_when_both_samples_match(self):
        for native in ("CTSpawn","CT Spawn","CT_Spawn","CTSpawnArea","Spawn","Counter-Terrorist Spawn"):
            for repeated in (False,True):
                with self.subTest(native=native,repeated=repeated):
                    label,known,reason,evidence=read(fixture([native]*5,[native]*5),repeated=repeated)
                    self.assertEqual(label,"Unknown")
                    self.assertFalse(known)
                    self.assertIn("Starting positions",reason)
                    self.assertEqual((evidence["tick"],evidence["offsetSeconds"],evidence["moment"]),
                                     (FIRST,5,f"tick-{FIRST}"))
                    self.assertEqual(evidence["spawnCount"],5)

    def test_late_exit_does_not_replace_unconfirmed_earlier_setup_with_one_late_sample(self):
        indexed=fixture(["CT Spawn"]*5,PLAYED)
        label,known,_,evidence=read(indexed)
        self.assertFalse(known)
        self.assertEqual(label,"Unknown")
        self.assertEqual(evidence["spawnCount"],5)
        self.assertEqual(evidence["labeled"],5)

    def test_mixed_spawn_does_not_rank_but_keeps_partial_start_context(self):
        indexed=fixture(["CTSpawn","LongA","LongA","TopofMid",None])
        _,known,_,evidence=read(indexed)
        self.assertFalse(known)
        self.assertEqual(evidence["spawnCount"],1)
        self.assertEqual(evidence["labeled"],4)
        self.assertFalse(evidence["complete"])

    def test_same_nonspawn_actor_labels_repeat_not_merely_same_team_distribution(self):
        label,known,reason,evidence=read(fixture())
        self.assertTrue(known)
        self.assertIn("2 Long A",label)
        self.assertIn("same five",reason)
        self.assertIn("not a continuous hold",reason)
        self.assertEqual(evidence["spawnCount"],0)
        swapped=PLAYED.copy()
        swapped[0],swapped[2]=swapped[2],swapped[0]
        self.assertFalse(read(fixture(PLAYED,swapped))[1])

    def test_early_score_ends_eligibility_even_if_matching_fake_rows_exist(self):
        for score in (FIRST-1,FIRST):
            self.assertIsNone(read(fixture(),score)[-1])
        self.assertFalse(read(fixture(),SECOND)[1])

    def test_missing_dead_conflicting_actor_or_wrong_sample_never_confirms(self):
        for field,value in (("is_alive",False),("last_place_name",None),("team_num",2),
                            ("steamid","88"),("tick",SECOND-1)):
            f=fixture()
            f[SECOND]["1"][field]=value
            self.assertFalse(read(f)[1])
            self.assertEqual(read(f)[-1]["labeled"],5)
        f=deepcopy(fixture())
        del f[SECOND]["1"] # Dropped packet or ambiguous/duplicate raw sample.
        self.assertFalse(read(f)[1])
