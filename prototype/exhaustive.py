"""最优解穷举（T4）：同一快照下枚举合法动作序列（买 / 卖 / 刷新 / 升本），
按 PRTS 公式算预期收益，输出最优解与次优解的收益差。

口径：
- 动作只在当前回合内枚举（深度最多 3 步），分支按固定顺序展开，
  平局按动作序列字典序裁决——同一快照反复算，结果完全相同。
- 终局价值 = decide() 前两名大盟约分数之和（只看第一名会丢掉
  “主目标 + 备选并行”的价值；阈值够不到不计分、发动机全灭判死
  由 decide() 本身保证）。
- 刷新分支无法枚举新商店：按 pool 模型算期望收益，单独标
  expected，不冒充精确值；算不动的分支列在 unmodeled 里。
- 卖卡只枚举整备区（场上卖卡会直接丢战力，本轮不枚举，
  如需卖场上卡凑升本，见 upgrade_options 的 sells_needed）。
- 冻结（freeze）不改变本回合状态，只影响下回合商店保留，
  本轮穷举不展开，记在 unmodeled 里。

离线、零依赖、零大模型调用。
"""
from __future__ import annotations

import copy

from economy import buy_price as _buy_price, refresh_cost, sellback, upgrade_cost
from engine import decide, load_data
from pick_order import marginal_gain, simulate_buy
from pool import build_pool, prob_any_member, shop_slots
from upgrade import refresh_expected_gain

MAX_DEPTH = 3


def _state_value(snapshot: dict, data: dict) -> float:
    out = decide(snapshot, data)
    scores = sorted((r["score"] for r in out["ranking"]), reverse=True)
    return round(scores[0] + 0.5 * (scores[1] if len(scores) > 1 else 0), 2)


def _effective_gain(snapshot: dict, data: dict, op: dict) -> float:
    mg = marginal_gain(snapshot, data, op)
    gain = mg["gain"]
    if mg.get("promotion") and mg.get("promotion_reward"):
        gain += mg["promotion_reward"]["value"]
    return round(gain, 2)


def _actions(snapshot: dict, data: dict) -> list[dict]:
    """当前状态下所有合法动作（固定顺序，保证确定性）。"""
    funds = int(snapshot.get("funds", 0))
    econ = data.get("economy")
    actions: list[dict] = []
    for op in snapshot.get("operators", {}).get("shop", []):
        price = _buy_price(op["name"], int(op.get("tier", 1)), econ)
        if price["price"] is None or funds < price["price"]:
            continue
        gain = _effective_gain(snapshot, data, op)
        if gain <= 0:
            continue
        actions.append({"kind": "buy", "name": op["name"],
                        "cost": price["price"], "gain": gain})
    for op in snapshot.get("operators", {}).get("bench", []):
        actions.append({"kind": "sell", "name": op["name"],
                        "gained": sellback(op["name"], bool(op.get("elite")), econ)})
    level = int(snapshot.get("shop_level", 1))
    if level < 6:
        uc = upgrade_cost(level, 0, econ)
        if uc.get("cost") is not None and funds >= uc["cost"]:
            actions.append({"kind": "upgrade", "cost": uc["cost"]})
    free_n = int(snapshot.get("free_refreshes", 0))
    cost = 0 if free_n > 0 else refresh_cost(econ)
    if funds >= cost:
        actions.append({"kind": "refresh", "cost": cost,
                        "free": free_n > 0})
    return actions


def _apply(snapshot: dict, action: dict, data: dict) -> dict | None:
    """执行一个动作，返回新快照；刷新返回 None（新商店未知，调用方按期望值算）。"""
    snap = copy.deepcopy(snapshot)
    if action["kind"] == "buy":
        op = next(o for o in snap["operators"]["shop"]
                  if o["name"] == action["name"])
        snap2, info = simulate_buy(snap, op, data)
        if snap2 is None:
            return None
        snap = snap2
        snap["funds"] = int(snap.get("funds", 0)) - int(action["cost"])
        return snap
    if action["kind"] == "sell":
        snap["operators"]["bench"] = [
            o for o in snap["operators"]["bench"]
            if o["name"] != action["name"]]
        snap["funds"] = int(snap.get("funds", 0)) + int(action["gained"])
        return snap
    if action["kind"] == "upgrade":
        snap["shop_level"] = int(snap.get("shop_level", 1)) + 1
        snap["funds"] = int(snap.get("funds", 0)) - int(action["cost"])
        return snap
    return None


def search(snapshot: dict, data: dict | None = None,
           max_depth: int = MAX_DEPTH) -> dict:
    """穷举本回合动作序列。返回最优、次优、收益差、探索节点数与未建模分支。"""
    data = data or load_data()
    base_value = _state_value(snapshot, data)
    results: list[dict] = []
    stats = {"nodes": 0, "pruned_unaffordable": 0, "refresh_branches": 0}
    unmodeled = [
        "冻结（freeze）：只保留下回合商店，本轮不改变状态，未展开",
        "卖场上干员：本轮不枚举（直接丢战力）；凑升本卖卡见 upgrade_options",
        "刷新后新商店：内容未知，按期望收益算，不精确枚举",
    ]

    def dfs(state: dict, seq: list[dict], depth: int) -> None:
        stats["nodes"] += 1
        value = _state_value(state, data)
        results.append({"sequence": list(seq), "value": value,
                        "gain_vs_now": round(value - base_value, 2)})
        if depth >= max_depth:
            return
        for action in _actions(state, data):
            if action["kind"] == "refresh":
                stats["refresh_branches"] += 1
                exp = refresh_expected_gain(state, data)
                results.append({
                    "sequence": list(seq) + [action],
                    "value": round(value + exp["expected_gain"], 2),
                    "gain_vs_now": round(value + exp["expected_gain"] - base_value, 2),
                    "expected": True,
                    "expected_note": exp["note"]})
                continue
            nxt = _apply(state, action, data)
            if nxt is None:
                continue
            dfs(nxt, list(seq) + [action], depth + 1)

    dfs(copy.deepcopy(snapshot), [], 0)
    # 平局裁决：精确分支优先于期望值分支（刷新），短序列优先，
    # 最后按动作序列字典序——同一快照反复算，结果完全相同。
    results.sort(key=lambda r: (-r["value"], bool(r.get("expected")),
                                len(r["sequence"]), str(r["sequence"])))
    best = results[0]
    second = next((r for r in results[1:]
                   if r["sequence"] != best["sequence"]), None)
    return {
        "base_value": base_value,
        "best": best,
        "second_best": second,
        "gain_diff_best_vs_second": (
            round(best["value"] - second["value"], 2) if second else None),
        "gain_diff_note": "最优与次优的终局价值差；差值小说明两条路线"
                          "都可打，按置信度 / 风险偏好选",
        "nodes_explored": stats["nodes"],
        "refresh_branches_expected": stats["refresh_branches"],
        "unmodeled_branches": unmodeled,
        "total_sequences": len(results),
    }
