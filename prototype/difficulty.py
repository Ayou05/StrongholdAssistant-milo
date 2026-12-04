"""用户实战观察建模（T4）——全部是待验证假设，不当事实写进数据。

来源：用户 2026-12-04 实战口述 + 访谈 U071-U072。
每项输出都带 basis="user_observation_unverified" 与 confidence，
引擎只在“假设成立时”的分支里用它，不许把它当 PRTS 事实计分。
"""
from __future__ import annotations

import json
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"


def _load(name: str) -> dict:
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


def early_air_risk(level: int, round_no: int) -> dict:
    """前期对空风险（用户观察，未验证）。

    - N10 以下：前期多为地面怪，很少出对空。
    - N14/N15：第 1-2 回合就塞飞天无人机，很难受。
    - N10-N13：第 1-2 回合对空风险未知，标 unknown 不猜。
    """
    base = {"basis": "user_observation_unverified",
            "note": "用户 2026-12-04 实战口述，未经录像统计验证；"
                    "PRTS 敌人波次表未建模"}
    if level >= 14 and round_no <= 2:
        return {**base, "level": level, "round": round_no,
                "air_threat": "high",
                "detail": f"N{level} 第 {round_no} 回合：用户观察到前期塞飞天无人机，"
                          "前期无对空会很难受",
                "confidence": 0.5}
    if level < 10:
        return {**base, "level": level, "round": round_no,
                "air_threat": "low",
                "detail": f"N{level} 前期多为地面怪，很少出对空",
                "confidence": 0.5}
    return {**base, "level": level, "round": round_no,
            "air_threat": "unknown",
            "detail": f"N{level} 第 {round_no} 回合前期对空情况未知，"
                      "不猜，按无对空威胁处理但降置信度",
            "confidence": 0.3}


def anti_air_gap(snapshot: dict, data: dict | None = None) -> dict:
    """前期对空缺口检查。

    对空能力不在 PRTS 干员数据库里：快照里若带 can_hit_air 标记
    （识别层补），按标记算；没带则返回 unknown，绝不凭“看着像输出”
    就断言某人能打飞机。
    """
    ops = snapshot.get("operators", {}).get("on_field", []) + \
        snapshot.get("operators", {}).get("bench", [])
    flagged = [op["name"] for op in ops if op.get("can_hit_air") is True]
    unflagged = [op["name"] for op in ops if "can_hit_air" not in op]
    if unflagged and not flagged:
        return {"status": "unknown",
                "detail": "快照未带 can_hit_air 标记，对空能力无法判断；"
                          "不要凭印象断言缺口",
                "air_operators": [], "confidence": 0.3,
                "basis": "user_observation_unverified"}
    if flagged:
        return {"status": "ok", "detail": f"场上有对空干员：{flagged}",
                "air_operators": flagged, "confidence": 0.8,
                "basis": "snapshot_flag"}
    return {"status": "gap",
            "detail": "场上已标记干员均无对空能力；若本回合有飞天敌人，"
                      "会漏怪或拖超时",
            "air_operators": [], "confidence": 0.8,
            "basis": "snapshot_flag"}


def difficulty_curve(level: int) -> dict:
    """难度爬升曲线（定性，未建模数值）。

    用户观察：难度爬升快，前几回合好打、后面越来越难；
    高难度下高层数干员即使没被 ban 也很难拿到（抽卡概率是否被改，
    待录像统计验证）。PRTS 没有敌人波次数值表，所以这里只给
    定性曲线 + 待验证清单，不编波次数字。
    """
    return {
        "level": level,
        "shape": "前几回合平缓、之后快速爬升（用户观察）",
        "hard_to_draw_high_tier": {
            "claim": "高难度下高层数干员即使没被 ban 也很难拿到",
            "status": "unverified",
            "verify_by": "B 站录像统计：同难度同本数下高阶卡出现率 vs 低难度对照",
        },
        "early_stacking_hard": {
            "claim": "前期拿不到人时，大盟约 / 小盟约叠层都不好做",
            "status": "unverified",
            "implication": "开局抓人顺序应优先保证本家 3 人激活，而非先追高阶核心",
        },
        "basis": "user_observation_unverified",
        "confidence": 0.5,
    }


def synthesis_vs_upgrade(snapshot: dict, data: dict,
                         pick_gain_fn=None) -> dict:
    """五本合成 vs 升六本（访谈 U071-U072，用户高难实战经验）。

    PRTS 已确认的确定账（帮助 v2：干员的获得与精锐化）：
    晋升后商店临时刷新 3 名高于调度中心等级 1 阶（最多 6 阶）的干员，
    调度资金消耗变为 0，购买其中 1 个后退出临时状态。
    也就是说：五本时凑齐第三张晋升，免费三选一拿一张六阶。

    本函数只算眼前确定的账：
    - 合成账：第三张到手即晋升 + 免费六阶三选一（价值 = 三选一里
      最好的那张的收益增量，调用方传 pick_gain_fn 算；没传则标 unknown）。
    - 升本账：升六本的资金（economy 模板价，标 template）+ 之后每回合
      才能刷六阶商店。
    长期卡五本是否更优：PRTS 没给三选一与常规商店的可靠命中率，
    15% 只是“20 名六阶等概率不重复抽”的示例算式，不能当真实出率，
    所以结论一律是“未验证，需实局样本”，不默认推荐。
    """
    from economy import upgrade_cost, buy_price
    econ = data.get("economy") or _load("economy.json")
    level = int(snapshot.get("shop_level", 1))
    up = upgrade_cost(level, 0, econ)
    # 五本晋升奖励：三名高于本级 1 阶的干员免费选 1 名。
    reward_tier = min(level + 1, 6)
    reward_value = None
    if pick_gain_fn is not None:
        reward_value = pick_gain_fn(snapshot, data, reward_tier)
    return {
        "shop_level": level,
        "synthesis_reward_tier": reward_tier,
        "synthesis_reward": {
            "rule": "晋升后临时刷新 3 名高于本级 1 阶干员，购买其中 1 个免费",
            "rule_source": "PRTS 帮助 v2（干员的获得与精锐化），已确认",
            "best_of_three_gain": reward_value,
            "note": "三选一价值需调用方按收益增量算；未算时为 unknown",
        },
        "upgrade_to_next": {
            "cost": up.get("cost"), "basis": up.get("basis"),
            "note": "升本价为模板（PRTS 未给初始需求数），只作对照",
        },
        "verdict": "unverified",
        "verdict_note": "眼前确定的账如上；长期卡五本是否更优未验证："
                        "PRTS 没给三选一与常规商店的可靠命中率，"
                        "15% 只是示例算式，不能当真实出率；"
                        "需实局样本验证，不默认推荐",
        "basis": "user_hypothesis_u071_u072",
        "confidence": 0.4,
    }
