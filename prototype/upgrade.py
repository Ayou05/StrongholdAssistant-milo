"""升本时机（T4）：用经济模型逐回合推演 + 三选一对照。

升本 vs 买人 vs 刷新：三者放在同一张表里比——
- 升本：最早升本回合（economy.earliest_upgrade_round，模板收入/
  模板升本价，basis 标 template）+ 升本后能摸到的更高阶池子价值
  （按 pool 模型算一次刷新摸到有用牌的概率 x 最好那张的收益增量）。
- 买人：pick_order 排第一的牌的收益增量 / 资金。
- 刷新：免费刷新（策略 / 干员给的，如奥斯塔、奇迹）先用；
  付费刷新 1 资金，期望收益 = 摸到有用牌的概率 x 平均收益增量。

每回合资金清零（PRTS 已确认，坎诺特除外），所以“攒钱升本”
在非坎诺特局里不存在：每一回合能花的只有当回合收入。
"""
from __future__ import annotations

import copy

from economy import earliest_upgrade_round, income, refresh_cost, upgrade_cost
from engine import load_data
from pick_order import marginal_gain, rank_shop
from pool import build_pool, prob_any_member, shop_slots


def free_refreshes(snapshot: dict, data: dict) -> int:
    """本回合免费刷新次数：快照显式给的 free_refreshes 为准；
    没给则为 0，不许凭策略名猜（策略效果仅 8 条已核实）。"""
    return int(snapshot.get("free_refreshes", 0))


def refresh_expected_gain(snapshot: dict, data: dict) -> dict:
    """刷新一次的期望收益：摸到有用牌的概率 x 有用牌平均收益增量。

    有用牌 = 商店排名里收益增量 > 0 的牌（按当前商店的排名口径，
    新商店的牌未知，用池子里的同类牌近似）。
    免费刷新时成本为 0，期望收益不变，性价比无限大——单独标出。
    """
    pool_info = build_pool(snapshot, data)
    pool = pool_info["pool"]
    slots = shop_slots(int(snapshot.get("shop_level", 1)),
                       data.get("economy"))
    ranked = rank_shop(snapshot, data)
    useful = [e["name"] for e in ranked if e["ok"] and e["gain"] > 0]
    if not useful:
        return {"expected_gain": 0.0, "prob_useful": 0.0,
                "useful_names": [],
                "note": "当前商店无正收益牌；刷新期望收益按池子里"
                        "同类牌算，仍为 0（池子已滤掉被禁/拿完的牌）",
                "basis": "assumption"}
    prob = prob_any_member(pool, useful, slots)
    avg_gain = round(sum(e["gain"] for e in ranked if e["gain"] > 0)
                     / len([e for e in ranked if e["gain"] > 0]), 2)
    return {"expected_gain": round(prob * avg_gain, 2),
            "prob_useful": prob, "useful_names": useful,
            "avg_gain_if_hit": avg_gain,
            "note": f"一次刷新 {slots} 个栏位，摸到有用牌概率 {prob}，"
                    "命中后平均收益增量 " + str(avg_gain),
            "basis": "assumption"}


def upgrade_value(snapshot: dict, data: dict) -> dict:
    """升本的价值：升一级后，能摸到的更高阶池子价值。

    价值 = 下一级可出现的新增等阶牌里，收益增量最高那张 x
    一次刷新摸到它的概率（池子模型，假设口径）。
    升本本身不直接产层：价值全在“能摸更高阶牌”上。
    """
    level = int(snapshot.get("shop_level", 1))
    if level >= 6:
        return {"value": 0.0, "note": "已满 6 本，无升本价值"}
    snap2 = copy.deepcopy(snapshot)
    snap2["shop_level"] = level + 1
    pool_info = build_pool(snap2, data)
    pool = pool_info["pool"]
    slots = shop_slots(level + 1, data.get("economy"))
    best: tuple[float, str] = (0.0, "")
    for name, rec in data.get("operators", {}).items():
        if rec.get("tier") != level + 1 or name not in pool:
            continue
        fake = {"name": name, "tier": level + 1,
                "covenants": list(rec.get("covenants", []))}
        snap3 = copy.deepcopy(snap2)
        snap3["operators"]["shop"] = [fake]
        gain = marginal_gain(snap3, data, fake,
                             _skip_promotion_reward=True)["gain"]
        if gain > best[0]:
            best = (gain, name)
    from pool import prob_specific
    prob = prob_specific(pool, best[1], slots) if best[1] else 0.0
    return {"value": round(prob * best[0], 2),
            "best_new_tier_card": best[1], "best_gain": best[0],
            "prob_hit_next_refresh": prob,
            "note": "升本价值 = 下一级新增等阶最好那张的收益增量 x "
                    "一次刷新摸到它的概率（假设口径）",
            "basis": "assumption"}


def upgrade_options(snapshot: dict, data: dict | None = None) -> dict:
    """升本 vs 买人 vs 刷新 三选一。

    earliest：只靠每回合固定收入（不买不刷）最早第几回合能升本。
    now：本回合直接升本要多少钱、卖几个能凑够（PRTS 已确认卖价）。
    三选一按“每 1 资金的期望收益”比，免费刷新单独标。
    """
    data = data or load_data()
    econ = data.get("economy")
    rnd = int(snapshot.get("round", 1))
    level = int(snapshot.get("shop_level", 1))
    funds = int(snapshot.get("funds", 0))
    strategy = None
    cmd = snapshot.get("command")
    if isinstance(cmd, dict):
        strategy = cmd.get("name")
    elif isinstance(cmd, str):
        strategy = cmd
    earliest = earliest_upgrade_round(rnd, level, start_funds=funds,
                                      strategy=strategy, data=econ)
    now = upgrade_cost(level, 0, econ)
    inc = income(rnd, strategy=strategy, data=econ)
    ranked = rank_shop(snapshot, data)
    best_buy = next((e for e in ranked if e["ok"] and e["affordable"]), None)
    refresh = refresh_expected_gain(snapshot, data)
    up_val = upgrade_value(snapshot, data)
    free_n = free_refreshes(snapshot, data)
    refresh_cost_now = 0 if free_n > 0 else refresh_cost(econ)
    options = [
        {"action": "升本",
         "cost": now.get("cost"), "cost_basis": now.get("basis"),
         "earliest_round": earliest.get("round"),
         "earliest_note": earliest.get("note") or earliest.get("reason"),
         "expected_gain": up_val["value"],
         "gain_per_fund": (round(up_val["value"] / now["cost"], 2)
                           if now.get("cost") else None),
         "detail": up_val},
        {"action": "买人",
         "cost": best_buy["price"] if best_buy else None,
         "cost_basis": best_buy["price_basis"] if best_buy else None,
         "expected_gain": best_buy["gain"] if best_buy else 0.0,
         "gain_per_fund": best_buy["gain_per_fund"] if best_buy else None,
         "detail": best_buy},
        {"action": "刷新",
         "cost": refresh_cost_now,
         "cost_basis": "prts" if free_n == 0 else "prts_free",
         "expected_gain": refresh["expected_gain"],
         "gain_per_fund": ("inf_free" if refresh_cost_now == 0
                           else round(refresh["expected_gain"] / 1, 2)),
         "detail": refresh,
         "free_refreshes_left": free_n},
    ]
    # 推荐：免费刷新永远先用；其余按每资金期望收益排。
    if free_n > 0 and refresh["expected_gain"] > 0:
        recommendation = "刷新（免费刷新先用：成本 0，期望收益 "
        recommendation += f"{refresh['expected_gain']} 分）"
    else:
        scored = [(o["gain_per_fund"] if isinstance(o["gain_per_fund"], (int, float)) else -1,
                   o["action"]) for o in options]
        scored.sort(reverse=True)
        recommendation = f"{scored[0][1]}（每资金期望收益最高）"
    return {"round": rnd, "shop_level": level, "funds": funds,
            "income_this_round": inc,
            "options": options, "recommendation": recommendation,
            "premise": "每回合资金清零（坎诺特除外）：不能跨回合攒钱升本，"
                       "每一回合能花的只有当回合收入 + 卖卡所得",
            "basis_note": "收入/升本价/买价为模板（PRTS 未给数字）；"
                          "卖价/刷新价/每回合-1/清零为 PRTS 已确认"}
