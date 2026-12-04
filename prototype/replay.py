"""复盘独立入口（T6，档 A 产品化）。

输入一局的快照序列（每帧：快照 + 玩家实际动作 + 可选实际摆位），
输出一份复盘报告：
- 决策回放：每回合引擎推荐 vs 玩家实际动作，合拍还是分歧、分歧丢了多少分；
- 错过的牌：商店里出现过、有正收益、玩家没买、之后也没再出现的牌；
- 资金：模板收入预测 vs 下一帧实测资金、最早升本回合预测 vs 实际升本回合；
- 站位效果：实际摆位 vs 最优摆位分差（摆位分口径，见 placement.py）。

口径与红线：
- 全部复用 plan.py / pick_order.py / upgrade.py / placement.py /
  economy.py 已算好的口径，不另起一套评分；不调大模型、不联网、离线可跑。
- 资金预测用模板收入/模板升本价（PRTS 未给数字），basis 一律标 template；
  截图资金是捕获时剩余，与回合开始收入口径不同，差额先解释、不当作
  “预测错了”。
- 没有实际摆位记录的帧，站位只给最优摆位，不编一个“实际摆位”来对照。
- 玩家动作缺失的帧标 unknown，不猜他干了什么。
- R2 命根-ban 分歧与 L-G3 300 层主张不在本模块裁决（见 veteran.py）。

对局日志格式（examples/game_log_example.json）：
    {"game_id": ..., "source": ..., "provenance": ...,
     "frames": [{"round": 5, "snapshot": {...},
                 "player_action": {"kind": "buy", "target": "黑键"},
                 "actual_placement": {"0": "地灵", "1": "拉普兰德"},
                 "slots": [...]}, ...]}
  player_action.kind：buy / refresh / upgrade / hold / sell。
  frames 须按回合升序；资金对照要求截图在商店打开时、动作前捕获
  （示例日志按此口径衔接；真实日志若不是该口径，资金差额只作参考）。

用法：
    python3 replay.py examples/game_log_example.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from economy import buy_price, income, refresh_cost, upgrade_cost  # noqa: E402
from engine import decide, load_data  # noqa: E402
from pick_order import marginal_gain, rank_shop  # noqa: E402
from placement import (DEFAULT_SLOTS, _score_arrangement, best_placement,  # noqa: E402
                       placement_needs)
from upgrade import refresh_expected_gain, upgrade_options  # noqa: E402

ACTION_KINDS = ("buy", "refresh", "upgrade", "hold", "sell")


def engine_recommendation(snapshot: dict, data: dict) -> dict:
    """本帧引擎推荐动作：免费刷新 > 商店正收益买牌 > 升本 > 观望。

    与 assist.py 的高亮逻辑同口径（免费刷新先用、买牌按收益增量排），
    但这里返回的是可对照的动作结构，不是呈现层的高亮。
    """
    ranked = rank_shop(snapshot, data)
    free_n = int(snapshot.get("free_refreshes", 0))
    refresh = refresh_expected_gain(snapshot, data)
    if free_n > 0 and refresh["expected_gain"] > 0:
        return {"kind": "refresh", "target": None,
                "gain": refresh["expected_gain"],
                "text": f"免费刷新先用（成本 0，期望收益 {refresh['expected_gain']} 分）",
                "basis": "assumption"}
    pick = next((e for e in ranked
                 if e["ok"] and e["affordable"] and e["effective_gain"] > 0), None)
    if pick is not None:
        return {"kind": "buy", "target": pick["name"],
                "gain": pick["effective_gain"],
                "text": f"买 {pick['name']}（收益增量 {pick['gain']} 分，"
                        f"每资金 {pick['gain_per_fund']} 分）",
                "basis": pick["price_basis"]}
    up = upgrade_options(snapshot, data)
    if up["recommendation"].startswith("升本"):
        cost = next((o["cost"] for o in up["options"] if o["action"] == "升本"), None)
        value = next((o["expected_gain"] for o in up["options"]
                      if o["action"] == "升本"), 0.0)
        return {"kind": "upgrade", "target": None, "gain": value,
                "text": f"升本（{cost} 资金，{up['recommendation']}）",
                "basis": "template"}
    nxt = decide(snapshot, data)["next_action"]
    return {"kind": "hold", "target": None, "gain": 0.0,
            "text": nxt["action"], "basis": "engine"}


def _player_gain(snapshot: dict, action: dict, data: dict) -> dict:
    """玩家实际动作的期望收益（分），与引擎推荐放在同一口径下比。

    buy：该牌的收益增量；refresh：刷新期望收益；upgrade：升本价值；
    hold / sell：不直接产分，记 0 并注明（卖卡得资金不在盟约分里）。
    """
    kind = action.get("kind")
    if kind == "buy":
        target = action.get("target")
        shop = snapshot.get("operators", {}).get("shop", [])
        op = next((o for o in shop if o["name"] == target), None)
        if op is None:
            return {"gain": 0.0,
                    "note": f"买的目标 {target} 不在当前商店里，"
                            "可能是识别/记录误差，收益记 0"}
        mg = marginal_gain(snapshot, data, op)
        return {"gain": mg["effective_gain"],
                "note": f"买 {target}：收益增量 {mg['gain']} 分"
                        + (f"，含晋升奖励期望 {mg['promotion_reward']['value']} 分"
                           if mg.get("promotion_reward") else "")}
    if kind == "refresh":
        r = refresh_expected_gain(snapshot, data)
        return {"gain": r["expected_gain"],
                "note": f"刷新：期望收益 {r['expected_gain']} 分"
                        f"（摸到有用牌概率 {r['prob_useful']}）"}
    if kind == "upgrade":
        up = upgrade_options(snapshot, data)
        value = next((o["expected_gain"] for o in up["options"]
                      if o["action"] == "升本"), 0.0)
        return {"gain": value, "note": f"升本：期望收益 {value} 分（假设口径）"}
    if kind == "hold":
        return {"gain": 0.0, "note": "观望：不直接产分"}
    if kind == "sell":
        return {"gain": 0.0, "note": "卖卡：得资金，不直接产盟约分"}
    return {"gain": 0.0, "note": f"未知动作 {kind!r}，收益记 0"}


def _action_cost(snapshot: dict, action: dict, data: dict) -> dict:
    """玩家动作花的资金（模板价/已确认价），用于资金账重建。"""
    econ = data.get("economy")
    kind = action.get("kind")
    if kind == "buy":
        target = action.get("target")
        shop = snapshot.get("operators", {}).get("shop", [])
        op = next((o for o in shop if o["name"] == target), None)
        if op is None:
            return {"cost": None, "basis": "unknown", "note": "目标不在商店，无法计价"}
        bp = buy_price(target, int(op.get("tier", 1)), econ)
        return {"cost": bp["price"], "basis": bp["basis"], "note": bp["note"]}
    if kind == "refresh":
        free_n = int(snapshot.get("free_refreshes", 0))
        return {"cost": 0 if free_n > 0 else refresh_cost(econ),
                "basis": "prts", "note": "免费刷新" if free_n > 0 else "手动刷新 1 资金"}
    if kind == "upgrade":
        level = int(snapshot.get("shop_level", 1))
        uc = upgrade_cost(level, 0, econ)
        return {"cost": uc.get("cost"), "basis": uc.get("basis"),
                "note": uc.get("note", "")}
    if kind == "sell":
        return {"cost": None, "basis": "prts",
                "note": "卖卡是得资金不是花钱，资金账里记收入不记支出"}
    return {"cost": 0, "basis": "prts", "note": "观望/未知动作不花钱"}


def _missed_in_frame(snapshot: dict, action: dict, ranked: list[dict]) -> list[dict]:
    """本帧错过的牌：商店里有正收益、买得起、玩家这回合没买的牌。"""
    bought = action.get("target") if action.get("kind") == "buy" else None
    missed = []
    for e in ranked:
        if not (e["ok"] and e["affordable"] and e["effective_gain"] > 0):
            continue
        if e["name"] == bought:
            continue
        on_field = {o["name"] for o in
                    snapshot.get("operators", {}).get("on_field", [])}
        missed.append({
            "name": e["name"], "gain": e["effective_gain"],
            "price": e["price"], "price_basis": e["price_basis"],
            "note": "场上已有同名，买下为第 2 张"
                    if e["name"] in on_field else "商店正收益牌，玩家本回合没买",
        })
    return missed


def _placement_report(frame: dict, snapshot: dict, data: dict) -> dict:
    """站位效果：实际摆位 vs 最优摆位（摆位分口径）。

    没有 actual_placement 记录时只给最优摆位，不编实际摆位。
    """
    slots = frame.get("slots") or [dict(s) for s in DEFAULT_SLOTS]
    best = best_placement(snapshot, data, slots)
    out = {"best": best["best"], "second_best": best["second_best"],
           "swap_loss": best["swap_loss"],
           "slots_basis": best["slots_basis"]}
    actual = frame.get("actual_placement")
    if actual is None:
        out["status"] = "not_recorded"
        out["note"] = "本帧未记录实际摆位，只给最优摆位，无法对照站位效果"
        return out
    assign = {int(k): v for k, v in actual.items()}
    needs = {op["name"]: placement_needs(op, data)
             for op in snapshot.get("operators", {}).get("on_field", [])}
    unknown = [n for n in assign.values() if n not in needs]
    if unknown:
        out["status"] = "unknown_operator"
        out["note"] = f"实际摆位里有场上没有的干员：{unknown}，无法评分"
        return out
    score, unmet = _score_arrangement(assign, needs, slots)
    best_score = best["best"]["score"] if best["best"] else 0.0
    out["status"] = "compared"
    out["actual"] = {"placement": assign, "score": score, "unmet": unmet}
    out["loss_points"] = round(best_score - score, 2)
    out["note"] = ("实际摆位与最优摆位同分" if score >= best_score
                   else f"实际摆位比最优少 {round(best_score - score, 2)} 摆位分，"
                        "主要损失见 unmet（击倒触发/身前身后/对空条件）")
    return out


def replay_frame(frame: dict, data: dict) -> dict:
    """复盘一帧：引擎推荐 vs 玩家动作 + 错过的牌 + 站位 + 资金账。"""
    snapshot = frame["snapshot"]
    action = dict(frame.get("player_action") or {})
    kind = action.get("kind")
    if kind not in ACTION_KINDS:
        action = {"kind": "unknown", "target": action.get("target")}
    ranked = rank_shop(snapshot, data)
    rec = engine_recommendation(snapshot, data)
    pgain = _player_gain(snapshot, action, data)
    cost = _action_cost(snapshot, action, data)
    funds = int(snapshot.get("funds", 0))
    remaining = (funds - cost["cost"]) if cost["cost"] is not None else None
    match = (action.get("kind") == rec["kind"]
             and action.get("target") == rec["target"])
    gain_lost = round(max(0.0, rec["gain"] - pgain["gain"]), 2)
    decided = decide(snapshot, data)
    top = decided["ranking"][0]
    return {
        "round": int(snapshot.get("round", frame.get("round", 0))),
        "engine_top_covenant": top["covenant"],
        "engine_top_score": top["score"],
        "engine_top_verdict": top["verdict"],
        "engine_recommendation": rec,
        "player_action": action,
        "player_gain": pgain["gain"],
        "player_gain_note": pgain["note"],
        "match": match,
        "gain_lost": gain_lost,
        "verdict": ("合拍" if match else
                    ("分歧：玩家动作收益低于引擎推荐" if gain_lost > 0
                     else "分歧：动作不同但收益相同")),
        "missed_cards": _missed_in_frame(snapshot, action, ranked),
        "placement": _placement_report(frame, snapshot, data),
        "funds": {"funds_at_capture": funds,
                  "spent_this_frame": cost["cost"],
                  "spent_basis": cost["basis"],
                  "remaining_after_action": remaining,
                  "spent_note": cost["note"]},
        "notes": ([f"玩家动作未知（{action.get('kind')}），本帧只给引擎推荐"]
                  if action.get("kind") == "unknown" else []),
    }


def _funds_report(frames: list[dict], data: dict) -> dict:
    """资金对照：模板收入预测 vs 下一帧实测资金 + 升本回合预测 vs 实际。

    预测口径：每回合资金清零（坎诺特除外），下回合开始可用资金 =
    模板收入（+ 坎诺特结余，结余未知时标 unknown）。
    实测口径：下一帧截图时的资金。两帧截图若都在商店打开时、动作前
    捕获，差额应为 0；差额不为 0 先按“截图前已花钱/口径不同”解释，
    不直接判预测错。
    """
    econ = data.get("economy")
    transitions = []
    for a, b in zip(frames, frames[1:]):
        snap_a, snap_b = a["snapshot"], b["snapshot"]
        nxt = int(snap_b.get("round", 0))
        strategy = snap_a.get("command")
        if strategy == "坎诺特":
            predicted, basis = None, "unknown"
            note = "坎诺特局：结余继承，上一回合结束资金未知，无法预测下回合开始资金"
        else:
            inc = income(nxt, data=econ)
            predicted, basis = inc["income"], inc["basis"]
            note = inc["note"]
        actual = int(snap_b.get("funds", 0))
        transitions.append({
            "from_round": int(snap_a.get("round", 0)), "to_round": nxt,
            "predicted_start_funds": predicted, "actual_funds": actual,
            "diff": (actual - predicted) if predicted is not None else None,
            "basis": basis, "note": note,
        })
    first = frames[0]["snapshot"]
    up = upgrade_options(first, data)
    predicted_round = next((o["earliest_round"] for o in up["options"]
                            if o["action"] == "升本"), None)
    actual_round = None
    for a, b in zip(frames, frames[1:]):
        if int(b["snapshot"].get("shop_level", 0)) > int(a["snapshot"].get("shop_level", 0)):
            actual_round = int(b["snapshot"].get("round", 0))
            break
    return {
        "transitions": transitions,
        "earliest_upgrade": {
            "predicted_round": predicted_round,
            "actual_round": actual_round,
            "match": predicted_round == actual_round,
            "note": ("升本回合预测与实际一致" if predicted_round == actual_round
                     else ("日志内未升本" if actual_round is None
                           else f"实际第 {actual_round} 回合升本，"
                                f"预测第 {predicted_round} 回合："
                                "玩家先花了钱买牌/刷新，升本顺延")),
            "basis": "template",
        },
    }


def _cumulative_missed(frame_reports: list[dict], frames: list[dict]) -> list[dict]:
    """整局错过的牌：出现过、有正收益、当帧没买、之后也没再出现的牌。"""
    seen: dict[str, dict] = {}
    bought: set[str] = set()
    for rep, frame in zip(frame_reports, frames):
        rnd = rep["round"]
        for m in rep["missed_cards"]:
            prev = seen.get(m["name"])
            seen[m["name"]] = {
                "name": m["name"],
                "max_gain": max(m["gain"], prev["max_gain"]) if prev else m["gain"],
                "first_seen_round": prev["first_seen_round"] if prev else rnd,
                "last_seen_round": rnd,
                "price": m["price"],
                "note": m["note"],
            }
        if frame.get("player_action", {}).get("kind") == "buy":
            bought.add(frame["player_action"].get("target"))
    last_round = frame_reports[-1]["round"]
    out = []
    for name, info in seen.items():
        if name in bought:
            continue
        if info["last_seen_round"] == last_round:
            # 最后一帧还在商店里：本局结束时仍可买，不算错过，标待定。
            info = {**info, "status": "still_in_shop_at_end",
                    "note": info["note"] + "；日志结束时仍在商店，不算彻底错过"}
            out.append(info)
        else:
            out.append({**info, "status": "missed",
                        "note": info["note"] + "；之后商店再没出现过"})
    out.sort(key=lambda e: (-e["max_gain"], e["name"]))
    return out


def replay_game(log: dict, data: dict | None = None) -> dict:
    """复盘入口：输入一局日志，输出复盘报告。"""
    data = data or load_data()
    if not isinstance(log, dict) or not log.get("frames"):
        raise ValueError("对局日志须含非空 frames 列表")
    frames = log["frames"]
    for i, frame in enumerate(frames):
        if not isinstance(frame, dict) or "snapshot" not in frame:
            raise ValueError(f"第 {i} 帧缺少 snapshot")
    frame_reports = [replay_frame(f, data) for f in frames]
    missed = _cumulative_missed(frame_reports, frames)
    funds = _funds_report(frames, data)
    compared = [r for r in frame_reports
                if r["placement"]["status"] == "compared"]
    total_loss = round(sum(r["placement"].get("loss_points", 0.0)
                           for r in compared), 2)
    worst = None
    if compared:
        worst = max(compared, key=lambda r: r["placement"].get("loss_points", 0.0))
    return {
        "game_id": log.get("game_id"),
        "source": log.get("source"),
        "provenance": log.get("provenance"),
        "frames": frame_reports,
        "summary": {
            "frames": len(frames),
            "matched": sum(1 for r in frame_reports if r["match"]),
            "diverged": sum(1 for r in frame_reports if not r["match"]),
            "gain_lost_total": round(sum(r["gain_lost"] for r in frame_reports), 2),
            "missed_cards": missed,
            "funds": funds,
            "placement": {
                "frames_with_actual": len(compared),
                "frames_total": len(frames),
                "total_loss_points": total_loss,
                "worst_frame_round": worst["round"] if worst else None,
                "worst_loss_points": (worst["placement"].get("loss_points")
                                      if worst else None),
                "note": "站位损失按摆位分口径，不是盟约分；"
                        "分差小说明摆法不敏感，优先保拿法",
            },
        },
        "unknowns": [
            "资金预测用模板收入/模板升本价（PRTS 未给数字），basis=template。",
            "站位损失只算已记录实际摆位的帧；未记录的帧不编实际摆位。",
            "错过的牌只按引擎收益增量算；玩家为守场/过渡主动放弃的牌，"
            "复盘里仍会列出，须结合当时战力看，不直接判错。",
        ],
    }


def main() -> int:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("examples/game_log_example.json")
    log = json.loads(path.read_text(encoding="utf-8"))
    print(json.dumps(replay_game(log), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
