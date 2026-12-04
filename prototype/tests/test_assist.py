"""T9 测试：档 A 手操辅助呈现层。

只用标准库 unittest，离线跑。调整系数按 assist.py 里的
写死口径手算，不许为通过测试而改期望。
"""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from assist import adjust_score, boss_blood_tradeoff, render, validate_preferences  # noqa: E402
from engine import load_data, load_snapshot  # noqa: E402

ROOT = Path(__file__).parent.parent
DATA = load_data()
SNAP = load_snapshot(ROOT / "examples" / "snapshot_example.json")


def entry(covenant, score, layers_now, layers_projected, members=3, confidence=1.0):
    return {"covenant": covenant, "score": score, "layers_now": layers_now,
            "layers_projected_3r": layers_projected,
            "members_on_field": members, "confidence": confidence,
            "verdict": "值得打" if score >= 60 else "勉强能打",
            "benefit_at_projected": {}, "reasons": []}


class TestPreferences(unittest.TestCase):
    def test_defaults(self):
        p = validate_preferences(None)
        self.assertEqual(p, {"mode": "brain_off", "risk": "conservative",
                             "goal": "clear", "max_routes": 2})

    def test_invalid_values_raise_not_silently_default(self):
        for bad in ({"mode": "auto"}, {"risk": "middle"}, {"goal": "win"},
                    {"max_routes": 5}, {"max_routes": 1}):
            with self.assertRaises(ValueError, msg=str(bad)):
                validate_preferences(bad)


class TestAdjustScore(unittest.TestCase):
    def test_layers_goal_flips_ranking(self):
        # A：高分低层；B：低分高投影层。
        a = entry("A", 70, 0, 0)
        b = entry("B", 50, 0, 40)
        a_clear, _ = adjust_score(a, "conservative", "clear")
        b_clear, _ = adjust_score(b, "conservative", "clear")
        self.assertGreater(a_clear, b_clear)  # 通关优先：A 70 > B 35
        a_layers, _ = adjust_score(a, "aggressive", "layers")
        b_layers, _ = adjust_score(b, "aggressive", "layers")
        # B：50 + 40*0.5（高层数）+ 40*0.3（激进）= 82 > A 70
        self.assertEqual(b_layers, 82.0)
        self.assertGreater(b_layers, a_layers)

    def test_conservative_penalises_unactivated_and_low_conf(self):
        e = entry("X", 50, 0, 10, members=2, confidence=0.7)
        adj, notes = adjust_score(e, "conservative", "clear")
        # 50 - 10（通关未激活）- 5（稳健未激活）- 5（低置信度）= 30
        self.assertEqual(adj, 30.0)
        self.assertEqual(len(notes), 3)

    def test_aggressive_rewards_waiting(self):
        e = entry("X", 50, 0, 24)
        adj, _ = adjust_score(e, "aggressive", "clear")
        self.assertEqual(adj, 50 + 24 * 0.3)


class TestBrainOff(unittest.TestCase):
    def test_demo_highlight_is_buy_black_key_no_autoclick(self):
        out = render(copy.deepcopy(SNAP), {"mode": "brain_off"}, DATA)
        hl = out["highlight"]
        self.assertEqual(hl["kind"], "buy")
        self.assertEqual(hl["target"], "黑键")
        self.assertEqual(hl["shop_index"], 0)
        self.assertEqual(hl["frame"], "key")
        self.assertFalse(hl["auto_click"])
        self.assertFalse(hl["blocks_other_clicks"])
        self.assertEqual(out["top_covenant"], "莱塔尼亚")

    def test_guesses_listed_but_render_continues(self):
        snap = copy.deepcopy(SNAP)
        snap["guessed_fields"] = ["商店第 2 张牌疑似黑键（未确认）"]
        out = render(snap, {"mode": "brain_off"}, DATA)
        self.assertIn("商店第 2 张牌疑似黑键（未确认）", out["guesses"])
        self.assertIn("highlight", out)

    def test_change_notice_detects_top_change_silently(self):
        prev = {"top_covenant": "叙拉古"}
        out = render(copy.deepcopy(SNAP), {"mode": "brain_off"}, DATA,
                     previous=prev)
        self.assertTrue(out["change_notice"]["changed"])
        self.assertEqual(out["change_notice"]["from"], "叙拉古")
        self.assertEqual(out["change_notice"]["to"], "莱塔尼亚")
        self.assertFalse(out["change_notice"]["notify"])

    def test_boss_blood_is_unknown_not_a_number(self):
        out = render(copy.deepcopy(SNAP), {"mode": "brain_off"}, DATA)
        self.assertEqual(out["boss_blood_tradeoff"]["status"], "unknown")
        self.assertEqual(boss_blood_tradeoff()["status"], "unknown")

    def test_deterministic(self):
        a = render(copy.deepcopy(SNAP), {"mode": "brain_off"}, DATA)
        b = render(copy.deepcopy(SNAP), {"mode": "brain_off"}, DATA)
        self.assertEqual(a, b)


class TestExpert(unittest.TestCase):
    def test_routes_have_cards_ledger_and_probs(self):
        out = render(copy.deepcopy(SNAP),
                     {"mode": "expert", "risk": "aggressive",
                      "goal": "layers", "max_routes": 3}, DATA)
        self.assertEqual(out["mode"], "expert")
        self.assertLessEqual(len(out["routes"]), 3)
        card = out["routes"][0]
        self.assertEqual(card["covenant"], "莱塔尼亚")
        self.assertEqual(card["score_raw"], 78.0)
        # 78 + 24*0.5（高层数）+ 24*0.3（激进）= 97.2
        self.assertEqual(card["score_adjusted"], 97.2)
        self.assertIn("funds_ledger", card)
        self.assertIn("recommendation", card["funds_ledger"])
        self.assertIn("earliest_upgrade_round", card["funds_ledger"])
        self.assertEqual(card["key_picks"][0]["name"], "黑键")
        # 已在商店里的牌不写 0 概率
        self.assertIsNone(card["key_picks"][0]["prob_next_refresh"])
        self.assertIn("detail", card)
        self.assertEqual(card["detail"]["greedy_sequence"][0]["name"], "黑键")

    def test_all_preference_combos_keep_demo_top(self):
        for risk in ("aggressive", "conservative"):
            for goal in ("clear", "layers"):
                out = render(copy.deepcopy(SNAP),
                             {"mode": "expert", "risk": risk, "goal": goal,
                              "max_routes": 2}, DATA)
                self.assertEqual(out["top_covenant"], "莱塔尼亚")


if __name__ == "__main__":
    unittest.main()
