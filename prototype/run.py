"""离线跑引擎：python3 run.py [快照 JSON] [--pretty]"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from engine import decide, load_snapshot  # noqa: E402


def main() -> int:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("examples/snapshot_example.json")
    result = decide(load_snapshot(path))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
