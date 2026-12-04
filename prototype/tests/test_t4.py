"""T4 测试：抓人顺序 / 升本 / 摆位 / 穷举 / 难度建模 / 录像测试集。

只用标准库 unittest，离线跑。期望值全部按 PRTS 公式或超几何分布
手算过，不许为通过测试而改期望。
"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from difficulty import (anti_air_gap, difficulty_curve, early_air_risk,  # noqa: E402
                        synthesis_vs_upgrade)
from engine import covenant_benefit, decide, load_data  # noqa: E402
from exhaustive import search  # noqa: E402
from pick_order import (best_of_three, greedy_sequence, marginal_gain,  # noqa: E402
                        rank_shop, simulate_buy)
from placement import best_placement, placement_needs  # noqa: E402
from pool import (build_pool, cumulative_probability, in_pool,  # noqa: E402
                  prob_any_member, prob_at_least_one, prob_specific)
from upgrade import refresh_expected_gain, upgrade_options  # noqa: E402

ROOT = Path(__file__).parent.parent
DATA = load_data()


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


def op(name, tier, covs, elite=False, **kw):
    d = {"name": name, "tier": tier, "covenants": covs, "elite": elite}
    d.update(kw)
    return d


class TestPool(unittest.TestCase):
    def test_hypergeometric_known_values(self):
        # 10 张池 1 张目标，抽 1 张：0.1；抽 4 张：0.4（超几何精确值）。
        self.assertEqual(prob_at_least_one(10, 1, 1), 0.1)
        self.assertEqual(prob_at_least_one(10, 1, 4), 0.4)
        self.assertEqual(prob_at_least_one(10, 0, 4), 0.0)
        self.assertEqual(prob_at_least_one(10, 1, 10), 1.0)

    def test_cumulative(self):
        # 每刷 0.5 命中，两次累计 0.75。
        self.assertEqual(cumulative_probability(0.5, 2), 0.75)

    def test_ban_filter(self):
        snap = base_snapshot()
        snap["majors"]["炎"] = {"status": "banned", "layers": 0}
        ok, _ = in_pool("拜松", snap, DATA)
        self.assertFalse(ok)  # 拜松核心只有炎，全禁即离池
        ok, _ = in_pool("地灵", snap, DATA)
        self.assertTrue(ok)   # 地灵核心莱塔尼亚未禁
        snap["minors_banned"] = ["助力"]
        ok, _ = in_pool("夏栎", snap, DATA)
        self.assertFalse(ok)  # 夏栎无核心盟约，全部非核心（助力）被禁即离池

    def test_build_pool_excludes_owned(self):
        snap = base_snapshot()
        snap["operators"]["on_field"] = [op("地灵", 1, ["莱塔尼亚", "独行"])]
        pool = build_pool(snap, DATA)
        self.assertNotIn("地灵", pool["pool"])  # 默认每名 1 份，已拿走即无剩余
        self.assertEqual(pool["basis"], "assumption")

    def test_prob_specific_uses_pool(self):
        snap = base_snapshot()
        pool = build_pool(snap, DATA)["pool"]
        self.assertGreater(prob_specific(pool, "黑键", 5), 0)
        self.assertEqual(prob_specific(pool, "不存在的干员", 5), 0.0)


class TestBenefitExtensions(unittest.TestCase):
    def test_iberia_dot(self):
        # 伊比利亚：每秒 (11+0.06*层数)% 攻击力，至多 10 次叠加。
        # 10 层：每叠 11.6%，10 叠共 116%。
        b = covenant_benefit("伊比利亚", 10, DATA)
        self.assertEqual(b["dot_pct_per_stack"], 11.6)
        self.assertEqual(b["dot_dps_pct_at_10_stacks"], 116.0)

    def test_casimir_cap(self):
        # 卡西米尔：每次部署攻击力 +20%，至多 +(50+1*层数)%。
        self.assertEqual(covenant_benefit("卡西米尔", 10, DATA)["attack_pct_cap"], 60)

    def test_sargon_aspd_on_skill(self):
        # 萨尔贡：开技能全体攻速 +12。
        self.assertEqual(covenant_benefit("萨尔贡", 0, DATA)["aspd_on_skill"], 12)


class TestPickOrder(unittest.TestCase):
    def test_same_tier_different_gain(self):
        # 同价同阶两卡必须算出不同推荐：风絮（炎叠层人）> 乌有（0 收益）。
        snap = base_snapshot(round=2, funds=4, shop_level=1)
        snap["operators"]["on_field"] = [
            op("拜松", 1, ["炎", "坚守"]), op("矩", 2, ["炎"])]
        snap["operators"]["shop"] = [
            op("风絮", 3, ["炎"]), op("乌有", 3, ["炎"])]
        ranked = rank_shop(snap, DATA)
        self.assertEqual(ranked[0]["name"], "风絮")
        self.assertGreater(ranked[0]["gain"], 0)
        self.assertEqual(ranked[1]["gain"], 0.0)

    def test_gain_not_layers(self):
        # 收益增量按 decide() 分数变化算：买黑键让莱塔尼亚投影层数与
        # 收益同时涨，gain 为正且等于前后分数差（演示算例）。
        snap = json.loads((ROOT / "examples" / "snapshot_example.json").read_text(encoding="utf-8"))
        mg = marginal_gain(snap, DATA, snap["operators"]["shop"][0])
        self.assertEqual(mg["name"], "黑键")
        self.assertEqual(mg["gain"], 11.0)
        self.assertEqual(mg["price_basis"], "template")

    def test_distinct_member_count(self):
        # T4 修：两张同名凛御银灰只算 1 名不同干员（PRTS 激活要不同名）。
        snap = base_snapshot(round=8, funds=6, shop_level=5)
        snap["operators"]["on_field"] = [
            op("凛御银灰", 5, ["谢拉格", "灵巧", "投资人"]),
            op("凛御银灰", 5, ["谢拉格", "灵巧", "投资人"])]
        out = decide(snap, DATA)
        xie = next(r for r in out["ranking"] if r["covenant"] == "谢拉格")
        self.assertEqual(xie["members_on_field"], 1)

    def test_third_copy_promotion(self):
        # 第三张同名触发晋升精锐，simulate_buy 标 promotion=True。
        snap = base_snapshot(round=8, funds=6, shop_level=5)
        snap["operators"]["on_field"] = [
            op("凛御银灰", 5, ["谢拉格", "灵巧", "投资人"]),
            op("凛御银灰", 5, ["谢拉格", "灵巧", "投资人"])]
        snap["operators"]["shop"] = [
            op("凛御银灰", 5, ["谢拉格", "灵巧", "投资人"])]
        mg = marginal_gain(snap, DATA, snap["operators"]["shop"][0])
        self.assertTrue(mg["promotion"])
        self.assertIn("promotion_reward", mg)
        self.assertEqual(mg["promotion_reward"]["basis"], "estimate")

    def test_greedy_reranks_each_pick(self):
        # 演示算例：贪心第一步拿黑键（+11 分），花 3 资金剩 2，
        # 第二步无正收益牌即停；每步排名都记录在 steps 里。
        snap = json.loads((ROOT / "examples" / "snapshot_example.json").read_text(encoding="utf-8"))
        seq = greedy_sequence(snap, DATA)
        picks = [s["pick"] for s in seq["steps"] if "pick" in s]
        self.assertEqual(picks, ["黑键"])
        self.assertEqual(seq["total_spent"], 3)
        self.assertEqual(seq["final_funds"], 2)
        self.assertTrue(all("ranked_this_step" in s for s in seq["steps"] if "pick" in s))


class TestUpgrade(unittest.TestCase):
    def test_earliest_round_template_basis(self):
        opts = upgrade_options(base_snapshot(), DATA)
        self.assertIsNotNone(opts["options"][0]["earliest_round"])
        self.assertEqual(opts["options"][0]["cost_basis"], "template")
        self.assertIn("recommendation", opts)
        self.assertIn("清零", opts["premise"])

    def test_free_refresh_first(self):
        # 免费刷新 2 次：刷新选项成本为 0。
        snap = base_snapshot(free_refreshes=2)
        snap["operators"]["shop"] = [op("风絮", 3, ["炎"])]
        snap["operators"]["on_field"] = [
            op("拜松", 1, ["炎", "坚守"]), op("矩", 2, ["炎"])]
        opts = upgrade_options(snap, DATA)
        refresh = next(o for o in opts["options"] if o["action"] == "刷新")
        self.assertEqual(refresh["cost"], 0)
        self.assertEqual(refresh["free_refreshes_left"], 2)

    def test_refresh_expected_gain_zero_when_no_useful(self):
        # 商店无正收益牌：刷新期望收益为 0。
        snap = base_snapshot()
        snap["operators"]["shop"] = [op("乌有", 3, ["炎"])]
        self.assertEqual(refresh_expected_gain(snap, DATA)["expected_gain"], 0.0)


class TestPlacement(unittest.TestCase):
    def slots(self, coverage):
        return [{"position": i, "range_coverage": coverage[i],
                 "adjacent_friendly": 2, "has_front_neighbor": True,
                 "has_back_neighbor": True, "air_lane": False,
                 "ground_lane": True, "chain_index": i}
                for i in range(8)]

    def test_kill_range_prefers_dense_slot(self):
        # 地灵（击倒触发，每回合 +2）与黑键（每回合 +1）：
        # 最优是地灵占 0.9 密度位、黑键占 0.1 位（19 分），
        # 次优是两者对调（11 分），换位损失 8 分。
        snap = base_snapshot()
        snap["operators"]["on_field"] = [
            op("地灵", 1, ["莱塔尼亚", "独行"]),
            op("黑键", 4, ["莱塔尼亚", "精准"])]
        slots = self.slots([0.9, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1])
        out = best_placement(snap, DATA, slots)
        self.assertEqual(out["best"]["placement"][0], "地灵")
        self.assertEqual(out["best"]["score"], 19.0)
        self.assertEqual(out["swap_loss"], 8.0)
        self.assertEqual(out["enumerated"], 8 * 7)

    def test_front_condition_unmet_feeds_back(self):
        # 只有渡桥一人：身前一格无友军，条件摆不出来，回喂拿法降分。
        snap = base_snapshot()
        snap["operators"]["on_field"] = [op("渡桥", 2, ["伊比利亚"])]
        out = best_placement(snap, DATA, self.slots([0.5] * 8))
        self.assertTrue(any(u["condition"] == "身前一格"
                            for u in out["best"]["unmet"]))
        self.assertTrue(any("降分" in f["pick_feedback"]
                            for f in out["pick_feedback"]))

    def test_devour_chain(self):
        # 两名阿戈尔：最优摆法里有人被吞噬（吞噬链整链模拟）。
        snap = base_snapshot()
        snap["operators"]["on_field"] = [
            op("幽灵鲨", 1, ["阿戈尔", "不屈"]),
            op("斯卡蒂", 3, ["阿戈尔", "突袭"])]
        out = best_placement(snap, DATA, self.slots([0.5] * 8))
        self.assertTrue(out["best"]["eaten_by_devour"])
        self.assertGreater(out["best"]["score"], 0)

    def test_air_unknown_not_penalized(self):
        # 没带 can_hit_air 标记：不对空做惩罚（unknown 不判）。
        snap = base_snapshot()
        snap["operators"]["on_field"] = [op("地灵", 1, ["莱塔尼亚", "独行"])]
        slots = self.slots([0.5] * 8)
        slots[0]["air_lane"] = True
        out = best_placement(snap, DATA, slots)
        self.assertFalse(any(u["condition"] == "对空"
                             for u in out["best"]["unmet"]))


class TestExhaustive(unittest.TestCase):
    def test_best_sequence_buys_black_key(self):
        snap = json.loads((ROOT / "examples" / "snapshot_example.json").read_text(encoding="utf-8"))
        res = search(snap, DATA)
        self.assertEqual(res["best"]["sequence"][0]["kind"], "buy")
        self.assertEqual(res["best"]["sequence"][0]["name"], "黑键")
        self.assertGreaterEqual(res["gain_diff_best_vs_second"], 0)

    def test_deterministic(self):
        snap = json.loads((ROOT / "examples" / "snapshot_example.json").read_text(encoding="utf-8"))
        self.assertEqual(search(snap, DATA), search(snap, DATA))

    def test_unmodeled_listed(self):
        snap = base_snapshot()
        res = search(snap, DATA)
        self.assertTrue(any("冻结" in u for u in res["unmodeled_branches"]))
        self.assertGreater(res["nodes_explored"], 0)


class TestDifficulty(unittest.TestCase):
    def test_early_air(self):
        self.assertEqual(early_air_risk(14, 1)["air_threat"], "high")
        self.assertEqual(early_air_risk(15, 2)["air_threat"], "high")
        self.assertEqual(early_air_risk(9, 1)["air_threat"], "low")
        self.assertEqual(early_air_risk(12, 1)["air_threat"], "unknown")
        self.assertEqual(early_air_risk(14, 1)["basis"],
                         "user_observation_unverified")

    def test_anti_air_gap_unknown_without_flags(self):
        snap = base_snapshot()
        snap["operators"]["on_field"] = [op("地灵", 1, ["莱塔尼亚", "独行"])]
        self.assertEqual(anti_air_gap(snap, DATA)["status"], "unknown")

    def test_anti_air_gap_ok_when_flagged(self):
        snap = base_snapshot()
        snap["operators"]["on_field"] = [
            op("地灵", 1, ["莱塔尼亚", "独行"], can_hit_air=True)]
        self.assertEqual(anti_air_gap(snap, DATA)["status"], "ok")

    def test_synthesis_unverified(self):
        snap = base_snapshot(round=8, funds=6, shop_level=5)
        out = synthesis_vs_upgrade(snap, DATA)
        self.assertEqual(out["verdict"], "unverified")
        self.assertEqual(out["synthesis_reward"]["rule_source"][:4], "PRTS")
        self.assertIn("15%", out["verdict_note"])

    def test_difficulty_curve_labels_claim(self):
        curve = difficulty_curve(14)
        self.assertEqual(curve["hard_to_draw_high_tier"]["status"], "unverified")


class TestReplayCases(unittest.TestCase):
    def test_all_five_cases(self):
        cases = json.loads((ROOT / "replay_cases.json").read_text(encoding="utf-8"))
        self.assertEqual(len(cases), 5)
        for case in cases:
            snap = case["snapshot"]
            out = decide(snap, DATA)
            exp = case["expected"]
            with self.subTest(case=case["id"]):
                if "top_covenant" in exp:
                    self.assertEqual(out["ranking"][0]["covenant"], exp["top_covenant"])
                if "verdict" in exp:
                    self.assertEqual(out["ranking"][0]["verdict"], exp["verdict"])
                if "next_action_contains" in exp:
                    self.assertIn(exp["next_action_contains"],
                                  out["next_action"]["action"])
                if "covenant" in exp:
                    row = next(r for r in out["ranking"]
                               if r["covenant"] == exp["covenant"])
                    self.assertEqual(row["verdict"], exp["verdict"])
                if "early_air_risk" in exp:
                    self.assertEqual(
                        early_air_risk(snap["difficulty_level"], snap["round"])["air_threat"],
                        exp["early_air_risk"])
                if "anti_air_gap" in exp:
                    self.assertEqual(anti_air_gap(snap, DATA)["status"],
                                     exp["anti_air_gap"])
                if "third_copy_promotion" in exp:
                    mg = marginal_gain(snap, DATA, snap["operators"]["shop"][0])
                    self.assertTrue(mg["promotion"])
                if "synthesis_verdict" in exp:
                    self.assertEqual(
                        synthesis_vs_upgrade(snap, DATA)["verdict"],
                        exp["synthesis_verdict"])


if __name__ == "__main__":
    unittest.main()
