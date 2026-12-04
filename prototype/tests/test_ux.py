"""T11 测试：交互规范的可机检部分（ux.py 对应 docs/ux-spec.md）。

只用标准库 unittest，离线跑。期望值按 ux-spec.md 的定稿口径手算，
不许为通过测试而改期望；本产品一栏的点数是目标值不是实测值，
实测值待 Windows 实机后补，改目标必须同步改规范文档与测试。
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from ux import (CLICK_COMPARISON, ENEMY_INFO_VALUES, MODES,  # noqa: E402
                ONE_CLICK_READ_SOURCES, PERSISTENT_LAYER_ITEMS,
                SCREEN_QUESTIONS, check_enemy_recognition,
                clicks_fewer_than_gxyy, enemy_value_allowed,
                first_principles_check, total_clicks,
                validate_persistent_layer, validate_screen)


class TestOneClickRead(unittest.TestCase):
    def test_ten_sources(self):
        self.assertEqual(len(ONE_CLICK_READ_SOURCES), 10)
        for name in ("盟约", "禁表", "商店", "场上", "备战区",
                     "敌人", "路线", "金币", "回合", "指令"):
            self.assertIn(name, ONE_CLICK_READ_SOURCES)

    def test_no_duplicates(self):
        self.assertEqual(len(set(ONE_CLICK_READ_SOURCES)),
                         len(ONE_CLICK_READ_SOURCES))


class TestClickComparison(unittest.TestCase):
    def test_gxyy_total_is_five(self):
        # 用户描述：场上 1 + 备战区 1 + 盟约 1 + 敌人路线 1 + 点开敌人界面 1。
        self.assertEqual(total_clicks(CLICK_COMPARISON, "gxyy"), 5)

    def test_ours_total_is_zero_manual(self):
        # 目标值：1 次触发，0 次手动刷新。
        self.assertEqual(total_clicks(CLICK_COMPARISON, "ours"), 0)

    def test_ours_fewer_than_gxyy(self):
        self.assertTrue(clicks_fewer_than_gxyy())

    def test_bad_who_raises(self):
        with self.assertRaises(ValueError):
            total_clicks(CLICK_COMPARISON, "maa")


class TestScreenValidation(unittest.TestCase):
    def test_five_stages_one_question_each(self):
        self.assertEqual(len(SCREEN_QUESTIONS), 5)
        for stage, question in SCREEN_QUESTIONS.items():
            out = validate_screen({"stage": stage,
                                   "main_answers": [question],
                                   "has_manual_refresh_button": False,
                                   "expanded_layers": ["禁表全貌"]})
            self.assertEqual(out["question"], question)
            self.assertEqual(out["manual_refresh_buttons"], 0)

    def test_two_main_answers_rejected(self):
        with self.assertRaises(ValueError):
            validate_screen({"stage": "shop",
                             "main_answers": ["买哪张？", "卖哪张？"],
                             "has_manual_refresh_button": False})

    def test_zero_main_answers_rejected(self):
        with self.assertRaises(ValueError):
            validate_screen({"stage": "shop", "main_answers": [],
                             "has_manual_refresh_button": False})

    def test_manual_refresh_button_rejected(self):
        with self.assertRaises(ValueError):
            validate_screen({"stage": "rest",
                             "main_answers": ["怎么摆？"],
                             "has_manual_refresh_button": True})

    def test_unknown_stage_rejected(self):
        with self.assertRaises(ValueError):
            validate_screen({"stage": "boss",
                             "main_answers": ["怎么打？"],
                             "has_manual_refresh_button": False})


class TestFirstPrinciples(unittest.TestCase):
    def test_all_three_present(self):
        out = first_principles_check({
            "what_to_do_now": "买黑键",
            "where_to_look": "商店第 0 位",
            "next_step": "下回合升三本"})
        self.assertTrue(out["ok"])
        self.assertEqual(out["missing"], [])

    def test_missing_next_step(self):
        out = first_principles_check({
            "what_to_do_now": "买黑键",
            "where_to_look": "商店第 0 位"})
        self.assertFalse(out["ok"])
        self.assertEqual(out["missing"], ["next_step"])

    def test_empty_screen_missing_all(self):
        out = first_principles_check({})
        self.assertFalse(out["ok"])
        self.assertEqual(out["missing"],
                         ["what_to_do_now", "where_to_look", "next_step"])


class TestModes(unittest.TestCase):
    def test_three_modes_in_design_draft(self):
        # 用户设计稿口径：三种模式，不是两种。
        self.assertEqual(set(MODES), {"newcomer", "brain_off", "expert"})

    def test_newcomer_pending_not_invented(self):
        # 新人模式待落地：状态 pending，不许编一套呈现规则充数。
        self.assertEqual(MODES["newcomer"]["status"], "pending")

    def test_implemented_modes_share_calculation(self):
        # 已落地的两档共用同一份计算（assist.py 口径），这里只登记状态。
        self.assertEqual(MODES["brain_off"]["status"], "implemented")
        self.assertEqual(MODES["expert"]["status"], "implemented")


class TestPersistentLayer(unittest.TestCase):
    def test_four_items(self):
        self.assertEqual(list(PERSISTENT_LAYER_ITEMS),
                         ["区域开放情况", "场上站位情况", "备战区情况", "金币"])

    def test_realtime_ok(self):
        out = validate_persistent_layer(PERSISTENT_LAYER_ITEMS, "realtime")
        self.assertEqual(out["manual_refresh_buttons"], 0)

    def test_manual_refresh_rejected(self):
        with self.assertRaises(ValueError):
            validate_persistent_layer(PERSISTENT_LAYER_ITEMS, "manual")

    def test_missing_item_rejected(self):
        with self.assertRaises(ValueError):
            validate_persistent_layer(
                ["区域开放情况", "场上站位情况", "金币"], "realtime")


class TestEnemyRecognition(unittest.TestCase):
    def test_four_allowed_values(self):
        self.assertEqual(list(ENEMY_INFO_VALUES),
                         ["敌人路线", "波次", "对空判断", "对盾判断"])

    def test_route_wave_air_shield_allowed(self):
        for value in ENEMY_INFO_VALUES:
            self.assertTrue(enemy_value_allowed(value))

    def test_plain_enemy_text_not_allowed(self):
        # 只是把玩家已看到的敌人内容再抄一遍，不产生价值，不许进。
        self.assertFalse(enemy_value_allowed("敌人内容原文"))

    def test_auto_recognition_ok(self):
        out = check_enemy_recognition(manual_open=False, dwell_seconds=0)
        self.assertTrue(out["ok"])
        self.assertEqual(out["problems"], [])

    def test_manual_open_fails(self):
        out = check_enemy_recognition(manual_open=True, dwell_seconds=2)
        self.assertFalse(out["ok"])
        self.assertIn("依赖玩家手动点开敌人界面", out["problems"])
        self.assertIn("要求停留等待 2 秒", out["problems"])

    def test_dwell_only_fails(self):
        out = check_enemy_recognition(manual_open=False, dwell_seconds=2)
        self.assertFalse(out["ok"])


if __name__ == "__main__":
    unittest.main()
