"""一局计划汇总（T4）：decide + 抓人顺序 + 升本三选一 + 摆位 + 穷举 + 难度检查。

用法：
    python3 plan.py [快照 JSON] [--slots slots.json]
输出一份 JSON：每块的结论、理由、置信度与口径标签都在里面，
不调大模型、不联网，同一快照反复算结果完全相同。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from difficulty import (anti_air_gap, difficulty_curve, early_air_risk,  # noqa: E402
                        synthesis_vs_upgrade)
from engine import decide, load_data, load_snapshot  # noqa: E402
from exhaustive import search  # noqa: E402
from pick_order import best_of_three, greedy_sequence, rank_shop  # noqa: E402
from placement import best_placement  # noqa: E402
from upgrade import upgrade_options  # noqa: E402


def plan(snapshot: dict, data: dict | None = None,
         slots: list[dict] | None = None) -> dict:
    data = data or load_data()
    level = int(snapshot.get("difficulty_level", 0) or 0)
    rnd = int(snapshot.get("round", 1))
    out = {
        "decide": decide(snapshot, data),
        "pick_order": rank_shop(snapshot, data),
        "greedy_sequence": greedy_sequence(snapshot, data),
        "upgrade_options": upgrade_options(snapshot, data),
        "placement": best_placement(snapshot, data, slots),
        "exhaustive_search": search(snapshot, data),
        "difficulty": {
            "curve": difficulty_curve(level) if level else None,
            "early_air_risk": (early_air_risk(level, rnd)
                               if level else None),
            "anti_air_gap": anti_air_gap(snapshot, data),
        },
        "synthesis_vs_upgrade": synthesis_vs_upgrade(
            snapshot, data,
            lambda s, d, t: best_of_three(s, d, t)["value"]),
    }
    return out


def main() -> int:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("examples/snapshot_example.json")
    slots = None
    if "--slots" in sys.argv:
        slots = json.loads(Path(sys.argv[sys.argv.index("--slots") + 1]).read_text(encoding="utf-8"))
    result = plan(load_snapshot(path), slots=slots)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
