"""档 B 托管刷角标（T10，v0.9.0）——离线设计与原型。

只做离线设计 + 离线模拟，不做实机自动点击、不连游戏、不调大模型、
不联网、零依赖（标准库）。同一快照反复算，结果完全相同。

来源：Codex 主开发会话访谈（2026-12-01-12-04，U018-U022、U063、U068；
约定见 VISION.md 第 2 节与第 11 节）。

访谈约定（以最后一次为准）：
- 托管目标是自动刷角标：自动挑尚未满 6 胜的策略逐个刷，默认稳定通关
  （U018-U021）。策略参与整体打法推荐：不同策略对开局、升本、打法有
  不同要求（U022）。
- 撤下 / 卖出已有干员默认每次询问，玩家可主动开自动批准；测试过没问题
  再放开权限（U018-U020）。
- 优先级：手操辅助（档 A）高于纯自动爬高难（U068）；托管只在 T1-T6
  通过后启动（NEXT_TASKS.md T10）。本模块用 gate_status() 把这条写死：
  只要门禁没通过，require_real_run_gate() 直接拒绝实机启动，只允许
  离线模拟。
- 模式分开验证（U063）：极速模拟 9 回合；单人规程 1-4 为 14 回合、
  5-20 为 15 回合；多人标准 14 回合、其余多人 15 回合。极速模拟的通关
  不充当爬难度或多人验证。
- 多人局不排进真人对局做自动化试验（U063）：本模块的执行模拟只做
  单人 / 极速模拟；多人局传进来直接拒绝，并指回 plan.py 的离线规划
  （规划可以算，执行模拟不做）。

诚实边界（本模块不假装已验证的）：
- 策略效果只有 8/61 条从 PRTS 读到原文（strategies.json）；其余 53 条
  效果待补录。引擎 decide() 不把策略效果计入分数（只查表报告，见
  engine.lookup_command），所以 strategy_context() 只报告策略的
  发起人、初始生命、效果是否已核实，不编一个“策略加分”进推荐。
  策略对打法的影响，在效果补录并过验证门之前，只作“待建模”记录。
- 角标胜场（wins）是玩家自己的记录：本模块只校验、排序、记账，
  不声称能从游戏里读到胜场数。胜场读回（策略页 0 次 / 满 6 次读数核对）
  是 Codex 线待补的实机工作（NEXT_TASKS.md T10），未验证前 ledger
  的 source 一律标 manual（人工录入）。
- 离线模拟的“执行”只是按帧算引擎推荐并走审批口径，不是真的点了屏幕；
  通关 / 失败只认调用方给的 result，不靠模拟推断胜负。

用法：
    python3 hosting.py examples/hosting_ledger_example.json
    python3 hosting.py examples/hosting_ledger_example.json \\
        --run examples/hosting_run_example.json
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from engine import load_data  # noqa: E402
from replay import engine_recommendation  # noqa: E402

WIN_TARGET = 6  # 角标刷满：同一策略通关 6 次（访谈 U018-U021）

MODES = ("speed", "solo", "multi")
MULTI_VARIANTS = ("standard", "other")

# 托管启动门禁（T1-T6，状态以 STATUS.md / NEXT_TASKS.md 的落库记录为准）。
# T1 只有离线部分完成，实机部分（读全场编排层、ONNX 扩覆盖、等阶小模型
# 留出验收、端到端延迟）仍待办，所以实机托管目前是挡住的。
GATE_ITEMS = (
    {"task": "T1", "name": "快照 schema 接入 GXYY 感知层",
     "status": "partial",
     "detail": "离线部分完成（v0.7.0）；实机部分待办：一键读全场编排层、"
               "ONNX 扩覆盖、等阶小模型留出验收、端到端延迟"},
    {"task": "T2", "name": "引擎接完整 PRTS 数据", "status": "passed",
     "detail": "v0.4.0 落库：144 干员、16 小盟约、61 条策略"},
    {"task": "T3", "name": "经济模型", "status": "passed",
     "detail": "四张表 + 逐回合收支推演 + 最早升本回合"},
    {"task": "T4", "name": "抓人顺序 + 升本时机 + 摆位 + 最优解穷举",
     "status": "passed", "detail": "v0.5.0 落库"},
    {"task": "T5", "name": "学习层最小闭环", "status": "passed",
     "detail": "v0.6.0 落库：3 篇攻略结构化演算"},
    {"task": "T6", "name": "档 A 产品化", "status": "passed",
     "detail": "v0.8.0 落库：复盘入口 + 5 组老玩家对照"},
)

APPROVAL_KINDS = ("sell", "retreat")  # 撤下 / 卖出：危险操作，默认询问
FREE_KINDS = ("buy", "refresh", "upgrade", "hold")  # 非破坏性动作，不问


def total_rounds(mode: str, level: int | None = None,
                 variant: str = "standard") -> int:
    """本局总回合数（访谈 U063，模式分开验证）。

    - speed（极速模拟）：9 回合，与难度等级无关。
    - solo（单人规程）：1-4 级 14 回合，5-20 级 15 回合；等级未给或
      超出 1-20 不猜，报错。
    - multi（多人）：标准 14 回合，其余多人模式 15 回合。
    """
    if mode == "speed":
        return 9
    if mode == "solo":
        if level is None:
            raise ValueError("单人规程需给 difficulty_level（1-20），未给不猜总回合数")
        if 1 <= level <= 4:
            return 14
        if 5 <= level <= 20:
            return 15
        raise ValueError(f"单人规程难度等级非法：{level}，只允许 1-20")
    if mode == "multi":
        if variant not in MULTI_VARIANTS:
            raise ValueError(f"多人模式 variant 非法：{variant!r}，只允许 {MULTI_VARIANTS}")
        return 14 if variant == "standard" else 15
    raise ValueError(f"mode 非法：{mode!r}，只允许 {MODES}")


def validation_scope(mode: str) -> dict:
    """本模式的一局结果能充当什么验证（U063：极速模拟不充数）。

    speed 的通关只能证明极速模拟，不能证明单人规程、多人或高难；
    solo 只能证明对应难度段的单人规程；multi 的离线规划不充当
    自动化试验的证据（真人对局不做自动化试验）。
    """
    if mode == "speed":
        return {"mode": mode, "proves": ["speed_simulation"],
                "does_not_prove": ["solo_protocol", "multiplayer",
                                   "high_difficulty_climb"],
                "note": "极速模拟 9 回合的通关，不充当爬难度或多人验证"}
    if mode == "solo":
        return {"mode": mode, "proves": ["solo_protocol"],
                "does_not_prove": ["speed_simulation", "multiplayer"],
                "note": "单人规程的通关只证明单人规程，不证明多人"}
    if mode == "multi":
        return {"mode": mode, "proves": [],
                "does_not_prove": ["speed_simulation", "solo_protocol",
                                   "multiplayer_automation"],
                "note": "多人局不排进真人对局做自动化试验；"
                        "离线规划结果不是自动化试验的证据"}
    raise ValueError(f"mode 非法：{mode!r}，只允许 {MODES}")


def strategy_list(data: dict) -> list[dict]:
    """61 条策略，按 strategies.json 原顺序（刷角标的逐个顺序以此为准）。

    注意 load_data() 会把 strategies 转成按发起人 key 的 dict，
    所以这里优先读 strategies_by_command（插入顺序即原文件顺序）；
    只有直接传原始 strategies.json 内容（list）时才走另一条分支。
    """
    raw = data.get("strategies", {})
    if isinstance(raw, list):
        return list(raw)
    by_command = data.get("strategies_by_command") or {}
    if by_command:
        return list(by_command.values())
    return list(raw.values())


def validate_ledger(ledger: dict | None, data: dict) -> dict:
    """校验角标胜场账本，补全未列出的策略为 0 胜。

    ledger 格式：{"wins": {"众志合一": 6, ...}, "source": "manual"}。
    source 只允许 manual（人工录入）；胜场读回未验证前不许写别的值。
    未知指令名、非整数、超出 0-6 一律报错，不静默跳过（跳过会掩盖
    记错账：某策略明明满 6 胜却被重复刷，或反过来漏刷）。
    """
    raw = dict((ledger or {}).get("wins", {}))
    source = (ledger or {}).get("source", "manual")
    if source != "manual":
        raise ValueError(f"ledger source 非法：{source!r}；"
                         "胜场读回未验证前只允许 manual（人工录入）")
    known = {s["command"] for s in strategy_list(data)}
    for cmd in raw:
        if cmd not in known:
            raise ValueError(f"账本里有未知策略：{cmd!r}，"
                             "不在 PRTS 策略报告 61 条名单里")
    wins: dict[str, int] = {}
    for s in strategy_list(data):
        v = raw.get(s["command"], 0)
        if isinstance(v, bool) or not isinstance(v, int):
            raise ValueError(f"胜场须为整数：{s['command']} 得 {v!r}")
        if not 0 <= v <= WIN_TARGET:
            raise ValueError(f"胜场超出 0-{WIN_TARGET}：{s['command']} 得 {v}")
        wins[s["command"]] = v
    return {"wins": wins, "source": source}


def pick_next_strategy(ledger: dict | None, data: dict | None = None) -> dict:
    """自动挑下一个要刷的策略：胜场最多（最接近刷满）者先刷，同胜场按
    数据原顺序；一次只刷一条，满 6 胜才换下一条（访谈 U021“逐个刷”）。

    effect_verified 只作报告，不作筛选条件：61 条都是 PRTS 名单上的
    可玩策略，只挑 8 条已核实效果的刷，就违背“逐个刷”的约定；
    效果未核实只影响 strategy_context() 里“策略对打法的影响待建模”。
    全部满 6 胜时 done=True，不返回某个策略。
    """
    data = data or load_data()
    validated = validate_ledger(ledger, data)
    wins = validated["wins"]
    remaining = [s for s in strategy_list(data)
                 if wins[s["command"]] < WIN_TARGET]
    if not remaining:
        return {"done": True, "command": None, "initiator": None,
                "wins": WIN_TARGET, "remaining_strategies": 0,
                "note": f"61 条策略全部满 {WIN_TARGET} 胜，无下一条可刷"}
    ordered = sorted(remaining,
                     key=lambda s: (-wins[s["command"]],
                                    strategy_list(data).index(s)))
    nxt = ordered[0]
    return {"done": False, "command": nxt["command"],
            "initiator": nxt["initiator"], "wins": wins[nxt["command"]],
            "wins_to_go": WIN_TARGET - wins[nxt["command"]],
            "effect_verified": bool(nxt.get("effect_verified")),
            "effect_note": ("效果已核实" if nxt.get("effect_verified")
                            else "效果待补录：策略对打法的影响待建模，"
                                 "不编加分进推荐"),
            "remaining_strategies": len(remaining),
            "note": "胜场最多者先刷（最接近刷满），同胜场按 strategies.json 原顺序；"
                    "一次只刷一条，满 6 胜才换下一条"}


def validate_approval_policy(policy: dict | None) -> dict:
    """撤 / 卖审批策略：默认每次询问；自动批准须主动显式开启。

    policy 格式：{"sell": "ask"|"auto", "retreat": "ask"|"auto"}。
    只接受显式的 "auto" 才放开；缺项、非法值一律回到 ask，不静默放开
    （放开是危险操作，默认必须是询问）。
    """
    p = dict(policy or {})
    out: dict[str, str] = {}
    for kind in APPROVAL_KINDS:
        v = p.get(kind, "ask")
        if v not in ("ask", "auto"):
            raise ValueError(f"审批策略非法：{kind}={v!r}，只允许 ask/auto")
        out[kind] = v
    return out


def requires_approval(kind: str, policy: dict | None = None) -> bool:
    """某动作是否需要先问玩家。撤下 / 卖出按策略；买 / 刷 / 升本 /
    观望不问（非破坏性动作）。未知动作种类报错，不默认放行。"""
    if kind in APPROVAL_KINDS:
        return validate_approval_policy(policy)[kind] == "ask"
    if kind in FREE_KINDS:
        return False
    raise ValueError(f"未知动作种类：{kind!r}，"
                     f"只允许 {APPROVAL_KINDS + FREE_KINDS}")


def gate_status() -> dict:
    """托管启动门禁（T1-T6）：实机托管只在全部通过后启动。

    当前状态：T1 实机部分待办，所以 real_execution_allowed=False，
    只允许离线模拟。门禁状态是写死在代码里的落库记录，改状态必须
    同步改测试与 STATUS.md，不许运行时动态拼一个“通过”出来。
    """
    blockers = [f"{i['task']}（{i['name']}）：{i['detail']}"
                for i in GATE_ITEMS if i["status"] != "passed"]
    return {
        "items": [dict(i) for i in GATE_ITEMS],
        "real_execution_allowed": not blockers,
        "offline_simulation_allowed": True,
        "blockers": blockers,
        "note": "托管只在 T1-T6 通过后启动（访谈 U068 优先级 + NEXT_TASKS.md T10）；"
                "当前 T1 实机部分待办，实机托管挡住，只做离线设计与模拟",
    }


def require_real_run_gate() -> None:
    """实机托管启动前调一次：门禁没过直接拒绝，不许接着往下蒙。"""
    gate = gate_status()
    if not gate["real_execution_allowed"]:
        raise RuntimeError("托管实机启动被门禁挡住："
                           + "；".join(gate["blockers"]))


def strategy_context(snapshot: dict, command: str,
                     data: dict | None = None) -> dict:
    """本局策略的上下文：发起人、初始生命、效果核实状态、与快照是否一致。

    策略对打法的影响：效果未核实（53/61 条）时只记“待建模”，不编加分；
    即使效果已核实（8 条），decide() 也不把它计入盟约分数（只查表报告），
    所以本函数不输出任何“策略加分”，只给上下文与注意事项。
    快照 command 为空：未选策略，推荐按无策略算；与所选策略不一致：
    推荐算的是另一条策略的局，标 mismatch，不静默按快照算。
    """
    data = data or load_data()
    by_command = {s["command"]: s for s in strategy_list(data)}
    entry = by_command.get(command)
    if entry is None:
        raise ValueError(f"策略不在 PRTS 61 条名单里：{command!r}")
    snap_command = snapshot.get("command")
    if not snap_command:
        match = "unset"
        note = "快照未记录指令：推荐按无策略算，策略效果未计入"
    elif snap_command == command:
        match = "match"
        note = "快照指令与本局策略一致"
    else:
        match = "mismatch"
        note = (f"快照指令是「{snap_command}」，与本局策略「{command}」不一致："
                "推荐算的是另一条策略的局，先核对指令再执行")
    return {
        "command": command, "initiator": entry["initiator"],
        "initial_hp": entry.get("initial_hp"),
        "effect_verified": bool(entry.get("effect_verified")),
        "effect": entry.get("effect"),
        "effect_source": entry.get("effect_source"),
        "match": match, "note": note,
        "scoring_note": ("策略效果未核实，策略对打法的影响待建模，"
                         "不编加分进推荐" if not entry.get("effect_verified")
                         else "策略效果已核实，但 decide() 仍不把它计入盟约分数，"
                              "只作上下文参考"),
    }


def simulate_hosting_run(run: dict, ledger: dict | None = None,
                         policy: dict | None = None,
                         data: dict | None = None) -> dict:
    """离线模拟一局托管（不点屏幕、不连游戏）。

    run 格式：
        {"mode": "speed"|"solo", "level": 14, "strategy": "众志合一",
         "frames": [{"round": 5, "snapshot": {...},
                     "player_action": {"kind": "buy", "target": "黑键"}}],
         "result": "clear"|"fail"|"unknown", "final_round": 9}
    每帧：算引擎推荐（与 replay.py 同口径），再走审批口径——
    撤 / 卖且策略为 ask 时记 paused_for_approval，本局模拟到此停住，
    不自动执行、不继续往后算（继续算等于替玩家默认批准了）。
    result 只认调用方给的：clear 须 final_round 等于本模式总回合数
    （不满回合就称通关，前后矛盾，报错）；fail 记 fail_round；
    unknown 不记胜场、不判通关。
    mode=multi 直接拒绝（多人局不做自动化试验，见模块 docstring）。
    """
    data = data or load_data()
    policy = validate_approval_policy(policy)
    mode = run.get("mode")
    if mode == "multi":
        raise ValueError("多人局不做托管执行模拟：访谈 U063，多人局不排进"
                         "真人对局做自动化试验；多人规划请用 plan.py 离线算")
    if mode not in ("speed", "solo"):
        raise ValueError(f"mode 非法：{mode!r}，执行模拟只允许 speed/solo")
    total = total_rounds(mode, run.get("level"),
                         run.get("variant", "standard"))
    strategy = run.get("strategy")
    if not strategy:
        raise ValueError("run 缺少 strategy（本局要刷的策略指令名）")
    ctx = None
    frames = run.get("frames", [])
    if not frames:
        raise ValueError("run 缺少 frames：离线模拟至少要一帧快照")
    steps: list[dict] = []
    paused = None
    for frame in frames:
        rnd = int(frame.get("round", 0))
        if rnd < 1 or rnd > total:
            raise ValueError(f"帧回合超出本模式总回合数：round={rnd}，"
                             f"{mode} 共 {total} 回合")
        snap = frame["snapshot"]
        if ctx is None:
            ctx = strategy_context(snap, strategy, data)
        rec = engine_recommendation(snap, data)
        action = frame.get("player_action") or {"kind": "hold", "target": None}
        kind = action.get("kind")
        if kind not in APPROVAL_KINDS + FREE_KINDS:
            raise ValueError(f"未知动作种类：{kind!r}")
        if kind in APPROVAL_KINDS and policy[kind] == "ask":
            paused = {"round": rnd, "kind": kind, "target": action.get("target"),
                      "reason": "撤下 / 卖出默认每次询问：未得玩家批准，"
                                "本局模拟到此停住，不自动执行"}
            steps.append({"round": rnd, "engine_recommendation": rec,
                          "player_action": action, "executed": False,
                          "approval": "paused_for_approval"})
            break
        steps.append({"round": rnd, "engine_recommendation": rec,
                      "player_action": action, "executed": True,
                      "approval": "auto_approved" if kind in APPROVAL_KINDS
                      else "not_required"})
    result = run.get("result", "unknown")
    if result not in ("clear", "fail", "unknown"):
        raise ValueError(f"result 非法：{result!r}，只允许 clear/fail/unknown")
    final_round = run.get("final_round")
    if result == "clear":
        if final_round != total:
            raise ValueError(f"称通关但 final_round={final_round}，"
                             f"不满本模式总回合数 {total}，前后矛盾")
    wins_before = validate_ledger(ledger, data)["wins"].get(strategy, 0)
    wins_after = wins_before + 1 if result == "clear" else wins_before
    return {
        "mode": mode, "total_rounds": total,
        "validation_scope": validation_scope(mode),
        "strategy": strategy, "strategy_context": ctx,
        "gate": {"real_execution_allowed": False,
                 "note": "离线模拟：未点屏幕，通关与否以调用方给的 result 为准"},
        "steps": steps,
        "paused_for_approval": paused,
        "result": result, "final_round": final_round,
        "wins_before": wins_before, "wins_after": wins_after,
        "wins_counted": result == "clear",
        "note": ("通关记 1 胜；失败 / 未知不记胜场" if result == "clear"
                 else "失败 / 未知不记胜场；胜场须满 6 次才算刷满该策略"),
    }


def record_win(ledger: dict | None, command: str,
               data: dict | None = None) -> dict:
    """通关记 1 胜：满 6 胜后再记报错（不许记到 7 胜）。"""
    data = data or load_data()
    validated = validate_ledger(ledger, data)
    if command not in validated["wins"]:
        raise ValueError(f"策略不在 PRTS 61 条名单里：{command!r}")
    if validated["wins"][command] >= WIN_TARGET:
        raise ValueError(f"{command} 已满 {WIN_TARGET} 胜，不再记胜场")
    new_wins = dict(validated["wins"])
    new_wins[command] += 1
    return {"wins": new_wins, "source": validated["source"]}


def simulate_campaign(ledger: dict | None,
                      runs: list[dict],
                      policy: dict | None = None,
                      max_runs_per_strategy: int = 3,
                      data: dict | None = None) -> dict:
    """离线模拟一轮刷角标：按 pick_next_strategy 逐个刷。

    runs 是调用方给的离线对局记录（每条是一局 simulate_hosting_run
    的输入 run），按顺序喂给当前待刷策略；每条 run 的 strategy 必须
    等于当前待刷策略，否则报错（串局了：拿 A 策略的对局记到 B 策略头上）。
    同一策略连败达到 max_runs_per_strategy 即停住并标 blocked，不无限
    循环；全部满 6 胜即 done。胜场只在 result=clear 时记。
    """
    data = data or load_data()
    current = validate_ledger(ledger, data)
    summaries: list[dict] = []
    attempts: dict[str, int] = {}
    for run in runs:
        nxt = pick_next_strategy(current, data)
        if nxt["done"]:
            break
        if run.get("strategy") != nxt["command"]:
            raise ValueError(f"串局：当前待刷 {nxt['command']}，"
                             f"但对局记录是 {run.get('strategy')!r}")
        attempts[nxt["command"]] = attempts.get(nxt["command"], 0) + 1
        sim = simulate_hosting_run(run, current, policy, data)
        if sim["result"] == "clear":
            current = record_win(current, nxt["command"], data)
        summaries.append({"strategy": nxt["command"],
                          "result": sim["result"],
                          "wins_after": sim["wins_after"],
                          "paused_for_approval": sim["paused_for_approval"],
                          "attempts_on_strategy": attempts[nxt["command"]]})
        if sim["result"] != "clear" and \
                attempts[nxt["command"]] >= max_runs_per_strategy:
            return {"done": False, "blocked": True,
                    "blocked_strategy": nxt["command"],
                    "blocked_reason": (f"{nxt['command']} 连败 "
                                       f"{attempts[nxt['command']]} 局，"
                                       "达到上限即停住，不无限循环；"
                                       "先看复盘找原因，不硬刷"),
                    "ledger": current, "runs": summaries,
                    "next_strategy": pick_next_strategy(current, data)}
    nxt = pick_next_strategy(current, data)
    return {"done": nxt["done"], "blocked": False,
            "ledger": current, "runs": summaries,
            "next_strategy": nxt}


def main() -> int:
    ap = argparse.ArgumentParser(description="档 B 托管刷角标（离线演示）")
    ap.add_argument("ledger", nargs="?",
                    default="examples/hosting_ledger_example.json")
    ap.add_argument("--run", default=None,
                    help="离线对局记录 JSON（simulate_hosting_run 的输入）")
    args = ap.parse_args()
    data = load_data()
    ledger = json.loads(Path(args.ledger).read_text(encoding="utf-8"))
    out: dict = {"gate": gate_status(),
                 "next_strategy": pick_next_strategy(ledger, data)}
    if args.run:
        run = json.loads(Path(args.run).read_text(encoding="utf-8"))
        out["simulation"] = simulate_hosting_run(run, ledger, None, data)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
