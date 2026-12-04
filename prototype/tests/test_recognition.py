"""T1 测试：识别加固离线可验证部分。

只用标准库 unittest，离线跑。等阶角标点阵与 HUD 序列全部
手写，不许为通过测试而改期望。
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from recognition import (RECOGNIZERS, THEMES, _canonical,  # noqa: E402
                         acceptance_matrix, match_tier_badge,
                         offline_checklist, stable_hud_reading)

ALL_BLACK = ["000", "000", "000", "000", "000"]


class TestAcceptanceMatrix(unittest.TestCase):
    def test_three_themes_five_recognizers(self):
        m = acceptance_matrix()
        self.assertEqual(len(m), 15)
        self.assertEqual({(c["theme"], c["recognizer"]) for c in m},
                         {(t, r) for t in THEMES for r in RECOGNIZERS})
        for c in m:
            self.assertIn(c["status"], ("passed_short", "partial", "failed",
                                        "not_deployed", "unknown"))
            self.assertTrue(c["evidence"])

    def test_recorded_failures_are_present(self):
        m = {(c["theme"], c["recognizer"]): c for c in acceptance_matrix()}
        self.assertEqual(m[("乌萨斯", "tier_badge")]["status"], "failed")
        self.assertEqual(m[("乌萨斯", "round_number")]["status"], "failed")
        self.assertEqual(m[("可露希尔", "field")]["status"], "partial")
        self.assertEqual(m[("终端", "tier_badge")]["status"], "not_deployed")


class TestTierBadge(unittest.TestCase):
    def test_clean_grids_match_all_tiers_terminal(self):
        for roman, tier in (("I", 1), ("II", 2), ("III", 3),
                            ("IV", 4), ("V", 5), ("VI", 6)):
            out = match_tier_badge(_canonical(roman), "终端")
            self.assertEqual(out["tier"], tier, roman)
            self.assertEqual(out["status"], "matched")
            self.assertEqual(out["confidence"], 1.0)

    def test_ursus_degraded_never_guesses_wrong_tier(self):
        # 乌萨斯合成退化后：III 与 VI 退回 unknown，不猜错等阶；
        # 其余仍能匹配（置信度 < 1.0，标明退化后）。
        for roman, tier in (("I", 1), ("II", 2), ("IV", 4), ("V", 5)):
            out = match_tier_badge(_canonical(roman), "乌萨斯")
            self.assertEqual(out["tier"], tier, roman)
            self.assertLess(out["confidence"], 1.0)
        for roman in ("III", "VI"):
            out = match_tier_badge(_canonical(roman), "乌萨斯")
            self.assertIsNone(out["tier"], roman)
            self.assertEqual(out["status"], "unknown")

    def test_all_black_is_unknown_not_tier_zero(self):
        out = match_tier_badge(ALL_BLACK, "乌萨斯")
        self.assertIsNone(out["tier"])
        self.assertEqual(out["status"], "unknown")

    def test_garbage_grid_is_unknown(self):
        grid = ["10101", "01010", "10101", "01010", "10101"]
        out = match_tier_badge(grid, "终端")
        self.assertIsNone(out["tier"])
        self.assertEqual(out["status"], "unknown")

    def test_invalid_theme_raises(self):
        with self.assertRaises(ValueError):
            match_tier_badge(_canonical("I"), "默认")


class TestHudStability(unittest.TestCase):
    def test_two_stable_frames_accepted(self):
        out = stable_hud_reading([
            {"frame": 1, "round": 4, "funds": 5},
            {"frame": 2, "round": 4, "funds": 5},
        ])
        self.assertEqual(out["round"], 4)
        self.assertEqual(out["funds"], 5)
        self.assertTrue(out["stable"])
        self.assertEqual(out["flags"], [])

    def test_single_frame_not_trusted(self):
        out = stable_hud_reading([{"frame": 1, "round": 4, "funds": 5}])
        self.assertIsNone(out["round"])
        self.assertFalse(out["stable"])

    def test_round_regression_flagged_and_old_value_kept(self):
        # 实测倒退序列 4 -> 3 -> 1 -> 2。
        out = stable_hud_reading([
            {"frame": 1, "round": 4, "funds": 5},
            {"frame": 2, "round": 4, "funds": 5},
            {"frame": 3, "round": 3, "funds": 5},
            {"frame": 4, "round": 3, "funds": 6},
            {"frame": 5, "round": 1, "funds": 6},
            {"frame": 6, "round": 2, "funds": 6},
        ])
        self.assertEqual(out["round"], 4)
        self.assertTrue(any("round_regression" in f for f in out["flags"]))

    def test_none_frames_do_not_accept(self):
        out = stable_hud_reading([
            {"frame": 1, "round": None, "funds": None},
            {"frame": 2, "round": None, "funds": None},
        ])
        self.assertIsNone(out["round"])
        self.assertFalse(out["stable"])


class TestChecklist(unittest.TestCase):
    def test_live_windows_items_remain(self):
        c = offline_checklist()
        self.assertTrue(c["offline_verified"])
        self.assertTrue(any("一键读全场" in s for s in c["needs_live_windows"]))
        self.assertTrue(any("ONNX" in s for s in c["needs_live_windows"]))


if __name__ == "__main__":
    unittest.main()
