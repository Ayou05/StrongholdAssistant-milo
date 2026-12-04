"""档 A 手操辅助呈现层（T9，v0.7.0）。

把 plan.py 已算好的同一份计算结果，呈现成访谈约定的两种模式。
不重新算分、不编新规则、不调大模型、不联网、离线可跑。

来源：Codex 主开发会话访谈（2026-12-01-12-04，U009-U011、U014、U015、
U018、U068；约定见 VISION.md 第 2 节与第 11 节）。

两种呈现共用计算结果，只改呈现与选择权：
- 抛弃大脑模式（brain_off）：高亮一个首选，标在游戏画面上。
  沿用高效雅雅已验证的商店描框（关键描框），不凭空生造标记方式；
  不阻碍玩家点别的卡；不自动点击（auto_click 永远 False，
  这是呈现层，执行权不在本模块）；识别有疑点也不停算，
  推测项单独列出，时效性优先。
- 卫戍大触模式（expert）：最多两三条路线简洁卡片，点开看概率与
  资金账；只看关键回合，不逐回合铺细账。

两个独立选择（可组合）：
- 激进 / 稳健两极按钮（risk）：只两侧，记住上次选择。
  主要改变“为后期收益等多久”：激进给投影层数加未来分，
  愿意为后期多等；稳健对未激活 / 低置信度路线扣分。
  允许漏多少、允许掉多少血是次要项，本模块只通过分数调整体现，
  不单独给漏怪数（PRTS 未给漏怪与血量的换算数）。
- 通关优先 / 高层数优先（goal）：与风险按钮独立。
  通关优先按原分数排（未激活扣分）；高层数优先给投影层数
  增长加分。

放血算账（Boss 战加时）：Boss 超时扣总血量加时，PRTS 未给
每秒扣血数值，无法算放血换加时的等值点。本模块只给规则，
不编数字：boss_blood_tradeoff() 一律返回 status=unknown，
并写明“放血换来的提升须大于失去的加时价值，数值待核实”。

用法：
    python3 assist.py examples/snapshot_example.json
    python3 assist.py examples/snapshot_example.json --mode expert \\
        --risk aggressive --goal layers --max-routes 3
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from engine import decide, load_data, load_snapshot  # noqa: E402
from pick_order import greedy_sequence, rank_shop  # noqa: E402
from plan import plan  # noqa: E402
from pool import build_pool, prob_specific, shop_slots  # noqa: E402
from upgrade import upgrade_options  # noqa: E402

MODES = ("brain_off", "expert")
RISKS = ("aggressive", "conservative")
GOALS = ("clear", "layers")

# 风险 / 目标调整系数：呈现层口径，写死在代码里、随结果一起输出，
# 不是 PRTS 事实；改系数必须同步改测试。
LAYERS_GOAL_PER_LAYER = 0.5     # 高层数优先：每 1 层投影增长 +0.5 分
AGGRESSIVE_PER_LAYER = 0.3      # 激进：每 1 层投影层数 +0.3 分（为后期多等）
CLEAR_UNACTIVATED_PENALTY = 10.0  # 通关优先：未激活路线扣 10 分
CONSERVATIVE_UNACTIVATED_PENALTY = 5.0  # 稳健：未激活再扣 5 分
CONSERVATIVE_LOW_CONF_PENALTY = 5.0     # 稳健：置信度 < 0.8 扣 5 分
LOW_CONFIDENCE = 0.8


def validate_preferences(prefs: dict | None) -> dict:
    """校验并补全偏好；非法值直接报错，不静默回退（回退会掩盖误操作）。"""
    p = dict(prefs or {})
    mode = p.get("mode", "brain_off")
    risk = p.get("risk", "conservative")
    goal = p.get("goal", "clear")
    max_routes = p.get("max_routes", 2)
    if mode not in MODES:
        raise ValueError(f"mode 非法：{mode!r}，只允许 {MODES}")
    if risk not in RISKS:
        raise ValueError(f"risk 非法：{risk!r}，只允许 {RISKS}")
    if goal not in GOALS:
        raise ValueError(f"goal 非法：{goal!r}，只允许 {GOALS}")
    if max_routes not in (2, 3):
        raise ValueError(f"max_routes 非法：{max_routes!r}，只允许 2 或 3")
    return {"mode": mode, "risk": risk, "goal": goal,
            "max_routes": int(max_routes)}


def adjust_score(entry: dict, risk: str, goal: str) -> tuple[float, list[str]]:
    """按风险 / 目标调整一条大盟约的分数。调整过程全写进 notes，可复查。

    entry 是 decide() ranking 里的一条。
    """
    adj = float(entry["score"])
    notes: list[str] = []
    growth = max(0, entry["layers_projected_3r"] - entry["layers_now"])
    if goal == "layers":
        adj += LAYERS_GOAL_PER_LAYER * growth
        notes.append(f"高层数优先：投影增长 {growth} 层，+{LAYERS_GOAL_PER_LAYER * growth:.1f} 分")
    else:
        if entry["members_on_field"] < 3:
            adj -= CLEAR_UNACTIVATED_PENALTY
            notes.append(f"通关优先：未激活（场上 {entry['members_on_field']} 人），"
                         f"-{CLEAR_UNACTIVATED_PENALTY:.0f} 分")
    if risk == "aggressive":
        adj += AGGRESSIVE_PER_LAYER * entry["layers_projected_3r"]
        notes.append(f"激进：为后期多等，投影 {entry['layers_projected_3r']} 层，"
                     f"+{AGGRESSIVE_PER_LAYER * entry['layers_projected_3r']:.1f} 分")
    else:
        if entry["members_on_field"] < 3:
            adj -= CONSERVATIVE_UNACTIVATED_PENALTY
            notes.append(f"稳健：未激活再扣 {CONSERVATIVE_UNACTIVATED_PENALTY:.0f} 分")
        if entry["confidence"] < LOW_CONFIDENCE:
            adj -= CONSERVATIVE_LOW_CONF_PENALTY
            notes.append(f"稳健：置信度 {entry['confidence']} < {LOW_CONFIDENCE}，"
                         f"扣 {CONSERVATIVE_LOW_CONF_PENALTY:.0f} 分")
    return round(adj, 2), notes


def boss_blood_tradeoff() -> dict:
    """放血换 Boss 加时的账：PRTS 未给数字，算不出等值点，只给规则。

    访谈 U015（37）：Boss 战超时扣总血量加时，放血换来的提升要与
    失去的加时价值比较。PRTS 盟约记录 / 帮助 v2 未给每秒扣血数，
    本函数不编数，status 一律 unknown。
    """
    return {
        "status": "unknown",
        "rule": "放血换来的提升须大于失去的 Boss 加时价值，否则不值得放血",
        "note": "PRTS 未给 Boss 超时每秒扣血数值，无法算等值点；"
                "数值待核实前不给放血建议打分",
        "source": "访谈 U015（37）；PRTS 帮助 v2 未给数字",
    }


def _shop_index(snapshot: dict, name: str) -> int | None:
    for i, op in enumerate(snapshot.get("operators", {}).get("shop", [])):
        if op["name"] == name:
            return i
    return None


def _highlight(snapshot: dict, data: dict, prefs: dict, planned: dict) -> dict:
    """抛弃大脑模式的高亮：一个首选 + 描框方式 + 不阻碍声明。"""
    ranked = rank_shop(snapshot, data)
    up = planned["upgrade_options"]
    funds = int(snapshot.get("funds", 0))
    free_n = int(snapshot.get("free_refreshes", 0))
    refresh = next((o for o in up["options"] if o["action"] == "刷新"), None)
    # 免费刷新永远先用（upgrade_options 已定规则），成本 0。
    if free_n > 0 and refresh and refresh["expected_gain"] > 0:
        return {
            "kind": "refresh", "target": None, "shop_index": None,
            "frame": "key",
            "text": f"免费刷新先用（成本 0，期望收益 {refresh['expected_gain']} 分）",
            "reason": "免费刷新成本为 0，性价比最高；刷新后再看新商店。",
            "confidence": 0.9, "cost": 0,
        }
    pick = next((e for e in ranked
                 if e["ok"] and e["affordable"] and e["effective_gain"] > 0), None)
    if pick is not None:
        return {
            "kind": "buy", "target": pick["name"],
            "shop_index": _shop_index(snapshot, pick["name"]),
            "frame": "key",
            "text": f"买 {pick['name']}（{pick['price']} 资金，收益增量 {pick['gain']} 分）",
            "reason": f"商店排名第一：收益增量 {pick['gain']} 分，"
                      f"每资金 {pick['gain_per_fund']} 分；"
                      f"所属 {pick['covenants']}，买下后主目标为 "
                      f"{pick['top_covenant_after']}（{pick['top_score_after']} 分）。"
                      + (f" 晋升触发：{pick['promotion_reward']['note']}"
                         if pick.get("promotion") else ""),
            "confidence": 0.9, "cost": pick["price"],
            "gain": pick["gain"], "gain_per_fund": pick["gain_per_fund"],
        }
    if up["recommendation"].startswith("升本"):
        cost = next((o["cost"] for o in up["options"] if o["action"] == "升本"), None)
        return {
            "kind": "upgrade", "target": None, "shop_index": None,
            "frame": "key",
            "text": f"升本（{cost} 资金，{up['recommendation']}）",
            "reason": "商店无正收益可买牌；升本后能摸更高阶池子，"
                      f"期望收益见升本选项。",
            "confidence": 0.8, "cost": cost,
        }
    nxt = planned["decide"]["next_action"]
    return {
        "kind": "hold", "target": None, "shop_index": None,
        "frame": "key",
        "text": nxt["action"],
        "reason": nxt["detail"],
        "confidence": nxt["confidence"], "cost": None,
    }


def _route_card(snapshot: dict, data: dict, entry: dict, adj: float,
                adj_notes: list[str], planned: dict) -> dict:
    """卫戍大触模式的一张路线卡：简洁，点开才看概率与资金账。"""
    ranked = rank_shop(snapshot, data)
    picks = []
    pool_info = build_pool(snapshot, data)
    slots = shop_slots(int(snapshot.get("shop_level", 1)), data.get("economy"))
    for e in ranked:
        if entry["covenant"] not in e["covenants"]:
            continue
        in_shop = e["name"] in {o["name"] for o in
                                snapshot.get("operators", {}).get("shop", [])}
        picks.append({
            "name": e["name"], "gain": e["gain"],
            "effective_gain": e["effective_gain"],
            "price": e["price"], "price_basis": e["price_basis"],
            "affordable": e["affordable"],
            # 已在商店里的牌不需要靠刷新摸：概率不写 0，写 None + 说明，
            # 0 会被误读成“刷不到”。
            "prob_next_refresh": (None if in_shop else prob_specific(
                pool_info["pool"], e["name"], slots)),
            "prob_basis": "assumption",
            "prob_note": "已在商店里，无需刷新" if in_shop else None,
        })
        if len(picks) >= 3:
            break
    up = planned["upgrade_options"]
    return {
        "covenant": entry["covenant"],
        "score_raw": entry["score"],
        "score_adjusted": adj,
        "adjust_notes": adj_notes,
        "verdict": entry["verdict"],
        "layers_now": entry["layers_now"],
        "layers_projected_3r": entry["layers_projected_3r"],
        "benefit_at_projected": entry["benefit_at_projected"],
        "confidence": entry["confidence"],
        "reasons": entry["reasons"][:3],
        "key_picks": picks,
        "funds_ledger": {
            "funds": up["funds"],
            "income_this_round": up["income_this_round"],
            "options": [
                {"action": o["action"], "cost": o["cost"],
                 "expected_gain": o["expected_gain"],
                 "gain_per_fund": o["gain_per_fund"]}
                for o in up["options"]],
            "recommendation": up["recommendation"],
            "earliest_upgrade_round": next(
                (o["earliest_round"] for o in up["options"]
                 if o["action"] == "升本"), None),
            "basis_note": up["basis_note"],
        },
        "detail": {
            "greedy_sequence": [
                {"name": s["pick"], "gain": s["gain"]}
                for s in planned["greedy_sequence"].get("steps", [])
                if "pick" in s],
            "best_action_sequence": planned["exhaustive_search"]["best"]["sequence"],
            "best_value_gain_vs_now": planned["exhaustive_search"]["best"]["gain_vs_now"],
        },
    }


def render(snapshot: dict, prefs: dict | None = None,
           data: dict | None = None,
           previous: dict | None = None) -> dict:
    """档 A 呈现入口：同一份计算结果，按偏好呈现成两种模式之一。"""
    prefs = validate_preferences(prefs)
    data = data or load_data()
    planned = plan(snapshot, data)
    decided = planned["decide"]
    adjusted = []
    for entry in decided["ranking"]:
        adj, notes = adjust_score(entry, prefs["risk"], prefs["goal"])
        adjusted.append({**entry, "score_adjusted": adj, "adjust_notes": notes})
    adjusted.sort(key=lambda e: (-e["score_adjusted"], e["covenant"]))
    playable = [e for e in adjusted if e["verdict"] != "别碰"]
    top = playable[0] if playable else None

    # 重大变化：数据里带上，呈现层默认静默判断（不弹窗打断）。
    # 访谈：重大变化默认静默，玩家在倒计时里要考虑得越少越好。
    change_notice = {"changed": False, "notify": False,
                     "note": "重大变化默认静默判断，不弹窗打断"}
    if previous is not None:
        prev_top = previous.get("top_covenant")
        cur_top = top["covenant"] if top else None
        if prev_top is not None and cur_top is not None and prev_top != cur_top:
            change_notice = {"changed": True, "from": prev_top, "to": cur_top,
                             "notify": False,
                             "note": "主目标变化已记录，默认静默判断，不弹窗打断"}

    out: dict = {
        "mode": prefs["mode"],
        "preferences": prefs,
        "top_covenant": top["covenant"] if top else None,
        "top_score_adjusted": top["score_adjusted"] if top else None,
        "guesses": list(snapshot.get("guessed_fields", [])),
        "guesses_note": ("识别有疑点也不停算：推测项列在这里，"
                         "建议照常给，时效性优先"),
        "boss_blood_tradeoff": boss_blood_tradeoff(),
        "change_notice": change_notice,
        "common": {
            "round": decided["round"], "funds": decided["funds"],
            "next_action": decided["next_action"],
            "premises": decided["premises"],
            "unknowns": decided["unknowns"],
        },
    }
    if prefs["mode"] == "brain_off":
        hl = _highlight(snapshot, data, prefs, planned)
        out["highlight"] = {
            **hl,
            "auto_click": False,
            "blocks_other_clicks": False,
            "note": "高亮一个首选（沿用高效雅雅商店关键描框），"
                    "不阻碍玩家点别的卡，最终决策权在玩家手里；"
                    "本模块不自动点击",
        }
    else:
        routes = [_route_card(snapshot, data, e, e["score_adjusted"],
                              e["adjust_notes"], planned)
                  for e in playable[:prefs["max_routes"]]]
        out["routes"] = routes
        out["routes_note"] = (f"最多 {prefs['max_routes']} 条路线简洁卡片，"
                              "点开看概率与资金账；只看关键回合")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="档 A 手操辅助呈现（离线演示）")
    ap.add_argument("snapshot", nargs="?",
                    default="examples/snapshot_example.json")
    ap.add_argument("--mode", choices=MODES, default="brain_off")
    ap.add_argument("--risk", choices=RISKS, default="conservative")
    ap.add_argument("--goal", choices=GOALS, default="clear")
    ap.add_argument("--max-routes", type=int, choices=(2, 3), default=2)
    args = ap.parse_args()
    snap = load_snapshot(args.snapshot)
    result = render(snap, {"mode": args.mode, "risk": args.risk,
                           "goal": args.goal, "max_routes": args.max_routes})
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
