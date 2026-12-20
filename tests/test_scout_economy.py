"""Isolation/regression tests for the standalone freeze-end loadout rule."""

import copy
import unittest

from bobby.scout_economy import FIELDS, RULESET, classify_economy, extract_economy, compact_round_economy


TICK = 9000


def fixture():
    roster, rows = [], []
    for side, team_num, pistol in (("CT", 3, 61), ("T", 2, 4)):
        for i in range(5):
            player_id = str(team_num * 10 + i + 1)
            roster.append({"id": player_id, "side": side})
            rows.append({
                "tick": TICK, "steamid": int(player_id), "team_num": team_num,
                "is_alive": True, "is_warmup_period": False, "is_freeze_period": False,
                "inventory_as_ids": [42 if side == "CT" else 59, pistol],
                "armor_value": 0, "has_helmet": False, "has_defuser": False,
            })
    rows[1]["inventory_as_ids"].append(43)
    rows[5]["inventory_as_ids"].append(49)  # Bomb isn't purchased equipment.
    return rows, roster


class EconomyRuleTests(unittest.TestCase):
    def setUp(self):
        self.rows, self.roster = fixture()

    def analyze(self, phase="regulation_buy"):
        result = classify_economy(self.rows, self.roster, freeze_tick=TICK, phase=phase)
        self.assertEqual(result["ruleset"], RULESET)
        self.assertEqual(result["sampleTick"], TICK)
        self.assertEqual(result["tickClock"], "demo")
        self.assertFalse(result["intentInferred"])
        return result["sides"]

    def test_full_and_eco_from_kit_not_finances(self):
        # Four armored rifle/sniper carriers satisfy v1, even with inherited gear.
        for i, value in enumerate((7, 13, 9, 60)):
            self.rows[i]["inventory_as_ids"].append(value)
            self.rows[i].update(armor_value=89, start_balance=4600, balance=4600,
                                cash_spent_this_round=0, current_equip_value=4350,
                                round_start_equip_value=4350)
        self.rows[4]["inventory_as_ids"].append(40)  # Scout doesn't count as heavy sniper.
        res = self.analyze()
        self.assertEqual(res["CT"]["classification"], "full")
        self.assertEqual(res["CT"]["counts"]["armoredRiflesOrHeavySnipers"], 4)
        self.assertEqual(res["CT"]["players"][0]["cashSpentReported"], 0)
        self.assertEqual(res["CT"]["players"][0]["roundStartEquipmentValue"], 4350)
        self.assertEqual(res["T"]["classification"], "strict_eco")
        self.assertIsNone(res["T"]["players"][0]["balance"])

    def test_pistol_and_overtime_do_not_receive_regulation_buy_label(self):
        for phase in ("regulation_pistol", "overtime"):
            with self.subTest(phase=phase):
                res = self.analyze(phase)
                self.assertEqual(res["CT"]["classification"], "not_applicable")
                self.assertEqual(res["CT"]["coverage"], "complete")
                self.assertEqual(res["CT"]["counts"]["observedPlayers"], 5)
        self.assertEqual(self.analyze("unknown")["CT"]["classification"], "unknown")

    def test_eco_threshold_does_not_promote_upgrades_kits_or_two_nades(self):
        for change in (
            {"inventory_as_ids": [42, 1]},
            {"inventory_as_ids": [42, 61, 43]},
            {"armor_value": 21},
            {"has_defuser": True},
            {"inventory_as_ids": [42, 61, 31]},
        ):
            with self.subTest(change=change):
                self.rows, self.roster = fixture()
                self.rows[0].update(change)
                self.assertEqual(self.analyze()["CT"]["classification"], "mixed")

    def test_missing_fields_off_tick_conflict_dead_and_unknown_items_abstain(self):
        for change in (
            {"inventory_as_ids": []}, {"inventory_as_ids": [42, 61, 9999]},
            {"inventory_as_ids": [42, 61, 49]}, {"armor_value": None},
            {"steamid": float(31)}, {"is_alive": False}, {"is_warmup_period": True},
            {"is_freeze_period": True}, {"tick": TICK - 1}, {"team_num": 2},
            {"has_helmet": True}, {"has_defuser": None},
        ):
            with self.subTest(change=change):
                self.rows, self.roster = fixture()
                self.rows[0].update(change)
                result = self.analyze()["CT"]
                self.assertEqual(result["classification"], "unknown")
                self.assertEqual(result["coverage"], "incomplete")
                self.assertIsNone(result["counts"]["grenades"])
                self.assertIn("31", result["unavailablePlayerIds"])

    def test_exact_duplicate_and_extra_players_get_no_extra_vote(self):
        self.rows.append(copy.deepcopy(self.rows[0]))
        self.assertEqual(self.analyze()["CT"]["classification"], "unknown")
        self.rows, self.roster = fixture()
        self.rows.append({**self.rows[0], "steamid": 999})
        self.assertEqual(self.analyze()["CT"]["classification"], "unknown")
        self.rows, self.roster = fixture()
        self.roster.append(copy.deepcopy(self.roster[0]))
        self.assertEqual(self.analyze()["CT"]["classification"], "unknown")

    def test_invalid_phases_or_ticks_cannot_trigger_parser(self):
        class Uncalled:
            def parse_ticks(self, *args, **kwargs):
                raise AssertionError("invalid scope should be rejected first")
        with self.assertRaises(ValueError):
            extract_economy(Uncalled(), self.roster, freeze_tick=True, phase="regulation_buy")
        with self.assertRaises(ValueError):
            extract_economy(Uncalled(), self.roster, freeze_tick=TICK, phase="full")

    def test_native_wrapper_queries_one_tick_and_marks_missing_source(self):
        case = self
        class Frame:
            def to_dict(self, orient):
                case.assertEqual(orient, "records")
                return case.rows
        class Decoder:
            def parse_ticks(self, props, *, ticks):
                case.assertEqual(props, list(FIELDS))
                case.assertEqual(ticks, [TICK])
                return Frame()
        class Broken:
            def parse_ticks(self, *args, **kwargs):
                raise RuntimeError("source field unavailable")
        result = extract_economy(Decoder(), self.roster, freeze_tick=TICK, phase="regulation_buy")
        self.assertEqual(result["snapshotStatus"], "read")
        self.assertEqual(result["sides"]["CT"]["classification"], "strict_eco")
        missing = extract_economy(Broken(), self.roster, freeze_tick=TICK, phase="regulation_buy")
        self.assertEqual(missing["snapshotStatus"], "unavailable")
        self.assertEqual(missing["sides"]["CT"]["classification"], "unknown")

    def test_regulation_compaction_hides_raw_player_data(self):
        self.rows[5].update(armor_value=76, has_helmet=True, balance=3500)
        raw = classify_economy(self.rows, self.roster, freeze_tick=TICK, phase="regulation_buy")
        # The projection allowlists fields rather than forwarding arbitrary
        # parser metadata through the public card.
        raw["sides"]["CT"]["counts"]["privatePlayerIds"] = ["hidden"]
        raw["sides"]["CT"]["players"][0]["privateNote"] = "hidden"
        payload = compact_round_economy(raw)
        self.assertEqual(payload["sampleTick"], TICK)
        self.assertEqual(payload["tickClock"], "demo")
        self.assertEqual(payload["ruleset"], RULESET)
        self.assertIs(payload["intentInferred"], False)
        self.assertEqual(payload["sides"]["CT"]["displayLabel"], "Minimal kit")
        self.assertEqual(payload["sides"]["T"]["displayLabel"], "Mixed kit")
        self.assertEqual(payload["sides"]["T"]["counts"]["armorPlayers"], 1)
        self.assertEqual(payload["sides"]["T"]["counts"]["helmetPlayers"], 1)
        self.assertEqual(payload["sides"]["T"]["counts"]["kitPlayers"], 0)
        for side in payload["sides"].values():
            self.assertNotIn("players", side)
            self.assertNotIn("unavailablePlayerIds", side)
            self.assertNotIn("privatePlayerIds", side["counts"])

    def test_compaction_pistol_keeps_facts_and_unknown_never_becomes_zero(self):
        self.rows[0].update(has_defuser=True)
        r = classify_economy(self.rows, self.roster, freeze_tick=TICK, phase="regulation_pistol")
        ct = compact_round_economy(r)["sides"]["CT"]
        self.assertEqual(ct["classification"], "not_applicable")
        self.assertEqual(ct["counts"]["kitPlayers"], 1)
        r = classify_economy(self.rows[1:], self.roster, freeze_tick=TICK, phase="regulation_buy")
        out = compact_round_economy(r)["sides"]
        self.assertEqual(out["CT"]["classification"], "unknown")
        self.assertEqual(out["CT"]["counts"]["completePlayers"], 4)
        for field in ("kitPlayers", "grenades", "armorPlayers", "armoredRiflesOrHeavySnipers"):
            self.assertIsNone(out["CT"]["counts"][field])
        self.assertEqual(out["T"]["coverage"], "complete")
        unavailable = classify_economy([], self.roster, freeze_tick=TICK, phase="regulation_buy")
        unavailable["snapshotStatus"] = "unavailable"
        out = compact_round_economy(unavailable)
        self.assertEqual(out["snapshotStatus"], "unavailable")
        self.assertIn("sample was unavailable", out["sides"]["CT"]["reason"])
