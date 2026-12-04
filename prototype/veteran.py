"""5 组高难局面老玩家对照（T6，档 A 产品化）。

每组对照 = 老玩家打法（来源写清） vs 引擎在同一局面上的结论，
结论分四档：
- agree：引擎结论与老玩家打法一致（数字附后）；
- agree_with_caveat：方向一致，细节有出入（出入写清）；
- diverge：引擎结论与老玩家打法不一致（分歧写清，不擅自改引擎）；
- gap / needs_human_review：引擎算不出来 / 证据不够，须人工裁决。

冻结项（本模块只记录、不改）：
- V2（R2 命根-ban 分歧）：一页纸旧版“谢拉格进别碰” vs 引擎 48.8 分
  “勉强能打”，是否把命根-ban 写成引擎规则，待 PRTS/实战裁决。
- V5（L-G3 300 层长线主张）：3 回合投影够不到 300 层，长线证据缺失，
  待人工裁决。

对照局面全部取自已有材料，不新编对局：
- V1：R4（用户实战口述 N14/N15 前期无人机）
- V2：R2（replay_cases.json，一页纸旧版结论）
- V3：R3（设计稿节奏讨论：炎速本摸高星核心）
- V4：R5（访谈 U071-U072 五本合成假设）
- V5：L-G3（VGTip 精灵迅混流，300 层主张）

用法：
    python3 veteran.py                 # 打印对照 JSON
    python3 veteran.py --write         # 再写出 veteran_cases.json
离线、零依赖、零大模型调用；分数全部由引擎实时算出，不写死。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from difficulty import synthesis_vs_upgrade  # noqa: E402
from engine import decide, load_data  # noqa: E402
from pick_order import best_of_three, rank_shop  # noqa: E402
from plan import plan  # noqa: E402

HERE = Path(__file__).parent


def _load_cases() -> list[dict]:
    return json.loads((HERE / "replay_cases.json").read_text(encoding="utf-8"))


def _load_verdicts() -> dict:
    verdicts = json.loads(
        (HERE / "learning" / "verdicts.json").read_text(encoding="utf-8"))
    return {v["guide_id"]: v for v in verdicts}


def _case(cases: list[dict], case_id: str) -> dict:
    return next(c for c in cases if c["id"] == case_id)


def _v1_n14_drones(cases: list[dict], data: dict) -> dict:
    """V1：N14/N15 前期无人机。老玩家：前期第 1-2 回合就塞飞天无人机，
    没对空很难受。引擎：难度检查能标 high，但 decide() 在单卡开局上
    给不出可打路线，对空也不进盟约分。"""
    snap = _case(cases, "R4")["snapshot"]
    planned = plan(snap, data)
    decided = planned["decide"]
    playable = [r for r in decided["ranking"] if r["verdict"] != "别碰"]
    return {
        "id": "V1",
        "title": "N14/N15 前期飞天无人机",
        "source": "用户 2026-12-04 实战口述（replay_cases.json R4）",
        "veteran_play": "N14/N15 第 1-2 回合就塞飞天无人机，前期没对空"
                        "很难受；低难（N10 以下）前期多为地面怪，很少出对空。",
        "engine": {
            "early_air_risk": planned["difficulty"]["early_air_risk"],
            "anti_air_gap": planned["difficulty"]["anti_air_gap"],
            "playable_covenants": len(playable),
            "top": decided["ranking"][0]["covenant"],
            "top_score": decided["ranking"][0]["score"],
            "next_action": decided["next_action"]["action"],
        },
        "verdict": "gap",
        "verdict_note": "引擎能标出前期对空风险 high（用户观察口径，"
                        "置信度 0.5，未验证），但单卡开局下 decide() "
                        "给不出可打路线（全部 0 分），对空能力也不进"
                        "盟约分；老玩家的“优先补对空”引擎算不出来，"
                        "不是引擎证伪了它，是缺口：对空未建模。",
        "frozen": False,
    }


def _v2_sherag_ban(cases: list[dict], data: dict) -> dict:
    """V2：谢拉格 ban 精准+投资人。老玩家（一页纸旧版）：进别碰。
    引擎：48.8 分勉强能打。分歧冻结，不动。"""
    case = _case(cases, "R2")
    snap = case["snapshot"]
    decided = decide(snap, data)
    entry = next(r for r in decided["ranking"] if r["covenant"] == "谢拉格")
    ranked = rank_shop(snap, data)
    return {
        "id": "V2",
        "title": "谢拉格 ban 精准 + 投资人",
        "source": "一页纸速查实测结论（2026-11-29）vs 本引擎，"
                  "见 replay_cases.json R2 discrepancy",
        "veteran_play": "ban 精准 + 投资人后，谢拉格命根小盟约被禁，"
                        "直接判别碰，不打。",
        "engine": {
            "sherag_score": entry["score"],
            "sherag_verdict": entry["verdict"],
            "sherag_layers_projected_3r": entry["layers_projected_3r"],
            "sherag_reasons": entry["reasons"],
            "top_pick": ranked[0]["name"] if ranked else None,
            "top_pick_gain": ranked[0]["effective_gain"] if ranked else None,
            "next_action": decided["next_action"]["action"],
        },
        "verdict": "diverge",
        "verdict_note": "分歧点：旧版“命根小盟约被 ban 直接判死”是它自己"
                        "的启发式，未进引擎；按 PRTS 禁令规则，雪猎的"
                        "核心是谢拉格，禁精准不让它离池，凛御银灰的叠层"
                        "上限提升也不依赖投资人激活，引擎按公式算出 "
                        "48.8 分勉强能打。是否把命根-ban 写成引擎规则，"
                        "待 PRTS/实战裁决，本模块不改引擎、不改数据。",
        "frozen": True,
        "frozen_note": "R2 命根-ban 分歧冻结，等 PRTS/实战裁决。",
    }


def _v3_yan_rush(cases: list[dict], data: dict) -> dict:
    """V3：炎速本。老玩家：低星多分布均衡，核心夕/烛煌在高星，
    要速本摸高星核心。引擎：先买风絮凑 3 人激活，升本最早第 2 回合，
    但升本价值模型只算下一级最好那张的摸到概率，本局算出 0。"""
    snap = _case(cases, "R3")["snapshot"]
    planned = plan(snap, data)
    decided = planned["decide"]
    entry = next(r for r in decided["ranking"] if r["covenant"] == "炎")
    ranked = rank_shop(snap, data)
    up = planned["upgrade_options"]
    upgrade_opt = next(o for o in up["options"] if o["action"] == "升本")
    cores = {n: data["operators"][n]["tier"] for n in ("夕", "烛煌")}
    return {
        "id": "V3",
        "title": "炎速本摸高星核心",
        "source": "设计稿节奏讨论（replay_cases.json R3）：炎一星拜松、"
                  "二星矩，核心夕/烛煌在高星",
        "veteran_play": "炎低星牌多、分布均衡，但核心夕/烛煌在高星，"
                        "所以要速本摸高星核心。",
        "engine": {
            "yan_score": entry["score"],
            "yan_verdict": entry["verdict"],
            "top_pick": ranked[0]["name"] if ranked else None,
            "top_pick_gain": ranked[0]["effective_gain"] if ranked else None,
            "second_pick": ranked[1]["name"] if len(ranked) > 1 else None,
            "second_pick_gain": (ranked[1]["effective_gain"]
                                 if len(ranked) > 1 else None),
            "earliest_upgrade_round": upgrade_opt["earliest_round"],
            "upgrade_value": upgrade_opt["expected_gain"],
            "core_tiers": cores,
            "next_action": decided["next_action"]["action"],
        },
        "verdict": "agree_with_caveat",
        "verdict_note": "方向一致：引擎也先买风絮凑炎 3 人激活（+13.4 分），"
                        "且升本最早第 2 回合（模板价）；出入在升本价值："
                        "引擎的升本价值模型只算“下一级最好那张 x 一次刷新"
                        "摸到它的概率”，本局算出 0.0 分，所以推荐是买人"
                        "不是升本——它不会为“摸夕/烛煌”这个远期目标单独"
                        "加分。速本的长期价值是否被低估，待录像样本验证。",
        "frozen": False,
    }


def _v4_synthesis(cases: list[dict], data: dict) -> dict:
    """V4：五本合成 vs 硬升六本。老玩家（访谈 U071-U072）：卡五本做进阶，
    拿比本数高一级的免费奖励干员，可能比硬升六本刷高阶核心更划算。
    引擎：确定账算得出，长期是否更优未验证。"""
    snap = _case(cases, "R5")["snapshot"]
    synth = synthesis_vs_upgrade(
        snap, data, lambda s, d, t: best_of_three(s, d, t)["value"])
    up = plan(snap, data)["upgrade_options"]
    upgrade_opt = next(o for o in up["options"] if o["action"] == "升本")
    return {
        "id": "V4",
        "title": "五本卡合成 vs 硬升六本",
        "source": "访谈 U071-U072（用户高难实战经验，要求计算验证）",
        "veteran_play": "比起硬升六本，卡在五本做干员进阶，拿比本数高一级"
                        "（最高六级）的免费奖励干员更划算；硬刷高阶核心"
                        "出率很低，有时刷一整局都拿不到。",
        "engine": {
            "synthesis_reward_tier": synth["synthesis_reward_tier"],
            "synthesis_best_of_three_gain": synth["synthesis_reward"]["best_of_three_gain"],
            "upgrade_cost": synth["upgrade_to_next"]["cost"],
            "upgrade_cost_basis": synth["upgrade_to_next"]["basis"],
            "earliest_upgrade_round": upgrade_opt["earliest_round"],
            "verdict": synth["verdict"],
        },
        "verdict": "needs_human_review",
        "verdict_note": "确定账双方一致：晋升后临时刷新 3 名高于本级 1 阶"
                        "干员免费选 1 名（PRTS 帮助 v2 已确认），升六本"
                        "模板价 13、最早第 8 回合；但长期卡五本是否更优"
                        "引擎算不出来——PRTS 没给三选一与常规商店的可靠"
                        "命中率，15% 只是示例算式，不能当真实出率，需实局"
                        "样本验证，不默认推荐。",
        "frozen": False,
    }


def _v5_300_layers(verdicts: dict) -> dict:
    """V5：300 层长线主张。老玩家（L-G3）：莱塔尼亚后期容易上 300 层，
    13 回合 200 多层可打 Boss。引擎：3 回合上限投影 24 层。冻结，不动。"""
    v = verdicts["L-G3"]
    ev = v["evidence"]
    return {
        "id": "V5",
        "title": "莱塔尼亚后期上 300 层",
        "source": "VGTip《何以卫？精灵迅混流玩法》（L-G3，"
                  "learning/verdicts.json）",
        "veteran_play": "莱塔尼亚后期叠层很快，容易上 300 层，"
                        "13 回合 200 多层可打 Boss。",
        "engine": {
            "engine_top": ev["engine_top"],
            "engine_top_score": ev["engine_top_score"],
            "main_layers_projected_3r": ev["main_layers_projected_3r"],
            "main_verdict": ev["main_verdict"],
            "next_action": ev["next_action"],
        },
        "verdict": "needs_human_review",
        "verdict_note": "开局部分算对（莱塔尼亚 78 分值得打），但 300 层"
                        "主张在 3 回合上限投影（24 层）内够不到；引擎不"
                        "做长线投影，长线部分须人工裁决或补长线证据。"
                        "本模块不动 L-G3 的裁决（needs_human_review），"
                        "不把它写进可展示结论区。",
        "frozen": True,
        "frozen_note": "L-G3 300 层主张冻结，等 PRTS/实战裁决。",
    }


def compare_all(data: dict | None = None) -> dict:
    """5 组高难局面老玩家对照（分数实时算出，不写死）。"""
    data = data or load_data()
    cases = _load_cases()
    verdicts = _load_verdicts()
    compared = [
        _v1_n14_drones(cases, data),
        _v2_sherag_ban(cases, data),
        _v3_yan_rush(cases, data),
        _v4_synthesis(cases, data),
        _v5_300_layers(verdicts),
    ]
    counts: dict[str, int] = {}
    for c in compared:
        counts[c["verdict"]] = counts.get(c["verdict"], 0) + 1
    return {
        "cases": compared,
        "frozen": [c["id"] for c in compared if c.get("frozen")],
        "summary": {
            "total": len(compared),
            "by_verdict": counts,
            "note": "agree/agree_with_caveat 可进结论区参考；"
                    "diverge / gap / needs_human_review 不进结论区，"
                    "只作对照记录；冻结项（V2、V5）等 PRTS/实战裁决，"
                    "本模块不改引擎、不改数据。",
        },
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="5 组高难局面老玩家对照（离线）")
    ap.add_argument("--write", action="store_true",
                    help="再把对照写出 veteran_cases.json")
    args = ap.parse_args()
    result = compare_all()
    if args.write:
        out = HERE / "veteran_cases.json"
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        print(f"已写出：{out}", file=sys.stderr)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
