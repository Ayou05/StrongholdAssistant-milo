"""T2 引擎行为测试：单次产层、调度中心等级产层、助力加成、指令查表、小盟约阈值计分。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from engine import decide, load_data  # noqa: E402
from tests.test_engine import base_snapshot  # noqa: E402


class TestOnceGains(unittest.TestCase):
    def test_lappland_counts_once_not_per_round(self):
        # 拉普兰德单次 +3、忍冬单次 +6（12 月 2 日更新后忍冬改为叠层人），
        # 投影 3 回合也只 +9，不是 +27。
        snap = base_snapshot()
        snap["operators"]["on_field"] = [
            {"name": "拉普兰德", "tier": 1, "covenants": ["叙拉古"]},
            {"name": "奥斯塔", "tier": 2, "covenants": ["叙拉古"]},
            {"name": "忍冬", "tier": 3, "covenants": ["叙拉古", "迅捷"]},
        ]
        out = decide(snap)
        sy = next(r for r in out["ranking"] if r["covenant"] == "叙拉古")
        self.assertEqual(sy["layers_projected_3r"], 9)

    def test_ju_gain_is_shop_level(self):
        # 矩：获得时 +调度中心等级（shop_level=3 → +3，精锐 2 倍）。
        snap = base_snapshot()
        snap["shop_level"] = 3
        snap["operators"]["on_field"] = [
            {"name": "拜松", "tier": 1, "covenants": ["炎"]},
            {"name": "矩", "tier": 2, "covenants": ["炎"]},
            {"name": "乌有", "tier": 3, "covenants": ["炎"]},
        ]
        out = decide(snap)
        yan = next(r for r in out["ranking"] if r["covenant"] == "炎")
        # 拜松获得时 +2，矩获得时 +调度中心等级 3 → 共 5
        self.assertEqual(yan["layers_projected_3r"], 5)

    def test_ju_gain_elite_doubles(self):
        snap = base_snapshot()
        snap["shop_level"] = 3
        snap["operators"]["on_field"] = [
            {"name": "拜松", "tier": 1, "covenants": ["炎"]},
            {"name": "矩", "tier": 2, "covenants": ["炎"], "elite": True},
            {"name": "乌有", "tier": 3, "covenants": ["炎"]},
        ]
        out = decide(snap)
        yan = next(r for r in out["ranking"] if r["covenant"] == "炎")
        # 拜松获得时 +2，精锐矩获得时 +调度中心等级×2 = 6 → 共 8
        self.assertEqual(yan["layers_projected_3r"], 8)


class TestAssistance(unittest.TestCase):
    def test_assistance_adds_to_all_active(self):
        # 助力激活（场上 2 名不同助力干员）：所有已激活盟约每回合 +2，3 回合 +6。
        snap = base_snapshot()
        snap["operators"]["on_field"] = [
            {"name": "野鬃", "tier": 1, "covenants": ["卡西米尔", "助力"]},
            {"name": "安哲拉", "tier": 2, "covenants": ["阿戈尔", "助力"]},
            {"name": "地灵", "tier": 1, "covenants": ["莱塔尼亚", "独行"]},
            {"name": "车尔尼", "tier": 3, "covenants": ["莱塔尼亚", "坚守"]},
            {"name": "卡涅利安", "tier": 3, "covenants": ["莱塔尼亚", "萨尔贡", "迅捷"]},
        ]
        out = decide(snap)
        ley = next(r for r in out["ranking"] if r["covenant"] == "莱塔尼亚")
        # 地灵 6 + 助力 6 = 12
        self.assertEqual(ley["layers_projected_3r"], 12)
        self.assertTrue(any("助力" in r for r in ley["reasons"]))

    def test_assistance_banned_gives_nothing(self):
        snap = base_snapshot()
        snap["minors_banned"] = ["助力"]
        snap["operators"]["on_field"] = [
            {"name": "野鬃", "tier": 1, "covenants": ["卡西米尔", "助力"]},
            {"name": "安哲拉", "tier": 2, "covenants": ["阿戈尔", "助力"]},
            {"name": "地灵", "tier": 1, "covenants": ["莱塔尼亚", "独行"]},
            {"name": "车尔尼", "tier": 3, "covenants": ["莱塔尼亚", "坚守"]},
            {"name": "卡涅利安", "tier": 3, "covenants": ["莱塔尼亚", "萨尔贡", "迅捷"]},
        ]
        out = decide(snap)
        ley = next(r for r in out["ranking"] if r["covenant"] == "莱塔尼亚")
        self.assertEqual(ley["layers_projected_3r"], 6)


class TestCommandLookup(unittest.TestCase):
    def test_chen_by_initiator(self):
        snap = base_snapshot()
        snap["command"] = "陈"
        out = decide(snap)
        cmd = out["command"]
        self.assertTrue(cmd["known"])
        self.assertEqual(cmd["command"], "以己之长")
        self.assertIn("弱点伤害", cmd["effect"])
        self.assertTrue(cmd["effect_verified"])

    def test_chen_by_command_name(self):
        snap = base_snapshot()
        snap["command"] = "以己之长"
        out = decide(snap)
        self.assertTrue(out["command"]["known"])
        self.assertEqual(out["command"]["initiator"], "陈")

    def test_unknown_command_flagged(self):
        snap = base_snapshot()
        snap["command"] = "黑箭"  # 语音识别错字示例
        out = decide(snap)
        self.assertFalse(out["command"]["known"])
        self.assertIn("待确认", out["command"]["note"])

    def test_unverified_strategy_has_no_effect(self):
        # 未核实效果的策略：known 但 effect 为 None，不编效果。
        snap = base_snapshot()
        snap["command"] = "阿米娅"
        out = decide(snap)
        cmd = out["command"]
        self.assertTrue(cmd["known"])
        self.assertIsNone(cmd["effect"])
        self.assertFalse(cmd["effect_verified"])


class TestMinorThresholds(unittest.TestCase):
    def test_swift_threshold_scored(self):
        # 伊比利亚：引星棘刺每回合 +16、深靛 +3，3 回合投影 4+48+9=61，
        # 迅捷已激活（引星棘刺+陨星 2 人），40 层阈值可达 → +25。
        # 伊比利亚无攻击/生命公式收益，分数 = 发动机 2×8 + 阈值 25 = 41。
        snap = base_snapshot()
        snap["majors"]["伊比利亚"] = {"status": "complete", "layers": 4}
        snap["operators"]["on_field"] = [
            {"name": "深靛", "tier": 1, "covenants": ["伊比利亚"]},
            {"name": "蓝毒", "tier": 2, "covenants": ["伊比利亚"]},
            {"name": "引星棘刺", "tier": 6, "covenants": ["伊比利亚", "迅捷"]},
            {"name": "陨星", "tier": 1, "covenants": ["迅捷"]},
        ]
        out = decide(snap)
        ib = next(r for r in out["ranking"] if r["covenant"] == "伊比利亚")
        self.assertEqual(ib["layers_projected_3r"], 61)
        self.assertEqual(ib["score"], 41)
        self.assertTrue(any("迅捷" in r and "40" in r for r in ib["reasons"]))

    def test_threshold_not_reached_not_scored(self):
        # 投影 24 层够不到迅捷 40 层阈值 → 不计分（演示算例莱塔尼亚为 78，见 CHANGELOG [0.4.0]）。
        snap = base_snapshot()
        snap["operators"]["on_field"] = [
            {"name": "地灵", "tier": 1, "covenants": ["莱塔尼亚", "独行"]},
            {"name": "复奏", "tier": 2, "covenants": ["莱塔尼亚", "叙拉古", "奇迹"]},
            {"name": "折光", "tier": 2, "covenants": ["莱塔尼亚"]},
        ]
        out = decide(snap)
        ley = next(r for r in out["ranking"] if r["covenant"] == "莱塔尼亚")
        self.assertEqual(ley["layers_projected_3r"], 24)
        self.assertEqual(ley["score"], 78)


if __name__ == "__main__":
    unittest.main()
