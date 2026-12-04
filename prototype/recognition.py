"""识别加固 · 离线可验证部分（T1，v0.7.0）。

本模块只做能在没有游戏画面的情况下验证的东西：
1. 三主题验收矩阵：3 主题 x 5 识别器，每个格子写清已知状态与
   证据来源（STATUS.md 第 9.2 节实测记录）。没有验收记录的格子
   一律标 unknown，不许凭“应该能认”写 passed。
2. 等阶角标模板匹配：罗马数字 I-VI 的 5 行点阵模板，离线可跑。
   拿不准返回 unknown（留问号），绝不猜一个等阶出来。
   乌萨斯主题的低对比度退化是合成口径（按 (row+col)%5==0 丢像素），
   用于复现“首轮等阶全 0”的已知故障模式，不是真实截图像素。
3. HUD 数字稳定性：回合号 / 资金只有连续两帧读数相同才采信
   （STATUS：场上识别改为“画面稳定两帧后自动认一次”）；
   回合号倒退（实测 4->3->1->2）直接标 round_regression，
   保留上一个采信值，不用倒退后的值。

实机部分（Windows 启动 / 连接 / 真实画面识别 / 端到端延迟）
不在本模块，列在 offline_checklist() 的 needs_live_windows 里，
留待办。识别器本身不重写（基座已有），这里只做验收口径与
离线对照，部署前不进决策。

离线、零依赖、零大模型调用。
"""
from __future__ import annotations

import json

THEMES = ("终端", "乌萨斯", "可露希尔")
RECOGNIZERS = ("shop", "hud", "field", "tier_badge", "round_number")

# 已知验收证据（来源：STATUS.md 第 9.2 节 Codex 线实测记录）。
# 只写记录里有的；没有单独验收记录的格子一律 unknown。
KNOWN_EVIDENCE: dict[tuple[str, str], dict] = {
    ("乌萨斯", "tier_badge"): {
        "status": "failed",
        "evidence": "乌萨斯主题首轮等阶全 0、未买卡",
    },
    ("乌萨斯", "shop"): {
        "status": "failed",
        "evidence": "乌萨斯主题首轮未买卡",
    },
    ("乌萨斯", "round_number"): {
        "status": "failed",
        "evidence": "乌萨斯试局回合号 OCR 倒退 4->3->1->2",
    },
    ("可露希尔", "field"): {
        "status": "partial",
        "evidence": "可露希尔主题一局推到第 9 回合但最终失败",
    },
    ("终端", "shop"): {
        "status": "passed_short",
        "evidence": "终端主题完整短测通关 1 局（整局级，未按识别器单独验收）",
    },
    ("终端", "hud"): {
        "status": "passed_short",
        "evidence": "终端主题完整短测通关 1 局（整局级，未按识别器单独验收）",
    },
    ("终端", "field"): {
        "status": "passed_short",
        "evidence": "终端主题完整短测通关 1 局（整局级，未按识别器单独验收）",
    },
    ("终端", "round_number"): {
        "status": "passed_short",
        "evidence": "终端主题完整短测通关 1 局（整局级，未按识别器单独验收）",
    },
}
TIER_BADGE_NOTE = ("等阶角标 HOG/SVM 小分类器按整局留出只认对 22/71，"
                   "未部署；部署前不进决策")


def acceptance_matrix() -> list[dict]:
    """三主题 x 五识别器验收矩阵（15 格，每格带状态与证据）。"""
    out = []
    for theme in THEMES:
        for rec in RECOGNIZERS:
            known = KNOWN_EVIDENCE.get((theme, rec))
            if rec == "tier_badge" and known is None:
                out.append({"theme": theme, "recognizer": rec,
                            "status": "not_deployed",
                            "evidence": TIER_BADGE_NOTE})
            elif known is None:
                out.append({"theme": theme, "recognizer": rec,
                            "status": "unknown",
                            "evidence": "无该主题单独验收记录"})
            else:
                out.append({"theme": theme, "recognizer": rec,
                            "status": known["status"],
                            "evidence": known["evidence"]})
    return out


# 等阶角标点阵模板：罗马数字 I / V，3 宽 5 高，1 列间隔拼接。
_GLYPHS = {
    "I": ["010", "010", "010", "010", "010"],
    "V": ["101", "101", "101", "010", "010"],
}
_TIERS = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6}
_MAX_HAMMING = 2  # 超过 2 个像素不同即拿不准，留问号


def _canonical(roman: str) -> list[str]:
    parts = [_GLYPHS[ch] for ch in roman]
    rows = []
    for r in range(5):
        rows.append("0".join(p[r] for p in parts))
    return rows


def _hamming(a: list[str], b: list[str]) -> int:
    return sum(c1 != c2 for ra, rb in zip(a, b) for c1, c2 in zip(ra, rb))


def _degrade(grid: list[str], theme: str) -> list[str]:
    """主题退化（合成口径）：乌萨斯主题低对比度，按固定位置丢像素。

    不是真实截图像素，只用于复现“首轮等阶全 0”的故障模式；
    终端 / 可露希尔不退化。
    """
    if theme != "乌萨斯":
        return list(grid)
    out = []
    for r, row in enumerate(grid):
        out.append("".join(
            "0" if (r + c) % 5 == 0 else ch
            for c, ch in enumerate(row)))
    return out


def match_tier_badge(grid: list[str], theme: str) -> dict:
    """等阶角标模板匹配。返回 tier（1-6）或 None（unknown，留问号）。

    grid：5 行 "0"/"1" 字符串；theme：三个主题之一。
    拿不准不猜：最佳匹配汉明距离 > 2 即 unknown。
    """
    if theme not in THEMES:
        raise ValueError(f"theme 非法：{theme!r}，只允许 {THEMES}")
    if len(grid) != 5 or any(len(row) != len(grid[0]) for row in grid):
        return {"tier": None, "roman": None, "confidence": 0.0,
                "status": "unknown", "reason": "角标点阵不是 5 行等宽，无法匹配"}
    if not any("1" in row for row in grid):
        return {"tier": None, "roman": None, "confidence": 0.0,
                "status": "unknown",
                "reason": "角标全黑（无亮像素），对应实测“首轮等阶全 0”，不猜等阶"}
    degraded = _degrade(grid, theme)
    best: tuple[int, str] | None = None
    best_dist: int | None = None
    for roman in _TIERS:
        canon = _canonical(roman)
        if len(canon[0]) != len(grid[0]):
            continue
        dist = _hamming(degraded, canon)
        if best_dist is None or dist < best_dist:
            best, best_dist = (dist, roman), dist
    total = 5 * len(grid[0])
    if best is None or best_dist is None or best_dist > _MAX_HAMMING:
        return {"tier": None, "roman": None, "confidence": 0.0,
                "status": "unknown",
                "reason": f"最佳匹配汉明距离 {best_dist} > {_MAX_HAMMING}，拿不准，留问号"}
    dist, roman = best
    return {"tier": _TIERS[roman], "roman": roman,
            "confidence": round(1 - dist / total, 2),
            "status": "matched",
            "reason": f"模板匹配 {roman}，汉明距离 {dist}/{total}"
                      + ("（乌萨斯主题合成退化后）" if theme == "乌萨斯" else "")}


def stable_hud_reading(readings: list[dict]) -> dict:
    """HUD 数字稳定性：连续两帧读数相同才采信；回合号倒退即标错。

    readings：按帧顺序，每帧 {"frame": int, "round": int|None,
    "funds": int|None}。None 表示该帧未读出。
    规则（STATUS）：画面稳定两帧后自动认一次；回合号倒退
    （实测 4->3->1->2）保留上一个采信值，不用倒退后的值。
    """
    accepted_round: int | None = None
    accepted_funds: int | None = None
    accepted_at: int | None = None
    flags: list[str] = []
    prev_round: int | None = None
    prev_funds: int | None = None
    for rd in readings:
        r, f = rd.get("round"), rd.get("funds")
        if r is not None and r == prev_round and r != accepted_round:
            if accepted_round is not None and r < accepted_round:
                flags.append(f"round_regression：第 {rd.get('frame')} 帧回合号"
                             f"倒退到 {r}（已采信 {accepted_round}），保留旧值")
            else:
                accepted_round = r
                accepted_at = rd.get("frame")
        if f is not None and f == prev_funds and f != accepted_funds:
            accepted_funds = f
            accepted_at = rd.get("frame")
        prev_round, prev_funds = r, f
    stable = accepted_round is not None or accepted_funds is not None
    return {"round": accepted_round, "funds": accepted_funds,
            "stable": stable, "flags": flags,
            "frames_seen": len(readings),
            "accepted_at_frame": accepted_at,
            "note": "连续两帧相同才采信；单帧读数不采信"}


def offline_checklist() -> dict:
    """离线已验证 vs 仍需 Windows 实机验证的清单。"""
    return {
        "offline_verified": [
            "三主题验收矩阵（15 格，状态与证据来源齐全）",
            "等阶角标 I-VI 点阵模板匹配（干净点阵全对；退化 / 全黑返回 unknown 不猜）",
            "HUD 两帧稳定采信 + 回合号倒退检测（实测 4->3->1->2 序列）",
            "档 A 呈现层与识别层解耦：识别结果只以快照 guessed_fields 进呈现层",
        ],
        "needs_live_windows": [
            "真实游戏画面三主题识别（商店 / HUD / 场上 / 等阶角标 / 回合号）",
            "一键读全场编排层（一次触发读完盟约 / 禁表 / 商店 / 场上 / 敌人 / 路线 / 金币 / 回合 / 指令）",
            "商店 ONNX 建议覆盖 3/61 策略的扩覆盖或降级路径",
            "等阶角标小模型按整局留出验收（部署前不进决策）",
            "端到端延迟：多人倒计时内完成识别 + 呈现",
        ],
    }


def main() -> int:
    print(json.dumps({"acceptance_matrix": acceptance_matrix(),
                      "checklist": offline_checklist()},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
