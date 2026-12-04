"""T6 测试：复盘入口 + 5 组高难局面老玩家对照。

只用标准库 unittest，离线跑。期望值全部按引擎实际输出手算核对过，
不许为通过测试而改期望；冻结项（R2 命根-ban、L-G3 300 层）只断言
对照记录存在且标 frozen，不断言引擎结论本身。
"""
import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from engine import load_data  # noqa: E402
from replay import replay_frame, replay_game  # noqa: E402
from veteran import compare_all  # noqa: E402

ROOT = Path(__file__).parent.parent
DATA = load_data()
LOG = json.loads((ROOT / "examples" / "game_log_example.json").read_text(encoding="utf-8"))


class TestReplay(unittest.TestCase):
    def test_example_log_summary(self):
        rep = replay_game(copy.deepcopy(LOG), DATA)
        self.assertEqual(rep["summary"]["frames"], 3)
        self.assertEqual(rep["summary"]["matched"], 1)
        self.assertEqual(rep["summary"]["diverged"], 2)
        self.assertEqual(rep["summary"]["gain_lost_total"], 31.0)

    def test_frame1_matches_engine(self):
        rep = replay_game(copy.deepcopy(LOG), DATA)
        f1 = rep["frames"][0]
        self.assertTrue(f1["match"])
        self.assertEqual(f1["engine_recommendation"]["target"], "黑键")
        self.assertEqual(f1["gain_lost"], 0.0)
        self.assertEqual(f1["missed_cards"], [])
        self.assertEqual(f1["placement"]["loss_points"], 0.0)
        self.assertEqual(f1["funds"]["remaining_after_action"], 2)

    def test_frame2_refresh_misses_pure_ember(self):
        rep = replay_game(copy.deepcopy(LOG), DATA)
        f2 = rep["frames"][1]
        self.assertFalse(f2["match"])
        self.assertEqual(f2["engine_recommendation"]["target"], "纯烬艾雅法拉")
        self.assertEqual(f2["gain_lost"], 14.0)
        self.assertEqual([m["name"] for m in f2["missed_cards"]],
                         ["纯烬艾雅法拉"])
        self.assertEqual(f2["placement"]["loss_points"], 15.0)
        self.assertEqual(f2["placement"]["actual"]["unmet"][0]["operator"], "地灵")

    def test_frame3_buys_zero_gain_card(self):
        rep = replay_game(copy.deepcopy(LOG), DATA)
        f3 = rep["frames"][2]
        self.assertFalse(f3["match"])
        self.assertEqual(f3["gain_lost"], 17.0)
        self.assertEqual([m["name"] for m in f3["missed_cards"]], ["折光"])
        self.assertEqual(f3["placement"]["status"], "not_recorded")

    def test_cumulative_missed(self):
        rep = replay_game(copy.deepcopy(LOG), DATA)
        missed = {m["name"]: m for m in rep["summary"]["missed_cards"]}
        self.assertEqual(missed["纯烬艾雅法拉"]["status"], "missed")
        self.assertEqual(missed["纯烬艾雅法拉"]["max_gain"], 14.0)
        # 折光在日志最后一帧仍在商店里：不算彻底错过，标待定。
        self.assertEqual(missed["折光"]["status"], "still_in_shop_at_end")
        self.assertEqual(missed["折光"]["max_gain"], 17.0)
        self.assertNotIn("黑键", missed)  # 买过的牌不算错过
        self.assertNotIn("空弦", missed)  # 0 收益的牌不算错过

    def test_funds_forecast_and_upgrade_round(self):
        rep = replay_game(copy.deepcopy(LOG), DATA)
        funds = rep["summary"]["funds"]
        self.assertEqual([t["diff"] for t in funds["transitions"]], [0, 0])
        self.assertEqual([t["basis"] for t in funds["transitions"]],
                         ["template", "template"])
        self.assertEqual(funds["earliest_upgrade"]["predicted_round"], 5)
        self.assertEqual(funds["earliest_upgrade"]["actual_round"], 6)
        self.assertFalse(funds["earliest_upgrade"]["match"])

    def test_placement_summary(self):
        rep = replay_game(copy.deepcopy(LOG), DATA)
        place = rep["summary"]["placement"]
        self.assertEqual(place["frames_with_actual"], 2)
        self.assertEqual(place["total_loss_points"], 15.0)
        self.assertEqual(place["worst_frame_round"], 6)

    def test_deterministic(self):
        a = replay_game(copy.deepcopy(LOG), DATA)
        b = replay_game(copy.deepcopy(LOG), DATA)
        self.assertEqual(a, b)

    def test_invalid_log_raises(self):
        with self.assertRaises(ValueError):
            replay_game({"frames": []}, DATA)
        with self.assertRaises(ValueError):
            replay_game({"frames": [{"round": 1}]}, DATA)

    def test_unknown_player_action(self):
        log = copy.deepcopy(LOG)
        del log["frames"][0]["player_action"]
        rep = replay_game(log, DATA)
        self.assertEqual(rep["frames"][0]["player_action"]["kind"], "unknown")
        self.assertFalse(rep["frames"][0]["match"])
        self.assertTrue(rep["frames"][0]["notes"])

    def test_sell_action_does_not_crash(self):
        log = copy.deepcopy(LOG)
        log["frames"][0]["player_action"] = {"kind": "sell", "target": "折光"}
        rep = replay_game(log, DATA)
        self.assertEqual(rep["frames"][0]["player_gain"], 0.0)


class TestVeteran(unittest.TestCase):
    def test_five_cases_and_verdicts(self):
        result = compare_all(DATA)
        self.assertEqual(len(result["cases"]), 5)
        by_id = {c["id"]: c for c in result["cases"]}
        self.assertEqual(by_id["V1"]["verdict"], "gap")
        self.assertEqual(by_id["V2"]["verdict"], "diverge")
        self.assertEqual(by_id["V3"]["verdict"], "agree_with_caveat")
        self.assertEqual(by_id["V4"]["verdict"], "needs_human_review")
        self.assertEqual(by_id["V5"]["verdict"], "needs_human_review")

    def test_frozen_items_untouched(self):
        result = compare_all(DATA)
        self.assertEqual(result["frozen"], ["V2", "V5"])
        by_id = {c["id"]: c for c in result["cases"]}
        self.assertTrue(by_id["V2"]["frozen"])
        self.assertTrue(by_id["V5"]["frozen"])
        # 冻结项只记录对照，不改引擎：V2 仍是 48.8 分勉强能打。
        self.assertEqual(by_id["V2"]["engine"]["sherag_score"], 48.8)
        self.assertEqual(by_id["V2"]["engine"]["sherag_verdict"], "勉强能打")
        # V5 仍是 3 回合投影 24 层，够不到 300 层。
        self.assertEqual(by_id["V5"]["engine"]["main_layers_projected_3r"], 24)

    def test_v1_gap_is_engine_gap_not_refutation(self):
        by_id = {c["id"]: c for c in compare_all(DATA)["cases"]}
        v1 = by_id["V1"]
        self.assertEqual(v1["engine"]["playable_covenants"], 0)
        self.assertEqual(v1["engine"]["early_air_risk"]["air_threat"], "high")
        self.assertEqual(v1["engine"]["anti_air_gap"]["status"], "unknown")

    def test_v3_agree_with_caveat_numbers(self):
        by_id = {c["id"]: c for c in compare_all(DATA)["cases"]}
        v3 = by_id["V3"]
        self.assertEqual(v3["engine"]["top_pick"], "风絮")
        self.assertEqual(v3["engine"]["top_pick_gain"], 13.4)
        self.assertEqual(v3["engine"]["earliest_upgrade_round"], 2)
        self.assertEqual(v3["engine"]["upgrade_value"], 0.0)
        self.assertEqual(v3["engine"]["core_tiers"], {"夕": 6, "烛煌": 6})

    def test_v4_synthesis_unverified(self):
        by_id = {c["id"]: c for c in compare_all(DATA)["cases"]}
        v4 = by_id["V4"]
        self.assertEqual(v4["engine"]["verdict"], "unverified")
        self.assertEqual(v4["engine"]["upgrade_cost"], 13)
        self.assertEqual(v4["engine"]["earliest_upgrade_round"], 8)


if __name__ == "__main__":
    unittest.main()
