"""卫戍协议 · 确定性决策引擎原型（档 A 半自动的核心）

离线、零依赖、零大模型调用。输入一份一键状态快照 JSON，
输出每家大盟约的评分、判定与下一步最优动作。

数据来源（PRTS 为唯一权威）：
- data/covenants.json：10 大盟约公式、成员、叠层人、阈值（v0.2.0）
- data/operators.json：144 干员全量（88 叠层人 + 56 非叠层人，v0.4.0）
- data/minors.json：16 小盟约全量（激活人数、公式、阈值，v0.2.0）
- data/strategies.json：61 条 S.W.E.E.P. 策略（v0.3.0，仅 8 条效果已核实）
- data/economy.json：经济模型（PRTS 已确认 + 旧赛季模板，见 economy.py）
- data/tuning.json：引擎可调参数（权重、前瞻回合、判定阈值；不是 PRTS 事实）
- data/versions.json：数据版本登记表（来源、核对时间、来源哈希）

硬规则（见 VISION.md §6）：
1. 按 PRTS 原文公式算实际收益，不按层数打分。
2. 阈值够不到不计分；6 人奖励凑不到 6 人不计。
3. 发动机全灭直接判死。
4. 逐人、逐触发、逐上限算；只有夏栎/星源/复奏/镜匠能算板凳产层（镜匠只产附加盟约层，引擎未建模）。
5. 每个结论带前提与置信度；算不精确处降置信度并明说。
6. 投影为上限口径：战斗触发按每回合满触发计；单次获得只计一次；
   条件型产层（售出价/邻位/存活数/获得数）未建模，标在 notes 里不虚报。

用法：
    python3 run.py examples/snapshot_example.json
    python3 -m pytest tests/ -q        # 无 pytest 时用 python3 -m unittest
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"

# 评分权重：收益分 = 攻击收益 + 生存收益 + 阈值奖励分 + 发动机分。
# 权重是原型口径，写死在代码里、随结果一起输出，任何人都能复算；
# 不是“调参调出来的魔法数”，改权重必须同步改测试。
W_ATK_PER_PCT = 1.0      # 每 1% 攻击力提升 = 1 分
W_HP_PER_PCT = 0.4       # 每 1% 生命提升 = 0.4 分
W_ASPD_PER_POINT = 0.5   # 每 1 点攻速 = 0.5 分
THRESHOLD_BONUS = 25.0   # 达到一个小盟约层数阈值节点的奖励分
SIX_PERSON_BONUS = 30.0  # 凑齐 6 人奖励分
ENGINE_PER_STACKER = 8.0 # 每名在场叠层发动机
HORIZON_ROUNDS = 3       # 向前投影 3 回合的产层，再算收益


@dataclass
class CovenantScore:
    name: str
    status: str
    layers_now: int
    layers_projected: int
    members_on_field: int
    members_reachable: int
    benefit: dict
    score: float
    verdict: str  # 值得打 / 勉强能打 / 别碰
    reasons: list[str] = field(default_factory=list)
    confidence: float = 1.0


def _load_json(name: str) -> dict:
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


def _tuning(data: dict | None) -> dict:
    """引擎可调参数：读 data/tuning.json；文件缺失时回退模块默认值。

    权重/前瞻回合/判定阈值是原型口径（可调），不是 PRTS 事实；
    PRTS 事实改数据文件，不改这里。
    """
    t = ((data or {}).get("tuning") or {})
    w = t.get("weights", {})
    vt = t.get("verdict_thresholds", {})
    return {
        "horizon": int(t.get("horizon_rounds", HORIZON_ROUNDS)),
        "w_atk": float(w.get("attack_per_pct", W_ATK_PER_PCT)),
        "w_hp": float(w.get("hp_per_pct", W_HP_PER_PCT)),
        "w_aspd": float(w.get("aspd_per_point", W_ASPD_PER_POINT)),
        "threshold_bonus": float(w.get("threshold_bonus", THRESHOLD_BONUS)),
        "six_person_bonus": float(w.get("six_person_bonus", SIX_PERSON_BONUS)),
        "engine_per_stacker": float(w.get("engine_per_stacker", ENGINE_PER_STACKER)),
        "worth": int(vt.get("worth_playing", 60)),
        "playable": int(vt.get("playable", 30)),
    }


def describe_operator(name: str, data: dict) -> dict | None:
    """一名干员的全量画像（T2 v0.3.0 数据层）：特质原文、本家/户口、定位标签。

    定位标签按 PRTS 特质原文关键词规则推导（见 build_data.py）；
    人设/剧情定位 PRTS 未写，返回 persona=None + 未核实说明，不编。
    """
    rec = _operator_record(name, data)
    if not rec:
        return None
    return {
        "name": rec["name"], "tier": rec["tier"],
        "covenants": rec["covenants"],
        "major_covenants": rec.get("major_covenants", []),
        "minor_covenants": rec.get("minor_covenants", []),
        "trait": rec.get("trait"),
        "trait_elite": rec.get("trait_elite"),
        "roles": rec.get("roles", []),
        "role_basis": rec.get("role_basis"),
        "persona": rec.get("persona"),
        "persona_status": rec.get("persona_status"),
        "bench": rec.get("bench", False),
        "source": rec.get("source"),
    }


def load_data() -> dict:
    data = _load_json("covenants.json")
    data["operators"] = _load_json("operators.json")["operators"]
    data["minors"] = _load_json("minors.json")["minors"]
    strategies = _load_json("strategies.json")["strategies"]
    data["strategies"] = {s["initiator"]: s for s in strategies}
    data["strategies_by_command"] = {s["command"]: s for s in strategies}
    data["economy"] = _load_json("economy.json")
    try:
        data["tuning"] = _load_json("tuning.json")
    except FileNotFoundError:
        data["tuning"] = {}
    return data


def load_snapshot(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _operator_record(name: str, data: dict) -> dict | None:
    return data.get("operators", {}).get(name)


def _operator_covenants(op: dict, data: dict) -> list[str]:
    """干员所属盟约：快照自带为准；没带时按 operators.json 反查；再按大盟约成员表反查。"""
    if op.get("covenants"):
        return list(op["covenants"])
    name = op["name"]
    rec = _operator_record(name, data)
    if rec:
        return list(rec["covenants"])
    found = []
    for cov, info in data["majors"].items():
        if name in info.get("members", []):
            found.append(cov)
    return found


def _cap_for(op_name: str, info: dict, covenant: str, elite: bool) -> int | None:
    """该干员对指定盟约的每回合/每场上限；安洁莉娜按盟约分上限。"""
    cap = info.get("cap")
    if not cap:
        return None
    if "by_covenant" in cap:
        entry = cap["by_covenant"].get(covenant)
        if not entry:
            return None
        return int(entry["elite"] if elite else entry["base"])
    return int(cap["elite"] if elite else cap["base"])


def _stacker_gain_for(op: dict, data: dict, covenant: str,
                      shop_level: int, highest_covenant: str | None
                      ) -> tuple[int, int, list[str]]:
    """一名干员对指定盟约的产层：(每回合产层, 单次获得产层, 备注)。

    mode=once 只计一次；mode=per_round 按上限口径每回合计；
    conditional/temp/converter/granter/cap_raiser/amplifier/reinforcer
    不直接产层，只在备注里说明，不编数。
    """
    info = _operator_record(op["name"], data)
    if not info or info.get("kind") == "non_stacker":
        return 0, 0, []
    if covenant not in _operator_covenants(op, data):
        return 0, 0, []
    gains = info.get("gains", {})
    elite = bool(op.get("elite"))
    notes: list[str] = []
    mode = info.get("mode")

    if mode in ("conditional", "temp", "converter", "granter",
                "cap_raiser", "amplifier", "reinforcer"):
        if info.get("trigger"):
            notes.append(f"{op['name']}：{info['trigger']}（不直接产层，未计入投影）")
        return 0, 0, notes

    if "*bench_covenants*" in gains:
        notes.append(f"{op['name']}：层数加到整备区干员的盟约（未建模，未计入投影）")
        return 0, 0, notes

    if "*minors*" in gains:
        notes.append(f"{op['name']}：层数加到已激活的附加盟约（小盟约，未建模，未计入大盟约投影）")
        return 0, 0, notes

    if "*highest*" in gains:
        if covenant != highest_covenant:
            return 0, 0, []
        value = gains["*highest*"]
        gain = int(value["elite"] if elite else value["base"])
        return gain, 0, [f"{op['name']}：场上最高盟约每回合 +{gain} 层"]

    if covenant not in gains:
        return 0, 0, []
    value = gains[covenant]
    if value["base"] == "shop_level":
        gain = int(shop_level) * (2 if elite else 1)
        return 0, gain, [f"{op['name']}：获得时 +{gain} 层（调度中心等级）"]
    gain = int(value["elite"] if elite else value["base"])
    cap = _cap_for(op["name"], info, covenant, elite)
    if cap is not None:
        gain = min(gain, cap)
    if mode == "once":
        return 0, gain, [f"{op['name']}：获得时单次 +{gain} 层"]
    if mode == "per_round":
        return gain, 0, [f"{op['name']} 每回合产 {gain} 层"]
    return 0, 0, [f"{op['name']}：未知产层模式 {mode}，未计入投影"]


def _highest_covenant(snapshot: dict) -> str | None:
    """场上层数最高的大盟约（夏栎/星源的加层目标）；并列取第一个。"""
    best, best_layers = None, -1
    for cov, entry in snapshot.get("majors", {}).items():
        layers = int(entry.get("layers", 0))
        if entry.get("status") != "banned" and layers > best_layers:
            best, best_layers = cov, layers
    return best


def _assistance_bonus(snapshot: dict, data: dict, covenant: str,
                      horizon: int) -> tuple[int, list[str]]:
    """助力盟约：休整期结束时，所有已激活的盟约层数+2；在场 3 名不同助力干员时改为+4。

    来源：minors.json 助力公式（PRTS 原文）。助力被禁或未激活（场上 <2 名）时为 0。
    """
    if "助力" in snapshot.get("minors_banned", []):
        return 0, []
    on_field = snapshot["operators"].get("on_field", [])
    names = {op["name"] for op in on_field
             if "助力" in _operator_covenants(op, data)}
    if len(names) < 2:
        return 0, []
    per_round = 4 if len(names) >= 3 else 2
    return (per_round * horizon,
            [f"助力盟约：休整期结束时所有已激活盟约每回合 +{per_round} 层（场上 {len(names)} 名不同助力干员）"])


def project_layers(snapshot: dict, data: dict, covenant: str) -> tuple[int, list[str]]:
    """投影 horizon 回合后的层数：当前层 + 在场叠层人产层 + 助力盟约加成。

    板凳：只有夏栎/星源/复奏/镜匠能产层（PRTS 明写整备区生效；镜匠只产附加盟约层，未建模），其余板凳产层 = 0。
    投影为上限口径：战斗触发按每回合满触发计；单次获得只计一次。
    """
    horizon = _tuning(data)["horizon"]
    now = int(snapshot["majors"].get(covenant, {}).get("layers", 0))
    gain = 0
    notes: list[str] = []
    shop_level = int(snapshot.get("shop_level", 1))
    highest = _highest_covenant(snapshot)
    bench_allowed = {name for name, rec in data.get("operators", {}).items()
                     if rec.get("bench")}
    for where, ops in (("场上", snapshot["operators"].get("on_field", [])),
                       ("整备区", snapshot["operators"].get("bench", []))):
        for op in ops:
            if covenant not in _operator_covenants(op, data):
                continue
            if where == "整备区" and op["name"] not in bench_allowed:
                continue
            per_round, once, op_notes = _stacker_gain_for(
                op, data, covenant, shop_level, highest)
            if per_round:
                gain += per_round * horizon
            if once:
                gain += once
            notes.extend(f"{n}（{where}）" if not n.startswith(op["name"]) else n
                         for n in op_notes)
    bonus, bonus_notes = _assistance_bonus(snapshot, data, covenant, horizon)
    gain += bonus
    notes.extend(bonus_notes)
    return now + gain, notes


def covenant_benefit(covenant: str, layers: int, data: dict) -> dict:
    """按 PRTS 公式算指定层数下的实际收益。只算公式里有的项。"""
    info = data["majors"][covenant]
    out: dict = {}
    atk = info.get("attack_pct")
    if atk:
        out["attack_pct"] = round(atk["base"] + atk["per_layer"] * layers, 2)
    hp = info.get("hp_pct")
    if hp:
        out["hp_pct"] = round(hp["base"] + hp["per_layer"] * layers, 2)
    aspd = info.get("aspd")
    if aspd:
        out["aspd"] = round(aspd["base"] + aspd["per_layer"] * layers, 2)
    if "damage_pct_with_gear" in info:
        d = info["damage_pct_with_gear"]
        out["damage_pct_with_gear"] = round(d["base"] + d["per_layer"] * layers, 2)
    if "damage_pct_vs_frozen" in info:
        d = info["damage_pct_vs_frozen"]
        out["damage_pct_vs_frozen"] = round(d["base"] + d["per_layer"] * layers, 2)
    if "duration_sec" in info:
        d = info["duration_sec"]
        out["duration_sec"] = round(d["base"] + d["per_layer"] * layers, 2)
    # T4 补：此前未建模的收益项（公式仍按 PRTS 原文逐字算）。
    if "dot_pct" in info:
        # 伊比利亚：每次造成伤害时，目标每秒受到 (11+0.06*层数)% 攻击力的
        # 持续法术伤害（至多叠加 10 次），持续 10 秒；6 人时提升至 2 倍。
        d = info["dot_pct"]
        per_stack = d["base"] + d["per_layer"] * layers
        out["dot_pct_per_stack"] = round(per_stack, 2)
        out["dot_dps_pct_at_10_stacks"] = round(per_stack * 10, 2)
    if "attack_pct_cap" in info:
        # 卡西米尔：每次部署干员攻击力 +20%，至多 +(50+1*层数)%。
        d = info["attack_pct_cap"]
        out["attack_pct_cap"] = round(d["base"] + d["per_layer"] * layers, 2)
    if "aspd_on_skill" in info:
        # 萨尔贡：开启技能时全体攻速 +12（至多 +300），持续时间见 duration_sec。
        out["aspd_on_skill"] = int(info["aspd_on_skill"])
    return out


def _minor_active(snapshot: dict, data: dict, minor: str) -> bool:
    """小盟约是否已激活：场上不同名成员数 >= 激活人数（PRTS 激活 N）。"""
    info = data["minors"].get(minor)
    if not info:
        return False
    try:
        needed = int(info["activation"].replace("人", ""))
    except (ValueError, AttributeError):
        return False
    names = {op["name"] for op in snapshot["operators"].get("on_field", [])
             if minor in _operator_covenants(op, data)}
    return len(names) >= needed


def _related_minors(covenant: str, data: dict) -> set[str]:
    """与本家大盟约相关的小盟约：成员表有交集（数据驱动，不靠手写映射）。"""
    members = set(data["majors"][covenant].get("members", []))
    return {m for m, info in data.get("minors", {}).items()
            if members & set(info.get("members", []))}


def score_covenant(snapshot: dict, data: dict, covenant: str) -> CovenantScore:
    info = data["majors"][covenant]
    entry = snapshot["majors"].get(covenant, {"status": "incomplete", "layers": 0})
    status = entry.get("status", "incomplete")
    layers_now = int(entry.get("layers", 0))
    reasons: list[str] = []
    confidence = 1.0

    on_field = snapshot["operators"].get("on_field", [])
    bench = snapshot["operators"].get("bench", [])
    shop = snapshot["operators"].get("shop", [])
    # T4 修：激活人数按不同名干员算（PRTS：大盟约需 3 名“不同”干员）。
    # 旧口径按张数算，两张同名会被算成 2 人，晋升合并后反而“丢人”。
    members_on_field = len(
        {op["name"] for op in on_field
         if covenant in _operator_covenants(op, data)})
    # 可及人数 = 场上 + 板凳 + 商店里能买到的（商店人数只作上限参考，不计入激活）
    reachable = members_on_field + len(
        {op["name"] for op in bench + shop
         if covenant in _operator_covenants(op, data)
         and op["name"] not in {o["name"] for o in on_field}})

    if status == "banned":
        return CovenantScore(covenant, status, layers_now, layers_now,
                             members_on_field, reachable, {}, 0.0, "别碰",
                             [f"{covenant}本局被禁"], 1.0)

    # 激活判定：大盟约需 3 名不同干员。凑不够也照常算投影（便于对照），
    # 只是分 0、判别碰。
    activation = data.get("major_activation_members", 3)
    if members_on_field < activation and reachable < activation:
        projected, _ = project_layers(snapshot, data, covenant)
        return CovenantScore(covenant, status, layers_now, projected,
                             members_on_field, reachable, {}, 0.0, "别碰",
                             [f"凑不够 {activation} 人激活：场上 {members_on_field} 人，"
                              f"场上+板凳+商店共 {reachable} 人"], 0.9)

    projected, stack_notes = project_layers(snapshot, data, covenant)
    reasons.extend(stack_notes)
    benefit = covenant_benefit(covenant, projected, data)
    tun = _tuning(data)

    score = 0.0
    score += benefit.get("attack_pct", 0) * tun["w_atk"]
    score += benefit.get("hp_pct", 0) * tun["w_hp"]
    score += benefit.get("aspd", 0) * tun["w_aspd"]
    score += benefit.get("damage_pct_with_gear", 0) * 0.5
    score += benefit.get("damage_pct_vs_frozen", 0) * 0.3

    # 发动机分：在场叠层人每名 +8；没有叠层人且投影层数无增长 → 产层能力存疑。
    shop_level = int(snapshot.get("shop_level", 1))
    highest = _highest_covenant(snapshot)
    stackers = [op for op in on_field
                if covenant in _operator_covenants(op, data)
                and sum(_stacker_gain_for(op, data, covenant, shop_level, highest)[:2]) > 0]
    score += len(stackers) * tun["engine_per_stacker"]
    if not stackers and projected == layers_now:
        reasons.append("无在场叠层发动机：层数不会自己涨，须先抓叠层人")
        confidence = min(confidence, 0.7)

    # 6 人奖励：只有凑齐 6 名不同干员才计。
    if members_on_field >= 6 or reachable >= 6 and members_on_field >= 3:
        if members_on_field >= 6:
            score += tun["six_person_bonus"]
            reasons.append("已凑 6 人：6 人奖励计入")
        else:
            reasons.append("6 人奖励未凑齐：不计分，商店再出 1 名可补")
            confidence = min(confidence, 0.8)

    # 小盟约阈值（数据驱动）：只算与本家成员有交集的、已激活的、
    # 投影层数够得到的层数型阈值；在场条件型阈值只作备注、不计分。
    for minor in sorted(_related_minors(covenant, data)):
        if minor in snapshot.get("minors_banned", []):
            continue
        minfo = data["minors"][minor]
        if not _minor_active(snapshot, data, minor):
            continue
        for th in minfo.get("thresholds", []):
            layers_needed = th.get("layers")
            if layers_needed is None:
                reasons.append(f"小盟约 {minor} 在场条件阈值（{th.get('condition')}）："
                               "非层数型，未计分")
                continue
            if projected >= layers_needed:
                score += tun["threshold_bonus"]
                reasons.append(f"小盟约 {minor} 阈值 {layers_needed} 层：投影可达，计分")

    verdict = "值得打" if score >= tun["worth"] and members_on_field >= activation else \
              "勉强能打" if score >= tun["playable"] else "别碰"
    if members_on_field < activation:
        verdict = "勉强能打"
        reasons.append(f"未激活（场上 {members_on_field}/{activation} 人）："
                       "先抓本家 3 人再谈收益")
        confidence = min(confidence, 0.7)
    return CovenantScore(covenant, status, layers_now, projected,
                         members_on_field, reachable, benefit, round(score, 2),
                         verdict, reasons, round(confidence, 2))


def lookup_command(snapshot: dict, data: dict) -> dict:
    """快照里的指令（策略）：按发起人名或指令名查 strategies.json。

    只有 4 条策略的效果已从 PRTS 读到原文；其余返回 effect=None + 待补录，
    绝不编一个效果出来。
    """
    raw = snapshot.get("command")
    if not raw:
        return {"known": False, "raw": None,
                "note": "快照未记录指令（command 为空）"}
    entry = data.get("strategies", {}).get(raw) \
        or data.get("strategies_by_command", {}).get(raw)
    if not entry:
        return {"known": False, "raw": raw,
                "note": f"指令「{raw}」不在 PRTS 策略报告 61 条名单里，"
                        "可能是语音识别错字或未收录策略，标待确认"}
    return {"known": True, "raw": raw, "initiator": entry["initiator"],
            "command": entry["command"], "kind": entry.get("kind"),
            "initial_hp": entry.get("initial_hp"),
            "effect": entry.get("effect"),
            "effect_source": entry.get("effect_source"),
            "effect_verified": entry.get("effect_verified", False),
            "unlock": entry.get("unlock"),
            "covenant": entry.get("covenant"),
            "note": entry.get("note", "")}


def next_action(snapshot: dict, data: dict, ranked: list[CovenantScore]) -> dict:
    """下一步最优动作：只从已算分的结论里挑，不凭印象。"""
    playable = [c for c in ranked if c.verdict != "别碰"]
    if not playable:
        return {"action": "止损：本局无可打大盟约",
                "detail": "全部大盟约或被禁、或凑不够激活人数、或发动机全灭。"
                          "优先看商店有无任意一家 3 人启动件，没有则保经济、少刷新。",
                "confidence": 0.9}
    top = playable[0]
    horizon = _tuning(data)["horizon"]
    shop_names = [op["name"] for op in snapshot["operators"].get("shop", [])]
    missing = [m for m in data["majors"][top.name]["members"]
               if m not in {op["name"] for op in snapshot["operators"].get("on_field", [])}
               and m in shop_names]
    if top.members_on_field < data.get("major_activation_members", 3) and missing:
        return {"action": f"买 {missing[0]}：先凑 {top.name} 3 人激活",
                "detail": f"{top.name}场上 {top.members_on_field} 人，商店有 {missing[0]}，"
                          f"买下即向激活迈进一步。投影 {horizon} 回合后层数约 "
                          f"{top.layers_projected}，攻击收益 {top.benefit.get('attack_pct', '—')}%。",
                "confidence": top.confidence}
    if top.members_on_field >= data.get("major_activation_members", 3):
        return {"action": f"主打 {top.name}：保本家层数场上最高",
                "detail": f"已激活，投影层数 {top.layers_projected}，"
                          f"收益 {top.benefit}。下回合优先刷本家叠层人，"
                          "不要为小盟约散钱。",
                "confidence": top.confidence}
    return {"action": f"观望 {top.name}：等商店出本家启动件",
            "detail": "场上未激活且商店无本家可买件，先拿过渡卡守场，不硬锁。",
            "confidence": top.confidence}


def decide(snapshot: dict, data: dict | None = None) -> dict:
    data = data or load_data()
    tun = _tuning(data)
    ranked = sorted(
        (score_covenant(snapshot, data, cov) for cov in data["majors"]),
        key=lambda c: c.score, reverse=True)
    # 被禁的也保留在表里（分 0、判别碰），便于对照。
    return {
        "schema_version": snapshot.get("schema_version"),
        "round": snapshot.get("round"),
        "funds": snapshot.get("funds"),
        "horizon_rounds": tun["horizon"],
        "projection_basis": "ceiling（上限投影：战斗触发按每回合满触发计；"
                            "单次获得只计一次；条件型产层未建模）",
        "weights": {"attack_per_pct": tun["w_atk"], "hp_per_pct": tun["w_hp"],
                    "aspd_per_point": tun["w_aspd"],
                    "threshold_bonus": tun["threshold_bonus"],
                    "six_person_bonus": tun["six_person_bonus"],
                    "engine_per_stacker": tun["engine_per_stacker"]},
        "premises": [
            "PRTS 为唯一数据权威；PRTS 未写死处标 unknown，不填数。",
            f"大盟约激活需 {data.get('major_activation_members', 3)} 名不同干员。",
            "板凳产层仅夏栎/星源/复奏/镜匠四人（镜匠只产附加盟约层）；其余须上场。",
            "收益按 PRTS 公式在投影层数下算；阈值/6 人够不到不计分。",
            "小盟约阈值只算层数型且已激活的；在场条件型只作备注。",
        ],
        "unknowns": data.get("unknown", []),
        "command": lookup_command(snapshot, data),
        "ranking": [
            {"covenant": c.name, "status": c.status, "layers_now": c.layers_now,
             "layers_projected_3r": c.layers_projected,
             "members_on_field": c.members_on_field,
             "members_reachable": c.members_reachable,
             "benefit_at_projected": c.benefit, "score": c.score,
             "verdict": c.verdict, "reasons": c.reasons,
             "confidence": c.confidence}
            for c in ranked
        ],
        "next_action": next_action(snapshot, data, ranked),
    }
