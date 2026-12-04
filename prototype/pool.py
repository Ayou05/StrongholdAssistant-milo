"""共享卡池与摸卡概率模型（T4）。

口径（必须先读）：
- PRTS 没有给出“每名干员共享池里有几份”与“几本出几阶”的数字。
  本模块所有概率都建立在**调用方显式给出的池子**上；
  默认池子只是一个可复算的假设（见 DEFAULT_COPIES 与
  TIER_ELIGIBILITY），每处输出都带 basis 标签，绝不冒充 PRTS。
- 抽取按共享池不放回算：超几何分布，math.comb 精确算，不用蒙特卡洛。
- 干员离池过滤按 PRTS 帮助 v2 的禁令规则：
  全部核心盟约被禁，或无核心时全部非核心盟约被禁，则离池；
  协防干员 / 独行 / 绝技永不被禁。

离线、零依赖、零大模型调用。
"""
from __future__ import annotations

import math

# 默认假设：每名干员在共享池里 1 份（最保守口径：只算“这名干员
# 还剩没被拿走的份数”时不夸大）。调用方可传 copies 覆盖。
DEFAULT_COPIES = 1

# 默认假设：几本能出几阶（社区自走棋类通用口径，未在 PRTS 核实）。
# 调用方可传 tier_eligibility 覆盖；输出一律标 assumption。
TIER_ELIGIBILITY = {
    1: {1, 2},
    2: {1, 2, 3},
    3: {1, 2, 3, 4},
    4: {1, 2, 3, 4, 5},
    5: {1, 2, 3, 4, 5, 6},
    6: {1, 2, 3, 4, 5, 6},
}

NEVER_BANNED_MINORS = {"协防", "独行", "绝技"}


def _banned_majors(snapshot: dict) -> set[str]:
    return {c for c, e in snapshot.get("majors", {}).items()
            if e.get("status") == "banned"}


def _banned_minors(snapshot: dict) -> set[str]:
    return set(snapshot.get("minors_banned", []))


def in_pool(name: str, snapshot: dict, data: dict) -> tuple[bool, str]:
    """该干员是否还在共享池里（PRTS 禁令规则）。

    核心盟约 = major_covenants；非核心 = minor_covenants。
    全部核心被禁 → 离池；无核心时全部非核心被禁 → 离池。
    协防 / 独行 / 绝技成员永不被禁（其所属小盟约不计入被禁判断）。
    """
    rec = data.get("operators", {}).get(name)
    if not rec:
        return False, f"{name} 不在 operators.json 全量名单里"
    majors = set(rec.get("major_covenants", []))
    minors = set(rec.get("minor_covenants", [])) - NEVER_BANNED_MINORS
    banned_maj = _banned_majors(snapshot)
    banned_min = _banned_minors(snapshot)
    if majors:
        if majors <= banned_maj:
            return False, f"{name} 全部核心盟约被禁（{sorted(majors)}），离池"
        return True, ""
    if minors and minors <= banned_min:
        return False, f"{name} 无核心盟约且全部非核心盟约被禁，离池"
    return True, ""


def build_pool(snapshot: dict, data: dict, copies: int = DEFAULT_COPIES,
               tier_eligibility: dict | None = None) -> dict:
    """按快照建剩余共享池：{干员名: 剩余份数}。

    排除：已被拿走的（场上 + 整备区 + 当前商店已抽出的）、
    按禁令规则离池的、等阶超出本级可出现范围的。
    返回 {"pool": {...}, "total": int, "basis": ..., "excluded": [...]}。
    """
    elig = tier_eligibility or TIER_ELIGIBILITY
    level = int(snapshot.get("shop_level", 1))
    allowed_tiers = elig.get(level, {1, 2, 3, 4, 5, 6})
    owned: dict[str, int] = {}
    for where in ("on_field", "bench", "shop"):
        for op in snapshot.get("operators", {}).get(where, []):
            owned[op["name"]] = owned.get(op["name"], 0) + 1
    pool: dict[str, int] = {}
    excluded: list[str] = []
    for name, rec in data.get("operators", {}).items():
        if rec.get("tier") not in allowed_tiers:
            excluded.append(f"{name}：等阶 {rec.get('tier')} 不在本级可出现范围")
            continue
        ok, reason = in_pool(name, snapshot, data)
        if not ok:
            excluded.append(f"{name}：{reason}")
            continue
        left = copies - owned.get(name, 0)
        if left > 0:
            pool[name] = left
        else:
            excluded.append(f"{name}：已被拿完（池内 {copies} 份）")
    return {"pool": pool, "total": sum(pool.values()),
            "basis": "assumption",
            "basis_note": f"每名干员默认 {copies} 份、等阶范围按假设表，"
                          "PRTS 未给出池子数字；调用方可传 copies / "
                          "tier_eligibility 覆盖",
            "excluded": excluded}


def prob_at_least_one(pool_total: int, target_copies: int, slots: int) -> float:
    """不放回抽 slots 张，至少抽到 1 张目标牌的概率（超几何分布精确值）。

    pool_total：池子总份数；target_copies：目标牌剩余份数；
    slots：一次商店栏位数。
    """
    if target_copies <= 0 or slots <= 0 or pool_total <= 0:
        return 0.0
    if slots >= pool_total:
        return 1.0
    no_hit = math.comb(pool_total - target_copies, slots) / math.comb(pool_total, slots)
    return round(1.0 - no_hit, 4)


def prob_any_member(pool: dict, members: list[str], slots: int) -> float:
    """一次商店至少抽到 members 中任意一名的概率。"""
    total = sum(pool.values())
    target = sum(pool.get(m, 0) for m in members)
    return prob_at_least_one(total, target, slots)


def prob_specific(pool: dict, name: str, slots: int) -> float:
    """一次商店至少抽到指定单卡的概率。"""
    return prob_at_least_one(sum(pool.values()), pool.get(name, 0), slots)


def cumulative_probability(per_refresh: float, refreshes: int) -> float:
    """refreshes 次刷新内至少命中一次的累计概率（每次独立刷新、池子近似不变）。"""
    if per_refresh <= 0 or refreshes <= 0:
        return 0.0
    if per_refresh >= 1.0:
        return 1.0
    return round(1.0 - (1.0 - per_refresh) ** refreshes, 4)


def expected_rounds_to_hit(per_refresh: float) -> float | None:
    """按每刷新命中概率，期望第几次刷新命中（几何分布期望 1/p）。"""
    if per_refresh <= 0:
        return None
    return round(1.0 / per_refresh, 2)


def shop_slots(shop_level: int, economy: dict | None = None) -> int:
    """本级商店栏位数：economy.json 模板 "3+1" 记为 4 张，以此类推。"""
    if economy is None:
        import json
        from pathlib import Path
        economy = json.loads((Path(__file__).parent / "data" / "economy.json").read_text(encoding="utf-8"))
    raw = economy["template"]["shop_slots_by_level"].get(str(shop_level), "5+1")
    return sum(int(x) for x in raw.split("+"))
