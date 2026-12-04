"""引擎原型测试：只用标准库 unittest，离线跑。"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from engine import covenant_benefit, decide, load_data, load_snapshot  # noqa: E402

ROOT = Path(__file__).parent.parent


def base_snapshot(**over):
    snap = {
        "schema_version": "0.1.0", "captured_at": "2026-12-04T00:00:00+08:00",
        "round": 5, "funds": 5, "shop_level": 3,
        "majors": {c: {"status": "complete", "layers": 0} for c in
                   ["炎", "萨尔贡", "维多利亚", "谢拉格", "阿戈尔",
                    "叙拉古", "卡西米尔", "乌萨斯", "伊比利亚", "莱塔尼亚"]},
        "minors_banned": [],
        "operators": {"on_field": [], "bench": [], "shop": []},
    }
    snap.update(over)
    return snap


class TestFormulas(unittest.TestCase):
    def test_leytania_formula(self):
        # PRTS：莱塔尼亚攻击力+(30+1*层数)%。30 层应为 60%。
        data = load_data()
        self.assertEqual(covenant_benefit("莱塔尼亚", 30, data)["attack_pct"], 60)
        self.assertEqual(covenant_benefit("莱塔尼亚", 0, data)["attack_pct"], 30)

    def test_yan_formula(self):
        # PRTS：炎攻击力+(23+0.9*层数)%。10 层应为 32%。
        data = load_data()
        self.assertEqual(covenant_benefit("炎", 10, data)["attack_pct"], 32)

    def test_banned_is_dead(self):
        snap = base_snapshot()
        snap["majors"]["炎"] = {"status": "banned", "layers": 0}
        snap["operators"]["on_field"] = [
            {"name": "拜松", "tier": 1, "covenants": ["炎"]},
            {"name": "矩", "tier": 2, "covenants": ["炎"]},
            {"name": "夕", "tier": 6, "covenants": ["炎"]},
        ]
        out = decide(snap)
        yan = next(r for r in out["ranking"] if r["covenant"] == "炎")
        self.assertEqual(yan["verdict"], "别碰")
        self.assertEqual(yan["score"], 0)

    def test_not_enough_members_is_dead(self):
        # 只有 1 名莱塔尼亚人，场上+板凳+商店都凑不够 3 人 → 别碰。
        snap = base_snapshot()
        snap["operators"]["on_field"] = [{"name": "地灵", "tier": 1, "covenants": ["莱塔尼亚"]}]
        out = decide(snap)
        ley = next(r for r in out["ranking"] if r["covenant"] == "莱塔尼亚")
        self.assertEqual(ley["verdict"], "别碰")

    def test_bench_only_stacker_does_not_count(self):
        # 折光在板凳上：PRTS 未写整备区生效，须上场 → 产层为 0。
        # 场上 3 名莱塔尼亚人已激活，但无在场叠层发动机，置信度应被下调。
        snap = base_snapshot()
        snap["operators"]["on_field"] = [
            {"name": "地灵", "tier": 1, "covenants": ["莱塔尼亚"]},
            {"name": "车尔尼", "tier": 3, "covenants": ["莱塔尼亚"]},
            {"name": "卡涅利安", "tier": 3, "covenants": ["莱塔尼亚"]},
        ]
        snap["operators"]["bench"] = [{"name": "折光", "tier": 2, "covenants": ["莱塔尼亚"]}]
        out = decide(snap)
        ley = next(r for r in out["ranking"] if r["covenant"] == "莱塔尼亚")
        self.assertEqual(ley["layers_projected_3r"], 6)  # 地灵每回合+2，3 回合 +6
        # 板凳折光每回合 +3 若被误算，投影会是 15；正确应为 6。
        self.assertNotIn("折光", " ".join(ley["reasons"]))

    def test_bench_allowed_stacker_counts(self):
        # 复奏在板凳上：PRTS 明写整备区生效，每回合 +2，3 回合 +6。
        snap = base_snapshot()
        snap["operators"]["on_field"] = [
            {"name": "地灵", "tier": 1, "covenants": ["莱塔尼亚"]},
            {"name": "车尔尼", "tier": 3, "covenants": ["莱塔尼亚"]},
            {"name": "卡涅利安", "tier": 3, "covenants": ["莱塔尼亚"]},
        ]
        snap["operators"]["bench"] = [{"name": "复奏", "tier": 2, "covenants": ["莱塔尼亚", "叙拉古"]}]
        out = decide(snap)
        ley = next(r for r in out["ranking"] if r["covenant"] == "莱塔尼亚")
        self.assertEqual(ley["layers_projected_3r"], 15)  # 地灵 6 + 复奏 9

    def test_example_snapshot_prefers_leytania(self):
        # 用户 2026-11-29 演示算例：应主打莱塔尼亚，叙拉古只当挂件。
        snap = load_snapshot(ROOT / "examples" / "snapshot_example.json")
        out = decide(snap)
        top = out["ranking"][0]
        self.assertEqual(top["covenant"], "莱塔尼亚")
        self.assertEqual(top["verdict"], "值得打")
        self.assertIn("莱塔尼亚", out["next_action"]["action"])

    def test_deterministic(self):
        snap = load_snapshot(ROOT / "examples" / "snapshot_example.json")
        self.assertEqual(json.dumps(decide(snap), sort_keys=True),
                         json.dumps(decide(snap), sort_keys=True))


if __name__ == "__main__":
    unittest.main()
