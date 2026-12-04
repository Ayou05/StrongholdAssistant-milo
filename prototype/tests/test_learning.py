"""T5 学习层最小闭环的测试：四档裁决 + 结论区硬门。

只测裁决逻辑，不联网；3 篇真实攻略见 learning/guides.json。
"""

import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from learning import (  # noqa: E402
    conclusions_zone,
    displayable_guides,
    load_guides,
    verify_guide,
)
from engine import load_data  # noqa: E402

HERE = Path(__file__).resolve().parent.parent
GUIDES_PATH = HERE / "learning" / "guides.json"


def _snapshot(majors_banned=(), on_field=(), shop=(), command=None):
    majors = {c: {"status": "banned" if c in majors_banned else "complete",
                   "layers": 0}
              for c in ("炎", "萨尔贡", "维多利亚", "谢拉格", "阿戈尔",
                        "叙拉古", "卡西米尔", "乌萨斯", "伊比利亚", "莱塔尼亚")}
    snap = {"schema_version": "0.1.0", "round": 5, "funds": 5, "shop_level": 3,
            "majors": majors, "minors_banned": [],
            "operators": {"on_field": list(on_field), "bench": [],
                          "shop": list(shop)}}
    if command:
        snap["command"] = command
    return snap


def _op(name, tier, covenants):
    return {"name": name, "tier": tier, "covenants": covenants, "elite": False}


def _guide(**overrides):
    g = {"id": "L-T", "title": "测试攻略",
         "source": {"platform": "测试", "author": "测试", "url": "",
                    "published": "", "retrieved": "2026-12-04", "note": ""},
         "claim": {"main_covenant": "莱塔尼亚",
                   "core_operators": ["地灵", "复奏", "折光"],
                   "command": None, "loop": "测试循环"},
         "snapshot": _snapshot(
             on_field=[_op("地灵", 1, ["莱塔尼亚", "独行"]),
                       _op("复奏", 2, ["莱塔尼亚", "叙拉古", "奇迹"]),
                       _op("折光", 2, ["莱塔尼亚", "精准"])],
             shop=[_op("黑键", 4, ["莱塔尼亚", "精准"])]),
         }
    g["claim"].update(overrides.pop("claim", {}))
    g.update(overrides)
    return g


class TestGuidesFile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load_data()
        cls.guides = load_guides(GUIDES_PATH)

    def test_three_guides_with_sources(self):
        self.assertEqual(len(self.guides), 3)
        for g in self.guides:
            self.assertTrue(g["source"]["url"].startswith("http"))
            self.assertTrue(g["source"]["platform"])
            self.assertIn("snapshot", g)
            self.assertIn("main_covenant", g["claim"])

    def test_lg1_verified_with_corrections(self):
        v = verify_guide(self.guides[0], self.data)
        self.assertEqual(v["verdict"], "verified_with_corrections")
        self.assertTrue(v["displayable"])
        self.assertEqual(v["evidence"]["engine_top"], "谢拉格")
        self.assertEqual(v["evidence"]["main_verdict"], "勉强能打")
        joined = "\n".join(v["corrections"])
        self.assertIn("承曦格雷伊", joined)  # 格雷伊按 PRTS 正式名纠正
        self.assertIn("复奏", joined)        # 推荐策略效果未核实
        self.assertIn("未激活", joined)      # 场上本家只有 2/3 人
        self.assertIn("灵巧", joined)        # 40 层主张未验证
        self.assertTrue(any("纸上谈兵" in f for f in v["flags"]))

    def test_lg2_verified(self):
        v = verify_guide(self.guides[1], self.data)
        self.assertEqual(v["verdict"], "verified")
        self.assertTrue(v["displayable"])
        self.assertEqual(v["evidence"]["engine_top"], "叙拉古")
        self.assertEqual(v["evidence"]["main_confidence"], 1.0)
        self.assertEqual(v["corrections"], [])
        self.assertTrue(v["evidence"]["command"]["effect_verified"])  # 裁度已核实

    def test_lg3_needs_human_review_long_horizon(self):
        v = verify_guide(self.guides[2], self.data)
        self.assertEqual(v["verdict"], "needs_human_review")
        self.assertFalse(v["displayable"])
        # 开局部分算对了（莱塔尼亚 78 分值得打），但标题主张算不了。
        self.assertEqual(v["evidence"]["engine_top"], "莱塔尼亚")
        self.assertEqual(v["evidence"]["main_verdict"], "值得打")
        self.assertTrue(any("300" in f for f in v["flags"]))

    def test_displayable_two_of_three(self):
        from learning import verify_all
        verdicts = verify_all(self.guides, self.data)
        self.assertEqual(len(displayable_guides(verdicts)), 2)


class TestVerdictRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load_data()

    def test_rejected_when_main_banned(self):
        g = _guide(claim={"main_covenant": "炎"})
        g["snapshot"] = _snapshot(majors_banned=("炎",))
        v = verify_guide(g, self.data)
        self.assertEqual(v["verdict"], "rejected")
        self.assertFalse(v["displayable"])

    def test_rejected_when_main_scores_zero(self):
        # 主打谢拉格，但场上/商店一张本家都没有：引擎得 0 分判别碰。
        g = _guide(claim={"main_covenant": "谢拉格",
                          "core_operators": ["角峰"]})
        g["snapshot"] = _snapshot()
        v = verify_guide(g, self.data)
        self.assertEqual(v["verdict"], "rejected")

    def test_verified_clean_guide(self):
        v = verify_guide(_guide(), self.data)
        self.assertEqual(v["verdict"], "verified")
        self.assertEqual(v["evidence"]["engine_top"], "莱塔尼亚")

    def test_unknown_core_operator_is_correction_not_rejection(self):
        g = _guide(claim={"core_operators": ["地灵", "不存在的干员"]})
        v = verify_guide(g, self.data)
        self.assertEqual(v["verdict"], "verified_with_corrections")
        self.assertTrue(any("不存在的干员" in c for c in v["corrections"]))

    def test_unverified_command_is_correction(self):
        # 复奏策略效果未核实：主张本身算对，但须标明指令效果未计入。
        g = _guide(claim={"command": "复奏"})
        v = verify_guide(g, self.data)
        self.assertEqual(v["verdict"], "verified_with_corrections")
        self.assertTrue(any("复奏" in c and "未核实" in c
                            for c in v["corrections"]))


class TestConclusionsGate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load_data()
        from learning import verify_all
        cls.verdicts = verify_all(load_guides(GUIDES_PATH), cls.data)

    def test_gate_refuses_unverified(self):
        # 三篇里有一篇待人工判断：整批进结论区必须被拒绝，不能只挑好的混进去。
        with self.assertRaises(ValueError) as ctx:
            conclusions_zone(self.verdicts)
        self.assertIn("L-G3", str(ctx.exception))
        self.assertIn("needs_human_review", str(ctx.exception))

    def test_gate_accepts_displayable_only(self):
        zone = conclusions_zone(displayable_guides(self.verdicts))
        self.assertEqual([e["guide_id"] for e in zone["entries"]],
                         ["L-G1", "L-G2"])
        # 展示条目带出处与演算依据，修正清单一起展示。
        lg1 = zone["entries"][0]
        self.assertTrue(lg1["source"]["url"])
        self.assertEqual(lg1["engine"]["top"], "谢拉格")
        self.assertTrue(lg1["corrections"])
        self.assertTrue(any("纸上谈兵" in f for f in lg1["flags"]))

    def test_verdicts_file_matches_recomputation(self):
        stored = json.loads(
            (HERE / "learning" / "verdicts.json").read_text(encoding="utf-8"))
        self.assertEqual(
            [(v["guide_id"], v["verdict"]) for v in stored],
            [(v["guide_id"], v["verdict"]) for v in self.verdicts])


if __name__ == "__main__":
    unittest.main()
