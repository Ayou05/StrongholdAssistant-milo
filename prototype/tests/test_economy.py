"""T3 经济模型测试：四张表 + 推演 + 最早升本。

分层断言：PRTS 已确认的值（卖出 1、刷新 1、升本 -1、资金清零）
与模板值（收入、升本基础价、买入价）分开测，模板值失败不代表 PRTS 错，
只代表模板要更新。
"""
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent.parent))
from economy import (buy_price, earliest_upgrade_round, flip_net, income,
                     refresh_cost, sellback, sells_needed_for, simulate,
                     upgrade_cost)  # noqa: E402


class TestConfirmed(unittest.TestCase):
    def test_sellback_default_is_1(self):
        # PRTS 帮助 v2 原文：出售干员获得一定资金（默认 1 点）。
        self.assertEqual(sellback("拉普兰德"), 1)
        self.assertEqual(sellback("地灵", elite=True), 1)

    def test_sellback_specials(self):
        self.assertEqual(sellback("奥斯塔"), 2)
        self.assertEqual(sellback("奥斯塔", elite=True), 3)
        self.assertEqual(sellback("温蒂"), 3)
        self.assertEqual(sellback("温蒂", elite=True), 6)

    def test_refresh_cost_is_1(self):
        self.assertEqual(refresh_cost(), 1)

    def test_flip_truth_is_lossless(self):
        # 真理/至简：买 1 卖 1，净 0（PRTS 已确认，无损翻转成立）。
        self.assertEqual(flip_net("真理", 2)["net"], 0)
        self.assertEqual(flip_net("真理", 2)["basis"], "prts")
        self.assertEqual(flip_net("至简", 3)["net"], 0)

    def test_upgrade_decay_rule(self):
        # 升本每回合 -1，下限 0（PRTS 已确认）；基础价是模板。
        self.assertEqual(upgrade_cost(1, 0)["cost"], 5)
        self.assertEqual(upgrade_cost(1, 2)["cost"], 3)
        self.assertEqual(upgrade_cost(1, 10)["cost"], 0)

    def test_sells_needed_example(self):
        # 设计稿例子：进账 5 升本 7——还差 2，卖 2 个（默认返还 1）就够。
        r = sells_needed_for(7, 5)
        self.assertEqual(r["short"], 2)
        self.assertEqual(r["sells_needed"], 2)
        self.assertEqual(r["basis"], "prts")


class TestTemplate(unittest.TestCase):
    def test_flip_normal_tier1_loses_1(self):
        # 模板买价 2，PRTS 卖价 1 → 每翻转一次亏 1。
        r = flip_net("拉普兰德", 1)
        self.assertEqual(r["net"], -1)
        self.assertEqual(r["basis"], "template")

    def test_income_template(self):
        self.assertEqual(income(1)["income"], 4)
        self.assertEqual(income(2)["income"], 5)
        self.assertEqual(income(3)["income"], 6)
        self.assertEqual(income(9)["income"], 10)
        self.assertEqual(income(1)["basis"], "template")

    def test_buy_price_prts_mode_unknown(self):
        # PRTS-only 模式下非特价干员买价返回 unknown，不编数。
        r = buy_price("拉普兰德", 1, mode="prts")
        self.assertIsNone(r["price"])
        self.assertEqual(r["basis"], "unknown")

    def test_laoli_income(self):
        # 老鲤（PRTS 已确认）：R1/R2 收入 0，R3 收入 15。
        self.assertEqual(income(1, strategy="老鲤")["income"], 0)
        self.assertEqual(income(2, strategy="老鲤")["income"], 0)
        self.assertEqual(income(3, strategy="老鲤")["income"], 15)
        self.assertEqual(income(3, strategy="老鲤")["basis"], "prts")

    def test_earliest_upgrade_template(self):
        # 模板：R1 收入 4 < 升本 5；R2 收入 5，升本价已 -1 到 4 → R2 升。
        r = earliest_upgrade_round(1, 1)
        self.assertEqual(r["round"], 2)
        self.assertEqual(r["basis"], "template")
        # 卖 1 个 I 阶（+1）后 R1 就够：4+1=5。
        r2 = earliest_upgrade_round(1, 1, start_funds=1)
        self.assertEqual(r2["round"], 1)

    def test_earliest_upgrade_prts_unknown(self):
        r = earliest_upgrade_round(1, 1, mode="prts")
        self.assertIsNone(r["round"])
        self.assertEqual(r["basis"], "unknown")

    def test_simulate_funds_reset(self):
        # 非坎诺特：每回合剩余资金清零。
        out = simulate({1: [{"buy": ("拉普兰德", 1)}], 2: []})
        r1, r2 = out["ledger"]
        self.assertEqual(r1["funds_at_start"], 4)
        self.assertEqual(r1["funds_at_end"], 0)  # 4-2=2，回合结束清零
        self.assertEqual(r2["funds_at_start"], 5)  # R2 只剩当回合收入
        self.assertEqual(r2["funds_at_end"], 0)

    def test_simulate_kanot_carries(self):
        # 坎诺特：结余继承。
        out = simulate({1: [{"buy": ("拉普兰德", 1)}], 2: []}, strategy="坎诺特")
        r1, r2 = out["ledger"]
        self.assertEqual(r1["funds_at_end"], 2)  # 4-2=2，继承
        self.assertEqual(r2["funds_at_start"], 7)  # 2+5，无奖励（结余 2 <5）
        self.assertEqual(r2["funds_at_end"], 7)

    def test_simulate_upgrade(self):
        out = simulate({1: [], 2: [{"upgrade": True}]})
        r2 = out["ledger"][1]
        self.assertTrue(r2["actions"][0]["ok"])
        self.assertEqual(r2["actions"][0]["cost"], 4)  # 基础 5，等 1 回合 -1
        self.assertEqual(r2["shop_level"], 2)


if __name__ == "__main__":
    unittest.main()
