"""摆位（T4）：五类位置条件，8 个部署位枚举合法排法。

位置条件（按 PRTS 原文逐类建模，不许给盟约虚构站位条件）：
1. 攻击范围击倒触发：特质含“攻击范围内”+“击倒”（黑键、地灵、
   纯烬艾雅法拉、冻河等）——需要攻击范围里有怪被击倒，摆在
   敌人密度高的格子收益才兑现。
2. 覆盖友军：特质含“周围”/“附近”（聚合治疗、灵巧攻速类）——
   需要邻位有友军。
3. 身前 / 身后一格：特质含“身前一格”（渡桥、空弦、青枳等）/
   “身后一格”——需要对应方向有格子/友军。
4. 阿戈尔吞噬链：盟约公式“依次吞噬身前一格干员，获得其基础
   攻击力和阻挡数，叠加等于被吞噬者等阶的层数”——吞噬者与
   被吞噬者的前后次序决定整链收益，被吞者离场。
5. 对空 / 对路分工：地块是飞天路线还是地面路线；干员能否对空
   不在 PRTS 干员数据库里，快照没带 can_hit_air 就不判，只标 unknown。

输入：快照 on_field 干员 + slots（8 个格子的属性；调用方给，
没给则用均匀默认格并标 assumption）。输出最优 + 次优 +
换位损失（最优 - 次优）；摆不出来的位置条件回喂拿法降分。

离线、零依赖、零大模型调用。枚举上限 8! = 40320 种排法，全枚举，
不抽样、不启发式近似。
"""
from __future__ import annotations

import itertools

from engine import load_data

# 摆位分的口径（placement points，不是引擎的盟约分；只用于排法之间比较）。
KILL_PER_LAYER = 10.0   # 击倒触发：每回合每层产层 x 格子击倒覆盖率 x 10
CONDITION_HIT = 5.0     # 身前/身后条件满足 +5，不满足 -5
AROUND_PER_ALLY = 2.0   # 覆盖友军：每名邻位友军 +2
DEVOUR_PER_TIER = 2.0   # 吞噬：被吞者每等阶 +2
AIR_MISMATCH = -8.0     # 已知不能对空却摆在飞天路线格 -8

DEFAULT_SLOTS = [
    {"position": i, "range_coverage": 0.5, "adjacent_friendly": 2,
     "has_front_neighbor": i < 4, "has_back_neighbor": i >= 4,
     "air_lane": False, "ground_lane": True, "chain_index": i}
    for i in range(8)
]


def placement_needs(op: dict, data: dict) -> dict:
    """按 PRTS 特质原文逐类推导该干员的摆位需求（数据驱动，不手写名单）。"""
    rec = data.get("operators", {}).get(op["name"], {})
    trigger = (rec.get("trigger") or "") + (rec.get("trait") or "")
    covenants = list(op.get("covenants") or rec.get("covenants", []))
    gains = rec.get("gains", {})
    per_round = 0
    for cov, v in gains.items():
        if isinstance(v, dict) and v.get("base") not in (None, "shop_level"):
            per_round = max(per_round, int(v.get("elite") if op.get("elite") else v.get("base")))
    return {
        "name": op["name"],
        "kill_range": "攻击范围内" in trigger and "击倒" in trigger,
        "per_round_gain": per_round,
        "front": "身前一格" in trigger,
        "back": "身后一格" in trigger,
        "around": ("周围" in trigger or "附近" in trigger)
                  and ("周围四格" in trigger or "附近" in trigger or "周围" in trigger),
        "devourer": "阿戈尔" in covenants,
        "tier": int(op.get("tier", rec.get("tier", 1))),
        "can_hit_air": op.get("can_hit_air"),
    }


def _score_arrangement(assign: dict, needs: dict, slots: list[dict]
                       ) -> tuple[float, list[dict]]:
    """给一种排法打分。assign: {position: 干员名}。

    返回 (总分, 未满足条件清单)。被吞噬者离场：不计其余摆位分。
    前后方向按 chain_index 定：chain+1 为身前，chain-1 为身后。
    """
    slot_by_pos = {s["position"]: s for s in slots}
    by_chain = {s["chain_index"]: s["position"] for s in slots}
    eaten: set[str] = set()
    ordered = sorted(assign.items(), key=lambda kv: slot_by_pos[kv[0]]["chain_index"])
    for pos, name in ordered:
        if needs[name]["devourer"]:
            front_pos = by_chain.get(slot_by_pos[pos]["chain_index"] + 1)
            victim = assign.get(front_pos) if front_pos is not None else None
            if victim and victim != name and victim not in eaten:
                eaten.add(victim)
    total = 0.0
    unmet: list[dict] = []
    for pos, name in assign.items():
        if name in eaten:
            continue
        nd = needs[name]
        slot = slot_by_pos[pos]
        chain = slot["chain_index"]
        front_pos = by_chain.get(chain + 1)
        back_pos = by_chain.get(chain - 1)
        if nd["kill_range"]:
            total += nd["per_round_gain"] * slot["range_coverage"] * KILL_PER_LAYER
            if slot["range_coverage"] < 0.3:
                unmet.append({"operator": name, "condition": "攻击范围击倒触发",
                              "lost": round(nd["per_round_gain"] * (0.5 - slot["range_coverage"]) * KILL_PER_LAYER, 2),
                              "detail": f"摆在 {pos} 号位，敌人密度低，击倒触发兑现不足"})
        if nd["front"]:
            if front_pos is not None and assign.get(front_pos):
                total += CONDITION_HIT
            else:
                total -= CONDITION_HIT
                unmet.append({"operator": name, "condition": "身前一格",
                              "lost": CONDITION_HIT,
                              "detail": f"{pos} 号位身前无友军"})
        if nd["back"]:
            if back_pos is not None and assign.get(back_pos):
                total += CONDITION_HIT
            else:
                total -= CONDITION_HIT
                unmet.append({"operator": name, "condition": "身后一格",
                              "lost": CONDITION_HIT,
                              "detail": f"{pos} 号位身后无友军"})
        if nd["around"]:
            total += slot["adjacent_friendly"] * AROUND_PER_ALLY
        if nd["devourer"]:
            victim = assign.get(front_pos) if front_pos is not None else None
            if victim and victim in eaten:
                total += needs[victim]["tier"] * DEVOUR_PER_TIER
        if slot["air_lane"] and nd["can_hit_air"] is False:
            total += AIR_MISMATCH
            unmet.append({"operator": name, "condition": "对空",
                          "lost": -AIR_MISMATCH,
                          "detail": f"{pos} 号位是飞天路线，{name} 不能对空"})
    return round(total, 2), unmet



def _contributions(assign: dict, needs: dict, slots: list[dict],
                     eaten: set[str]) -> dict:
    """最优排法里每名干员的摆位贡献分（与 _score_arrangement 同口径，
    用于定“换位损失”对调哪两人）。"""
    slot_by_pos = {s["position"]: s for s in slots}
    by_chain = {s["chain_index"]: s["position"] for s in slots}
    contrib: dict[str, float] = {}
    for pos, name in assign.items():
        if name in eaten:
            contrib[name] = 0.0
            continue
        nd = needs[name]
        slot = slot_by_pos[pos]
        chain = slot["chain_index"]
        front_pos = by_chain.get(chain + 1)
        back_pos = by_chain.get(chain - 1)
        c = 0.0
        if nd["kill_range"]:
            c += nd["per_round_gain"] * slot["range_coverage"] * KILL_PER_LAYER
        if nd["front"]:
            c += CONDITION_HIT if (front_pos is not None and assign.get(front_pos)) else -CONDITION_HIT
        if nd["back"]:
            c += CONDITION_HIT if (back_pos is not None and assign.get(back_pos)) else -CONDITION_HIT
        if nd["around"]:
            c += slot["adjacent_friendly"] * AROUND_PER_ALLY
        if nd["devourer"]:
            victim = assign.get(front_pos) if front_pos is not None else None
            if victim and victim in eaten:
                c += needs[victim]["tier"] * DEVOUR_PER_TIER
        if slot["air_lane"] and nd["can_hit_air"] is False:
            c += AIR_MISMATCH
        contrib[name] = round(c, 2)
    return contrib


def best_placement(snapshot: dict, data: dict | None = None,
                   slots: list[dict] | None = None) -> dict:
    """枚举全部合法排法，返回最优 + 次优 + 换位损失 + 未满足条件。

    场上超过 8 人时只取产层最高的 8 人（棋盘上限 8 人，PRTS 规则）。
    """
    data = data or load_data()
    slots = slots or [dict(s) for s in DEFAULT_SLOTS]
    slots_note = ("assumption" if slots is DEFAULT_SLOTS or
                  all(s["range_coverage"] == 0.5 for s in slots)
                  else "caller_supplied")
    on_field = list(snapshot.get("operators", {}).get("on_field", []))
    needs = {op["name"]: placement_needs(op, data) for op in on_field}
    # 棋盘上限 8 人：按每回合产层取前 8。
    if len(on_field) > 8:
        on_field = sorted(
            on_field,
            key=lambda op: needs[op["name"]]["per_round_gain"],
            reverse=True)[:8]
    names = [op["name"] for op in on_field]
    positions = [s["position"] for s in slots]
    results: list[tuple[float, dict, list[dict]]] = []
    for chosen in itertools.permutations(positions, len(names)):
        assign = dict(zip(chosen, names))
        score, unmet = _score_arrangement(assign, needs, slots)
        results.append((score, assign, unmet))
    if not results:
        return {"best": None, "second_best": None, "swap_loss": None,
                "note": "场上无人，无摆位可算"}
    results.sort(key=lambda r: (-r[0], str(sorted(r[1].items()))))
    best_score, best_assign, best_unmet = results[0]
    # 次优：分数严格低于最优的最好排法（并列同分的排法不算次优，
    # 否则换位损失恒为 0）；没有更低分的排法时次优为空。
    second = next((r for r in results[1:]
                   if r[0] < best_score), None)
    # 换位损失：对调最优排法里贡献最大的两名干员的位置，分差即损失。
    # 若只有一人或贡献全为 0，换位损失为 0（摆位不敏感）。
    eaten_best = _eaten_in(best_assign, needs, slots)
    contrib = _contributions(best_assign, needs, slots, eaten_best)
    ranked_contrib = sorted(contrib.items(), key=lambda kv: (-kv[1], kv[0]))
    swap_loss = 0.0
    if len(ranked_contrib) >= 2 and ranked_contrib[0][1] > 0:
        a, b = ranked_contrib[0][0], ranked_contrib[1][0]
        pos_a = next(p for p, n in best_assign.items() if n == a)
        pos_b = next(p for p, n in best_assign.items() if n == b)
        swapped = dict(best_assign)
        swapped[pos_a], swapped[pos_b] = b, a
        swapped_score, _ = _score_arrangement(swapped, needs, slots)
        swap_loss = round(best_score - swapped_score, 2)
    feedback = []
    for u in best_unmet:
        feedback.append({
            **u,
            "pick_feedback": f"降分：{u['operator']} 的{u['condition']}条件"
                             "在最优摆法里仍摆不出来；下一手优先补能满足"
                             "该条件的干员，或换人不追这张牌",
        })
    return {
        "best": {"score": best_score, "placement": best_assign,
                 "eaten_by_devour": sorted(
                     n for n in best_assign.values()
                     if n in _eaten_in(best_assign, needs, slots)),
                 "unmet": best_unmet},
        "second_best": ({"score": second[0], "placement": second[1]}
                        if second else None),
        "swap_loss": swap_loss,
        "swap_loss_note": "对调最优排法里贡献最大的两名干员的分差："
                          "换位损失。分差小说明摆法不敏感，优先保拿法；"
                          "分差大说明摆位本身值钱。次优是分数严格低于"
                          "最优的最好排法（并列同分不算次优）。",
        "pick_feedback": feedback,
        "slots_basis": slots_note,
        "enumerated": len(results),
    }


def _eaten_in(assign: dict, needs: dict, slots: list[dict]) -> set[str]:
    slot_by_pos = {s["position"]: s for s in slots}
    by_chain = {s["chain_index"]: s["position"] for s in slots}
    eaten: set[str] = set()
    ordered = sorted(assign.items(), key=lambda kv: slot_by_pos[kv[0]]["chain_index"])
    for pos, name in ordered:
        if needs[name]["devourer"]:
            front_pos = by_chain.get(slot_by_pos[pos]["chain_index"] + 1)
            victim = assign.get(front_pos) if front_pos is not None else None
            if victim and victim != name:
                eaten.add(victim)
    return eaten
