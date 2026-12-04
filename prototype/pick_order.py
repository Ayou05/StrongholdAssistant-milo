"""抓人顺序（T4）：按收益增量排，不是按层数、不是按星级排。

做法：对商店里每张牌，模拟买下它（放场上 / 整备区，第三张
触发晋升精锐），用 engine.decide() 重算整局，按 PRTS 公式算
实际收益变化；收益增量 = 该牌所属大盟约的分数变化之和。
每拿一张重算一次（greedy_sequence 每步都重新排），不许拿
开局排好的静态顺序一路买到底。

晋升（PRTS 帮助 v2 已确认）：3 名同一初始干员晋升精锐；
晋升后商店临时刷新 3 名高于本级 1 阶干员，免费选 1 名。
三选一的价值按“该阶候选牌收益增量的前三名均值”估算，
basis 标 estimate，不冒充实测出率。

离线、零依赖、零大模型调用。
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

from economy import buy_price as _buy_price
from engine import decide, load_data

DATA_DIR = Path(__file__).parent / "data"


def _copies_of(snapshot: dict, name: str) -> int:
    return sum(1 for where in ("on_field", "bench")
               for op in snapshot.get("operators", {}).get(where, [])
               if op["name"] == name)


def _remove_copies(snapshot: dict, name: str) -> None:
    for where in ("on_field", "bench"):
        snapshot["operators"][where] = [
            op for op in snapshot["operators"].get(where, [])
            if op["name"] != name]


def simulate_buy(snapshot: dict, op: dict, data: dict | None = None
                 ) -> tuple[dict | None, dict]:
    """模拟买下商店里的一张牌，返回 (新快照, 说明)。

    放位：场上未满 8 人放场上；满了则只有整备区生效的干员
    （夏栎/星源/复奏/镜匠）可放整备区，其余放不下。
    第三张同名：按 PRTS 晋升规则，3 张初始合并为 1 张精锐。
    """
    data = data or load_data()
    snap = copy.deepcopy(snapshot)
    shop = snap["operators"].get("shop", [])
    if not any(o["name"] == op["name"] for o in shop):
        return None, {"ok": False, "reason": f"{op['name']} 不在当前商店里"}
    snap["operators"]["shop"] = [o for o in shop if o["name"] != op["name"]]
    rec = data.get("operators", {}).get(op["name"], {})
    copies_before = _copies_of(snap, op["name"])
    if copies_before >= 2:
        # 第三张：晋升精锐（3 张初始 -> 1 张精锐）。
        _remove_copies(snap, op["name"])
        snap["operators"]["on_field"].append(
            {"name": op["name"], "tier": int(op.get("tier", rec.get("tier", 1))),
             "elite": True,
             "covenants": list(op.get("covenants") or rec.get("covenants", []))})
        return snap, {"ok": True, "promotion": True,
                      "detail": f"第 3 张 {op['name']}：晋升精锐，"
                                "并触发免费六阶三选一（见 promotion_reward）"}
    new_op = {"name": op["name"],
              "tier": int(op.get("tier", rec.get("tier", 1))),
              "elite": bool(op.get("elite", False)),
              "covenants": list(op.get("covenants") or rec.get("covenants", []))}
    if len(snap["operators"].get("on_field", [])) < 8:
        snap["operators"]["on_field"].append(new_op)
        return snap, {"ok": True, "promotion": False, "placed": "on_field"}
    if rec.get("bench"):
        snap["operators"]["bench"].append(new_op)
        return snap, {"ok": True, "promotion": False, "placed": "bench",
                      "detail": f"场上已满 8 人，{op['name']} 放整备区"
                                "（仅整备区生效干员有意义）"}
    return None, {"ok": False,
                  "reason": f"场上已满 8 人且 {op['name']} 不能放整备区产层"}


def best_of_three(snapshot: dict, data: dict, tier: int) -> dict:
    """晋升奖励三选一的期望价值估算：该阶未拥有干员的收益增量前三名均值。

    basis=estimate：PRTS 没给三选一的真实出率，这里是“若三张都是
    该阶收益最高的牌”的乐观估算，只用于合成账对照，不进主评分。
    """
    candidates = []
    for name, rec in data.get("operators", {}).items():
        if rec.get("tier") != tier or _copies_of(snapshot, name) > 0:
            continue
        fake_shop_op = {"name": name, "tier": tier,
                        "covenants": list(rec.get("covenants", []))}
        snap2 = copy.deepcopy(snapshot)
        snap2["operators"]["shop"] = [fake_shop_op]
        gain = marginal_gain(snap2, data, fake_shop_op,
                             _skip_promotion_reward=True)["gain"]
        candidates.append((gain, name))
    candidates.sort(reverse=True)
    top3 = candidates[:3]
    value = round(sum(g for g, _ in top3) / len(top3), 2) if top3 else 0.0
    return {"value": value, "basis": "estimate",
            "candidates": [n for _, n in top3],
            "note": "前三名收益增量均值（乐观估算）；PRTS 未给三选一真实出率"}


def marginal_gain(snapshot: dict, data: dict, op: dict,
                  _skip_promotion_reward: bool = False) -> dict:
    """买下这张牌的收益增量（分）。

    gain = 该牌所属大盟约的 decide() 分数变化之和；
    阈值够不到不计分、发动机全灭判死，都由 decide() 本身保证。
    晋升时另加三选一奖励价值（estimate，单独列，不混进 gain）。
    """
    before = decide(snapshot, data)
    after_snap, info = simulate_buy(snapshot, op, data)
    if after_snap is None:
        return {"name": op["name"], "gain": 0.0, "gain_per_fund": None,
                "affordable": False, "ok": False,
                "reason": info.get("reason", ""), "promotion": False}
    after = decide(after_snap, data)
    before_map = {r["covenant"]: r["score"] for r in before["ranking"]}
    after_map = {r["covenant"]: r["score"] for r in after["ranking"]}
    rec = data.get("operators", {}).get(op["name"], {})
    covenants = list(op.get("covenants") or rec.get("covenants", []))
    majors = [c for c in covenants if c in data.get("majors", {})]
    gain = round(sum(after_map.get(c, 0) - before_map.get(c, 0)
                     for c in majors), 2)
    # 阈值跨越：after 的理由里新增的“阈值”字句。
    before_reasons = {t for r in before["ranking"] for t in r["reasons"]}
    crossed = sorted({t for r in after["ranking"] for t in r["reasons"]
                      if "阈值" in t and t not in before_reasons})
    price = _buy_price(op["name"], int(op.get("tier", rec.get("tier", 1))),
                       data.get("economy"))
    funds = int(snapshot.get("funds", 0))
    affordable = price["price"] is not None and funds >= price["price"]
    out = {"name": op["name"], "gain": gain,
           "gain_per_fund": (round(gain / price["price"], 2)
                             if price["price"] else None),
           "price": price["price"], "price_basis": price["basis"],
           "affordable": affordable, "funds": funds,
           "ok": True, "promotion": bool(info.get("promotion")),
           "covenants": majors, "thresholds_crossed": crossed,
           "placed": info.get("placed"),
           "top_covenant_after": after["ranking"][0]["covenant"],
           "top_score_after": after["ranking"][0]["score"]}
    if info.get("promotion") and not _skip_promotion_reward:
        tier = min(int(snapshot.get("shop_level", 1)) + 1, 6)
        out["promotion_reward"] = best_of_three(after_snap, data, tier)
        out["gain_with_promotion_reward"] = round(
            gain + out["promotion_reward"]["value"], 2)
    # 有效收益 = 收益增量 + 晋升奖励（estimate，单独列 basis，不混进 gain）。
    out["effective_gain"] = out.get("gain_with_promotion_reward", gain)
    return out


def rank_shop(snapshot: dict, data: dict | None = None) -> list[dict]:
    """商店抓人顺序：按收益增量 / 资金（性价比）排，同价同阶强弱两卡
    会算出不同推荐（逐张算战力、特质、盟约归属，不按星级排）。"""
    data = data or load_data()
    ranked = [marginal_gain(snapshot, data, op)
              for op in snapshot.get("operators", {}).get("shop", [])]
    for e in ranked:
        price = e["price"]
        e["effective_gain_per_fund"] = (
            round(e["effective_gain"] / price, 2) if price else None)
    ranked.sort(key=lambda e: (
        e["effective_gain_per_fund"] is None,
        -(e["effective_gain_per_fund"] or 0),
        -e["effective_gain"],
        e["name"]))
    return ranked


def greedy_sequence(snapshot: dict, data: dict | None = None,
                    max_picks: int = 8) -> dict:
    """贪心抓人序列：每拿一张重算一次（rank_shop 每步重排），
    只拿收益增量 > 0 且买得起的牌；资金不够或无正收益时停。

    返回每步的排名快照（可复查为什么这一步拿这张），不是静态顺序。
    """
    data = data or load_data()
    snap = copy.deepcopy(snapshot)
    steps: list[dict] = []
    spent = 0
    for _ in range(max_picks):
        ranked = rank_shop(snap, data)
        pick = next((e for e in ranked
                     if e["ok"] and e["affordable"]
                     and e["effective_gain"] > 0), None)
        if pick is None:
            steps.append({"stop": True,
                          "reason": "商店里没有买得起且收益增量 > 0 的牌",
                          "ranked": ranked})
            break
        op = next(o for o in snap["operators"]["shop"]
                  if o["name"] == pick["name"])
        snap, _info = simulate_buy(snap, op, data)
        snap["funds"] = int(snap.get("funds", 0)) - int(pick["price"] or 0)
        spent += int(pick["price"] or 0)
        steps.append({"pick": pick["name"], "gain": pick["gain"],
                      "gain_per_fund": pick["gain_per_fund"],
                      "price": pick["price"], "price_basis": pick["price_basis"],
                      "promotion": pick["promotion"],
                      "thresholds_crossed": pick["thresholds_crossed"],
                      "funds_left": snap["funds"],
                      "ranked_this_step": ranked})
    return {"steps": steps, "total_spent": spent,
            "final_funds": int(snap.get("funds", 0)),
            "final_snapshot": snap,
            "final_decide": decide(snap, data),
            "basis": "每步重算；买价为模板（PRTS 未给逐阶买入价）"}
