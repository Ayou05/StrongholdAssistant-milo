"""T10 测试：档 B 托管刷角标（离线设计与原型）。

只用标准库 unittest，离线跑。期望值按 hosting.py 的写死口径手算，
不许为通过测试而改期望；门禁状态（T1 实机部分待办）按 STATUS.md
落库记录断言，改状态必须同步改测试与文档。
"""
import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from engine import load_data, load_snapshot  # noqa: E402
from hosting import (WIN_TARGET, gate_status, pick_next_strategy,  # noqa: E402
                     record_win, require_real_run_gate,
                     requires_approval, simulate_campaign,
                     simulate_hosting_run, strategy_context,
                     total_rounds, validate_approval_policy,
                     validate_ledger, validation_scope)

ROOT = Path(__file__).parent.parent
DATA = load_data()
SNAP = load_snapshot(ROOT / "examples" / "snapshot_example.json")
LEDGER = json.loads((ROOT / "examples" / "hosting_ledger_example.json")
                    .read_text(encoding="utf-8"))


def run_for(strategy, result="unknown", final_round=5, mode="speed",
            action=None, level=None):
    return {"mode": mode, "level": level, "strategy": strategy,
            "frames": [{"round": 5, "snapshot": copy.deepcopy(SNAP),
                        "player_action": action or {"kind": "buy",
                                                    "target": "黑键"}}],
            "result": result, "final_round": final_round}


class TestTotalRounds(unittest.TestCase):
    def test_speed_is_9(self):
        self.assertEqual(total_rounds("speed"), 9)
        self.assertEqual(total_rounds("speed", level=20), 9)

    def test_solo_bands(self):
        for level in (1, 4):
            self.assertEqual(total_rounds("solo", level), 14)
        for level in (5, 20):
            self.assertEqual(total_rounds("solo", level), 15)

    def test_solo_level_required_and_bounded(self):
        for bad in (None, 0, 21):
            with self.assertRaises(ValueError, msg=str(bad)):
                total_rounds("solo", bad)

    def test_multi_variants(self):
        self.assertEqual(total_rounds("multi", variant="standard"), 14)
        self.assertEqual(total_rounds("multi", variant="other"), 15)
        with self.assertRaises(ValueError):
            total_rounds("multi", variant="x")
        with self.assertRaises(ValueError):
            total_rounds("roguelike")


class TestValidationScope(unittest.TestCase):
    def test_speed_proves_nothing_else(self):
        scope = validation_scope("speed")
        self.assertEqual(scope["proves"], ["speed_simulation"])
        self.assertIn("solo_protocol", scope["does_not_prove"])
        self.assertIn("high_difficulty_climb", scope["does_not_prove"])

    def test_solo_and_multi(self):
        self.assertEqual(validation_scope("solo")["proves"], ["solo_protocol"])
        self.assertEqual(validation_scope("multi")["proves"], [])


class TestLedger(unittest.TestCase):
    def test_missing_strategies_default_zero(self):
        v = validate_ledger(LEDGER, DATA)
        self.assertEqual(v["wins"]["众志合一"], 6)
        self.assertEqual(v["wins"]["坚不可摧"], 5)
        self.assertEqual(v["wins"]["加急调派"], 0)
        self.assertEqual(v["source"], "manual")

    def test_unknown_command_non_int_over_six_and_source_raise(self):
        for bad in ({"wins": {"不存在的策略": 0}},
                    {"wins": {"众志合一": 7}},
                    {"wins": {"众志合一": 1.5}},
                    {"wins": {"众志合一": True}},
                    {"wins": {}, "source": "game"}):
            with self.assertRaises(ValueError, msg=str(bad)):
                validate_ledger(bad, DATA)


class TestPickNext(unittest.TestCase):
    def test_example_picks_closest_to_done(self):
        # 坚不可摧 5 胜最接近刷满，先刷它；众志合一已满 6 胜不选。
        nxt = pick_next_strategy(LEDGER, DATA)
        self.assertFalse(nxt["done"])
        self.assertEqual(nxt["command"], "坚不可摧")
        self.assertEqual(nxt["wins"], 5)
        self.assertEqual(nxt["wins_to_go"], 1)
        self.assertEqual(nxt["remaining_strategies"], 60)

    def test_most_wins_first_not_least(self):
        nxt = pick_next_strategy({"wins": {"众志合一": 3, "坚不可摧": 0}}, DATA)
        self.assertEqual(nxt["command"], "众志合一")

    def test_all_done(self):
        full = {"wins": {s["command"]: 6 for s in
                         __import__("hosting").strategy_list(DATA)}}
        nxt = pick_next_strategy(full, DATA)
        self.assertTrue(nxt["done"])
        self.assertIsNone(nxt["command"])
        self.assertEqual(nxt["remaining_strategies"], 0)


class TestApproval(unittest.TestCase):
    def test_defaults_ask_for_sell_and_retreat(self):
        p = validate_approval_policy(None)
        self.assertEqual(p, {"sell": "ask", "retreat": "ask"})
        self.assertTrue(requires_approval("sell"))
        self.assertTrue(requires_approval("retreat"))
        self.assertFalse(requires_approval("buy"))
        self.assertFalse(requires_approval("refresh"))
        self.assertFalse(requires_approval("upgrade"))
        self.assertFalse(requires_approval("hold"))

    def test_auto_only_when_explicit(self):
        p = validate_approval_policy({"sell": "auto", "retreat": "auto"})
        self.assertFalse(requires_approval("sell", p))
        self.assertFalse(requires_approval("retreat", p))

    def test_invalid_policy_and_kind_raise(self):
        with self.assertRaises(ValueError):
            validate_approval_policy({"sell": "sometimes"})
        with self.assertRaises(ValueError):
            requires_approval("teleport")


class TestGate(unittest.TestCase):
    def test_real_execution_blocked_by_t1(self):
        gate = gate_status()
        self.assertFalse(gate["real_execution_allowed"])
        self.assertTrue(gate["offline_simulation_allowed"])
        self.assertEqual(len(gate["blockers"]), 1)
        self.assertIn("T1", gate["blockers"][0])
        t1 = next(i for i in gate["items"] if i["task"] == "T1")
        self.assertEqual(t1["status"], "partial")
        for task in ("T2", "T3", "T4", "T5", "T6"):
            item = next(i for i in gate["items"] if i["task"] == task)
            self.assertEqual(item["status"], "passed")

    def test_require_gate_raises(self):
        with self.assertRaises(RuntimeError):
            require_real_run_gate()


class TestStrategyContext(unittest.TestCase):
    def test_unset_when_snapshot_has_no_command(self):
        ctx = strategy_context(SNAP, "加急调派", DATA)
        self.assertEqual(ctx["match"], "unset")
        self.assertEqual(ctx["initiator"], "大帝")
        self.assertEqual(ctx["initial_hp"], 26)
        self.assertFalse(ctx["effect_verified"])
        self.assertIsNone(ctx["effect"])

    def test_match_and_mismatch(self):
        snap = copy.deepcopy(SNAP)
        snap["command"] = "加急调派"
        self.assertEqual(strategy_context(snap, "加急调派", DATA)["match"], "match")
        snap["command"] = "众志合一"
        self.assertEqual(strategy_context(snap, "加急调派", DATA)["match"], "mismatch")

    def test_verified_effect_still_not_scored(self):
        ctx = strategy_context(SNAP, "以己之长", DATA)
        self.assertTrue(ctx["effect_verified"])
        self.assertIn("不把它计入盟约分数", ctx["scoring_note"])

    def test_unknown_strategy_raises(self):
        with self.assertRaises(ValueError):
            strategy_context(SNAP, "不存在的策略", DATA)


class TestSimulateRun(unittest.TestCase):
    def test_example_run_unknown_counts_no_win(self):
        sim = simulate_hosting_run(
            run_for("加急调派"), LEDGER, None, DATA)
        self.assertEqual(sim["mode"], "speed")
        self.assertEqual(sim["total_rounds"], 9)
        self.assertEqual(sim["result"], "unknown")
        self.assertEqual(sim["wins_before"], 0)
        self.assertEqual(sim["wins_after"], 0)
        self.assertFalse(sim["wins_counted"])
        self.assertIsNone(sim["paused_for_approval"])
        self.assertTrue(sim["steps"][0]["executed"])
        self.assertEqual(sim["steps"][0]["engine_recommendation"]["target"], "黑键")

    def test_clear_counts_one_win_only_at_full_rounds(self):
        sim = simulate_hosting_run(
            run_for("坚不可摧", result="clear", final_round=9),
            LEDGER, None, DATA)
        self.assertEqual(sim["wins_before"], 5)
        self.assertEqual(sim["wins_after"], 6)
        self.assertTrue(sim["wins_counted"])
        with self.assertRaises(ValueError):
            simulate_hosting_run(
                run_for("坚不可摧", result="clear", final_round=8),
                LEDGER, None, DATA)

    def test_sell_pauses_by_default_and_executes_when_auto(self):
        sell = {"kind": "sell", "target": "地灵"}
        sim = simulate_hosting_run(
            run_for("坚不可摧", action=sell), LEDGER, None, DATA)
        self.assertFalse(sim["steps"][0]["executed"])
        self.assertEqual(sim["paused_for_approval"]["kind"], "sell")
        sim2 = simulate_hosting_run(
            run_for("坚不可摧", action=sell), LEDGER,
            {"sell": "auto", "retreat": "ask"}, DATA)
        self.assertTrue(sim2["steps"][0]["executed"])
        self.assertIsNone(sim2["paused_for_approval"])

    def test_multi_refused_and_frame_round_bounded(self):
        with self.assertRaises(ValueError):
            simulate_hosting_run(run_for("加急调派", mode="multi"),
                                 LEDGER, None, DATA)
        bad = run_for("加急调派")
        bad["frames"][0]["round"] = 10
        with self.assertRaises(ValueError):
            simulate_hosting_run(bad, LEDGER, None, DATA)


class TestRecordWin(unittest.TestCase):
    def test_increments_and_caps_at_six(self):
        ledger = record_win(LEDGER, "坚不可摧", DATA)
        self.assertEqual(ledger["wins"]["坚不可摧"], 6)
        with self.assertRaises(ValueError):
            record_win(ledger, "坚不可摧", DATA)


class TestCampaign(unittest.TestCase):
    def test_fail_then_clear_finishes_strategy(self):
        runs = [run_for("坚不可摧", result="fail", final_round=9),
                run_for("坚不可摧", result="clear", final_round=9)]
        camp = simulate_campaign(LEDGER, runs, None, data=DATA)
        self.assertFalse(camp["done"])
        self.assertFalse(camp["blocked"])
        self.assertEqual(camp["ledger"]["wins"]["坚不可摧"], 6)
        # 满 6 胜后换下一条：最接近刷满的未满策略是 0 胜的加急调派
        # （众志合一也已满 6 胜）。
        self.assertEqual(camp["next_strategy"]["command"], "加急调派")

    def test_repeated_failure_blocks(self):
        camp = simulate_campaign(
            LEDGER, [run_for("坚不可摧", result="fail", final_round=9)],
            None, max_runs_per_strategy=1, data=DATA)
        self.assertTrue(camp["blocked"])
        self.assertEqual(camp["blocked_strategy"], "坚不可摧")
        self.assertEqual(camp["ledger"]["wins"]["坚不可摧"], 5)

    def test_mismatched_run_strategy_raises(self):
        with self.assertRaises(ValueError):
            simulate_campaign(LEDGER, [run_for("加急调派")], None, data=DATA)


if __name__ == "__main__":
    unittest.main()
