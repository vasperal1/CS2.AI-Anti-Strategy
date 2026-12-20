from unittest import TestCase
from bobby.scout_identify import _matchup, _opening


class IdentifyTests(TestCase):
    def test_opening_is_unambiguous_and_post_marker(self):
        def event(t, live=True, rounds=0):
            return {"tick": t, "is_warmup_period": not live, "total_rounds_played": rounds}
        events = {"begin_new_match": [event(100)], "round_start": [event(1), event(99)],
                  "round_freeze_end": [event(45), event(101, False), event(150), event(400, rounds=1)]}
        self.assertEqual(_opening(events), 150)
        self.assertIsNone(_opening({**events, "begin_new_match": []}))
        events["round_freeze_end"].append(event(160))
        self.assertIsNone(_opening(events))

    def test_exact_roster_and_named_sides(self):
        rows = [{"tick": 20, "team_num": side, "steamid": side*10+i, "team_clan_name": name}
                for side, name in [(2, "星雲"), (3, "Thunder")] for i in range(5)]
        self.assertEqual(_matchup(rows, 20)["teamMatchup"], ["Thunder", "星雲"])
        self.assertIsNone(_matchup(rows, 21))
        self.assertIsNone(_matchup(rows[:-1], 20))
        self.assertIsNone(_matchup(rows+[rows[0]], 20))
        self.assertIsNone(_matchup([dict(rows[0], team_clan_name="Other"), *rows[1:]], 20))
        self.assertIsNone(_matchup([dict(row, team_clan_name="CT") if row["team_num"]==3 else row for row in rows], 20))
