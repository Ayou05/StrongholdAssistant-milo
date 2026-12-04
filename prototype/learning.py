#!/usr/bin/env python3
"""学习层最小闭环（T5）。

流程：攻略（森空岛 / B 站 / NGA 等，记来源）-> 结构化成阵容 / 指令 /
循环 / 逐回合节奏 / 前提 -> 进待验证区由引擎演算 -> 四档裁决。

四档（VISION.md / NEXT_TASKS.md T5）：
- verified：引擎算出的主打盟约、判定与攻略主张一致，且无修正项。
- verified_with_corrections：主打一致，但有可列出的修正（名字按 PRTS
  正式名纠正、推荐策略效果未核实、主打未激活须先补启动件、
  小盟约阈值在当前投影内够不到，等等）。可展示，但必须连同修正一起展示。
- rejected：主打被禁 / 判别碰 / 引擎头名不是它且得分为 0 /
  核心干员全部离池。不可展示。
- needs_human_review：标题主张是引擎当前算不了的东西（例如“后期上
  300 层”，3 回合上限投影只有 24 层），即使开局部分算对了也不放行。
  不可展示，等长线证据或人工裁决。

硬门（T5 验收 A5）：
- 只有前两档能进策略库、进速查结论区；`conclusions_zone()` 对后两档
  直接拒绝写入，未经引擎验证的内容不许进速查结论区。
- 展示时必须带出处（平台 / 作者 / 链接 / 发布时间）与演算依据
  （引擎得分、判定、置信度、修正清单）。
- 维护者（用户）自己的说法只算一家，不免检：本模块不区分作者身份，
  所有攻略走同一验证门。
- 点赞 / 收藏 / 导入次数不进裁决；作者自称“纸上谈兵”/未实测记为
  flag，不直接否决，但必须随结论一起展示。

本模块只做裁决，不改数据、不改引擎规则。离线、零依赖、零大模型调用。
已知分歧 R2（谢拉格命根-ban）不在本模块裁决：那是引擎规则待裁决项，
记在 replay_cases.json R2 的 discrepancy 里，本模块不碰。

用法：
    python3 learning.py [--guides learning/guides.json]
    python3 learning.py --write-verdicts learning/
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from engine import decide, load_data, load_snapshot, lookup_command  # noqa: E402
from pool import in_pool  # noqa: E402

VERDICTS = (
    "verified",
    "verified_with_corrections",
    "rejected",
    "needs_human_review",
)
DISPLAYABLE = {"verified", "verified_with_corrections"}


def load_guides(path: str | Path) -> list[dict]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return data["guides"]


def _canonical_name(name: str, data: dict) -> str | None:
    """按 PRTS 正式名纠正攻略里的简称：唯一包含 / 被包含匹配才认。

    例如攻略写“格雷伊”，operators.json 正式名是“承曦格雷伊”，
    唯一匹配就给出纠正建议；多义或无匹配时返回 None，不猜。
    """
    ops = data.get("operators", {})
    if name in ops:
        return name
    cands = [n for n in ops if name in n or n in name]
    return cands[0] if len(cands) == 1 else None


def _check_core_operators(guide: dict, snapshot: dict, data: dict
                          ) -> tuple[list[str], list[str]]:
    """核心干员逐名核对：不在名单 / 被禁离池 / 正式名纠正。

    返回 (corrections, banned_out)。子集离池只记修正；全部离池由
    调用方判 rejected。
    """
    corrections: list[str] = []
    banned_out: list[str] = []
    for name in guide["claim"].get("core_operators", []):
        canon = _canonical_name(name, data)
        if canon is None:
            corrections.append(
                f"核心干员“{name}”不在 PRTS 全量名单里，未核实，"
                "不参与本次演算")
            continue
        if canon != name:
            corrections.append(
                f"“{name}”按 PRTS 正式名应为“{canon}”，已按正式名演算")
        ok, reason = in_pool(canon, snapshot, data)
        if not ok:
            banned_out.append(f"{canon}：{reason}")
    return corrections, banned_out


def verify_guide(guide: dict, data: dict | None = None,
                 snapshot: dict | None = None) -> dict:
    """对一篇结构化攻略做引擎演算，给出四档裁决 + 证据 + 修正清单。"""
    data = data or load_data()
    snapshot = snapshot or guide["snapshot"]
    claim = guide["claim"]
    main = claim["main_covenant"]
    result = decide(snapshot, data)
    ranking = {r["covenant"]: r for r in result["ranking"]}
    main_row = ranking[main]
    top = result["ranking"][0]
    corrections, banned_out = _check_core_operators(guide, snapshot, data)

    # 指令核对：策略是否在 61 条名单里、效果是否已核实。
    command = claim.get("command")
    command_evidence = None
    if command:
        command_evidence = lookup_command({"command": command}, data)
        if not command_evidence["known"]:
            corrections.append(f"指令“{command}”不在 PRTS 策略报告 61 条名单里")
        elif not command_evidence.get("effect_verified"):
            corrections.append(
                f"指令“{command}”的效果未核实（61 条策略仅 8 条已核实），"
                "本演算未计入该指令的效果")

    # 主打未激活：阵容还没凑够 3 人，须先补启动件。
    if main_row["members_on_field"] < 3:
        corrections.append(
            f"主打 {main} 场上只有 {main_row['members_on_field']}/3 人，未激活；"
            f"引擎下一步是“{result['next_action']['action']}”，"
            "先凑启动件再谈收益")

    # 小盟约阈值主张：引擎不投影小盟约层数，够不到与否算不出来，
    # 记修正、不冒充已验证。
    for th in claim.get("threshold_claims", []):
        corrections.append(
            f"小盟约 {th['minor']} {th['layers']} 层主张未验证："
            "引擎只投影大盟约层数，不投影小盟约层数，3 回合内够不到与否算不出来")

    # 来源自述：作者自称纸上谈兵 / 未实测，记 flag，随结论一起展示。
    flags: list[str] = []
    source_note = (guide.get("source", {}).get("note") or "")
    if "纸上谈兵" in source_note or "未实测" in source_note:
        flags.append(f"来源自述：{source_note}")

    # 长线标题主张：引擎 3 回合上限投影算不了，须人工裁决。
    long_horizon = claim.get("long_horizon_claim")
    evidence = {
        "engine_top": top["covenant"],
        "engine_top_score": top["score"],
        "main_score": main_row["score"],
        "main_verdict": main_row["verdict"],
        "main_confidence": main_row["confidence"],
        "main_layers_projected_3r": main_row["layers_projected_3r"],
        "main_reasons": main_row["reasons"],
        "next_action": result["next_action"]["action"],
        "banned_out_core": banned_out,
        "command": command_evidence,
    }

    verdict: str
    if (snapshot.get("majors", {}).get(main, {}).get("status") == "banned"
            or main_row["verdict"] == "别碰"
            or (top["covenant"] != main and main_row["score"] == 0)
            or (claim.get("core_operators") and len(banned_out) >= len(
                claim["core_operators"]))):
        verdict = "rejected"
    elif long_horizon and main_row["layers_projected_3r"] < long_horizon["layers"]:
        verdict = "needs_human_review"
        flags.append(
            f"标题主张“{long_horizon['text']}”未验证：引擎 3 回合上限投影"
            f"只有 {main_row['layers_projected_3r']} 层，"
            f"够不到 {long_horizon['layers']} 层，长线部分须人工裁决或补长线证据")
    elif corrections or flags or banned_out:
        verdict = "verified_with_corrections"
    else:
        verdict = "verified"

    return {
        "guide_id": guide["id"],
        "title": guide["title"],
        "source": guide["source"],
        "claim": {
            "main_covenant": main,
            "core_operators": claim.get("core_operators", []),
            "command": command,
            "loop": claim.get("loop"),
        },
        "verdict": verdict,
        "displayable": verdict in DISPLAYABLE,
        "corrections": corrections + (
            [f"核心干员离池：{b}" for b in banned_out] if banned_out else []),
        "flags": flags,
        "evidence": evidence,
    }


def verify_all(guides: list[dict], data: dict | None = None) -> list[dict]:
    data = data or load_data()
    return [verify_guide(g, data) for g in guides]


def displayable_guides(verdicts: list[dict]) -> list[dict]:
    """只有前两档能展示；展示内容必须带出处与演算依据。"""
    return [v for v in verdicts if v["verdict"] in DISPLAYABLE]


def conclusions_zone(verdicts: list[dict]) -> dict:
    """速查结论区：只收前两档；后两档试图写入直接拒绝。

    未经引擎验证的内容不许进速查结论区——这条是硬门，不是建议。
    """
    blocked = [v for v in verdicts if v["verdict"] not in DISPLAYABLE]
    if blocked:
        raise ValueError(
            "结论区拒绝写入：以下攻略未通过引擎验证，不可进速查结论区："
            + "、".join(f"{v['guide_id']}（{v['verdict']}）" for v in blocked)
            + "。先补证据或人工裁决，再重新演算。")
    return {
        "gate": "T5 学习层验证门：仅 verified / verified_with_corrections 可进结论区",
        "entries": [
            {
                "guide_id": v["guide_id"],
                "title": v["title"],
                "source": v["source"],
                "verdict": v["verdict"],
                "main_covenant": v["claim"]["main_covenant"],
                "engine": {
                    "top": v["evidence"]["engine_top"],
                    "main_score": v["evidence"]["main_score"],
                    "main_verdict": v["evidence"]["main_verdict"],
                    "main_confidence": v["evidence"]["main_confidence"],
                    "next_action": v["evidence"]["next_action"],
                },
                "corrections": v["corrections"],
                "flags": v["flags"],
            }
            for v in verdicts
        ],
    }


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="学习层最小闭环：攻略结构化 -> 引擎演算 -> 四档裁决")
    ap.add_argument("--guides", type=Path, default=Path(__file__).parent / "learning" / "guides.json")
    ap.add_argument("--write-verdicts", type=Path, default=None,
                    help="把裁决结果写到该目录的 verdicts.json")
    args = ap.parse_args(argv)
    verdicts = verify_all(load_guides(args.guides))
    for v in verdicts:
        print(f"{v['guide_id']} {v['title']}：{v['verdict']}"
              f"（主打 {v['claim']['main_covenant']}，"
              f"引擎头名 {v['evidence']['engine_top']} "
              f"{v['evidence']['main_score']} 分 / {v['evidence']['main_verdict']}）")
        for c in v["corrections"]:
            print(f"  修正：{c}")
        for f in v["flags"]:
            print(f"  标记：{f}")
    print(f"可展示 {len(displayable_guides(verdicts))}/{len(verdicts)} 篇；"
          "其余不可进速查结论区。")
    if args.write_verdicts is not None:
        args.write_verdicts.mkdir(parents=True, exist_ok=True)
        (args.write_verdicts / "verdicts.json").write_text(
            json.dumps(verdicts, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"裁决已写到：{args.write_verdicts / 'verdicts.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
