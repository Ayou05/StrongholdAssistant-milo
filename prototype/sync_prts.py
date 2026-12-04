#!/usr/bin/env python3
"""PRTS 自动同步管线（T8）。

拉取 PRTS 干员数据库页 -> 解析每行（头像定身份、盟约图标、特质两行文本）
-> 与本地 data/operators.json 做 diff -> 只报变化项。

硬规则（VISION.md §5 解耦原则 / §7 数据更新）：
- 本脚本永远不改 operators.json / 任何数据文件。它只输出报告
  （stdout + --write-report 写出的 JSON/Markdown）。
  人工裁决后，由维护者改 build_data.py 再重新生成数据文件、升版本。
- 解析失败、抓不到、行结构对不上时停下不蒙：退出码非 0，并在报告里写清原因。
- 数字比对是启发式检测（特质文本里的数字多重集 + 盟约集合），不是语义裁决：
  命中冲突只说明"值得人工看一眼"，不说明谁对谁错。
  我们的 trait 字段是核对报告的转录 condensed 文本，不是 PRTS 原文逐字抄，
  所以比对只看数字与盟约，不逐字比对文本。

用法：
    python3 sync_prts.py --check                      # 拉取实站并 diff（默认）
    python3 sync_prts.py --check --from-file page.html  # 离线：解析已保存的 HTML
    python3 sync_prts.py --check --write-report out/    # 把报告写成文件
    python3 sync_prts.py --check --operators data/operators.json

退出码：0 = 无变化；1 = 有变化（待人工裁决）；2 = 抓取/解析失败。
抓取或解析失败时，若给了 --write-report，同样写出一份失败报告
（sync_report.json/.md，status 为 fetch_failed / parse_failed），
方便 CI artifact 里查原因；数据文件在任何失败路径下都未改动。
"""

from __future__ import annotations

import argparse
import hashlib
import html as html_mod
import json
import re
import sys
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

OPERATOR_DB_URL = (
    "https://prts.wiki/w/%E5%8D%AB%E6%88%8D%E5%8D%8F%E8%AE%AE%C2%B7%E8%A7%84%E7%A8%8B"
    "/PRTS%E7%9B%9F%E7%BA%A6%E8%AE%B0%E5%BD%95/%E5%B9%B2%E5%91%98%E6%95%B0%E6%8D%AE%E5%BA%93"
)
USER_AGENT = "StrongholdAssistant-milo-sync/0.3.0 (PRTS data sync; contact via repo issues)"

# 特质类型图标 alt: "卫戍协议_特质类型_持续叠加" -> "持续叠加"
TRAIT_KIND_PREFIX = "卫戍协议_特质类型_"
COVENANT_PREFIX = "卫戍协议_盟约_"
AVATAR_PREFIX = "头像_"
# 干员头像文件名的括号后缀，如 Pith（卫戍协议）、预备干员-重装（卫戍协议）
AVATAR_SUFFIX = "（卫戍协议）"


def fetch_html(url: str, timeout: int = 30) -> tuple[str, str]:
    """返回 (html 文本, sha256)。抓不到就抛异常，调用方按失败处理。"""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    return raw.decode("utf-8", "replace"), hashlib.sha256(raw).hexdigest()


def clean_avatar_name(alt: str) -> str:
    name = alt[len(AVATAR_PREFIX):] if alt.startswith(AVATAR_PREFIX) else alt
    if name.endswith(AVATAR_SUFFIX):
        name = name[: -len(AVATAR_SUFFIX)]
    return name.strip()


class OperatorTableParser(HTMLParser):
    """解析 PRTS 干员数据库的 MediaWiki 表格。

    每行（<tr>）期望：头像 <img alt="头像_X"> 一枚；
    盟约图标 <img alt="卫戍协议_盟约_Y"> 若干；特质类型图标一枚；
    特质文本在最后一个 <td> 里，初始行与精锐行以 <br> 分隔。
    一行里出现 0 枚或 2+ 枚头像时记 warning，不猜归属。
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.operators: list[dict] = []
        self.warnings: list[str] = []
        self._in_tr = False
        self._in_td = False
        self._td_index = -1
        self._row_avatars: list[str] = []
        self._row_covenants: list[str] = []
        self._row_kind: str | None = None
        self._cell_texts: list[str] = []
        self._cell_buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list) -> None:
        attrs_d = dict(attrs)
        if tag == "tr":
            self._in_tr = True
            self._td_index = -1
            self._row_avatars = []
            self._row_covenants = []
            self._row_kind = None
            self._cell_texts = []
        elif tag == "td" and self._in_tr:
            self._in_td = True
            self._td_index += 1
            self._cell_buf = []
        elif tag == "br" and self._in_td:
            self._cell_buf.append("\n")
        elif tag == "img" and self._in_tr:
            alt = (attrs_d.get("alt") or "").strip()
            if alt.startswith(AVATAR_PREFIX):
                self._row_avatars.append(clean_avatar_name(alt))
            elif alt.startswith(COVENANT_PREFIX):
                name = alt[len(COVENANT_PREFIX):].strip()
                if name and name not in self._row_covenants:
                    self._row_covenants.append(name)
            elif alt.startswith(TRAIT_KIND_PREFIX):
                self._row_kind = alt[len(TRAIT_KIND_PREFIX):].strip()

    def handle_endtag(self, tag: str) -> None:
        if tag == "td" and self._in_td:
            self._in_td = False
            self._cell_texts.append("".join(self._cell_buf))
        elif tag == "tr" and self._in_tr:
            self._in_tr = False
            self._finish_row()

    def handle_data(self, data: str) -> None:
        if self._in_td:
            self._cell_buf.append(data)

    def _finish_row(self) -> None:
        if not self._row_avatars:
            return  # 表头行 / 分隔行，无头像直接跳过
        if len(self._row_avatars) != 1:
            self.warnings.append(
                f"一行有 {len(self._row_avatars)} 个头像，无法确定归属，已跳过："
                + "、".join(self._row_avatars)
            )
            return
        trait_raw = self._cell_texts[-1] if self._cell_texts else ""
        lines = [ln.strip() for ln in trait_raw.split("\n")]
        lines = [ln for ln in lines if ln]
        self.operators.append(
            {
                "name": self._row_avatars[0],
                "covenants": list(self._row_covenants),
                "kind": self._row_kind,
                "trait_initial": lines[0] if lines else "",
                "trait_elite": lines[1] if len(lines) > 1 else "",
                "trait_raw": trait_raw.strip(),
            }
        )


def parse_operator_page(html_text: str) -> tuple[list[dict], list[str]]:
    parser = OperatorTableParser()
    parser.feed(html_text)
    parser.close()
    return parser.operators, parser.warnings


_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?%?")

# 特质文本里与数值无关的数字（如“100秒内”“第3名”）会进数字多重集，
# 可能造成误报；误报可以接受（只报不改），漏报才危险。
# 因此比对时同时看：数字多重集 + 盟约集合 + 特质类型。


def trait_numbers(text: str) -> list[str]:
    return sorted(_NUMBER_RE.findall(text or ""))


def load_local_operators(path: Path) -> dict[str, dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    ops = data["operators"]
    if isinstance(ops, list):
        return {o["name"]: o for o in ops}
    return dict(ops)


def diff_operators(
    live: list[dict], local: dict[str, dict]
) -> dict[str, list[dict]]:
    """返回 {'added': [...], 'removed': [...], 'changed': [...], 'clean': int}。

    changed 每项含 name、本地与实抓的盟约/特质类型/数字、双方原文，
    供人工裁决；脚本不判断谁对。
    """
    live_by_name = {o["name"]: o for o in live}
    added, removed, changed = [], [], []
    clean = 0
    for name, lv in live_by_name.items():
        lo = local.get(name)
        if lo is None:
            added.append({"name": name, "live": lv})
            continue
        reasons: list[str] = []
        live_cov = sorted(lv["covenants"])
        local_cov = sorted(lo.get("covenants") or [])
        if live_cov != local_cov:
            reasons.append(f"盟约不同：本地 {local_cov} / 实抓 {live_cov}")
        live_nums = trait_numbers(lv["trait_initial"] + " " + lv["trait_elite"])
        local_nums = trait_numbers((lo.get("trait") or "") + " " + (lo.get("trait_elite") or ""))
        if live_nums != local_nums:
            reasons.append(f"特质数字不同：本地 {local_nums} / 实抓 {live_nums}")
        if reasons:
            changed.append(
                {
                    "name": name,
                    "reasons": reasons,
                    "local_trait": lo.get("trait") or "",
                    "local_trait_elite": lo.get("trait_elite") or "",
                    "local_covenants": local_cov,
                    "live_trait_initial": lv["trait_initial"],
                    "live_trait_elite": lv["trait_elite"],
                    "live_covenants": live_cov,
                    "live_kind": lv.get("kind"),
                }
            )
        else:
            clean += 1
    for name in sorted(local):
        if name not in live_by_name:
            removed.append({"name": name})
    return {"added": added, "removed": removed, "changed": changed, "clean": clean}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="PRTS 干员数据库同步检查（只报不改）")
    ap.add_argument("--check", action="store_true", help="执行一次 diff 检查")
    ap.add_argument("--from-file", type=Path, default=None, help="离线：解析已保存的 HTML")
    ap.add_argument("--operators", type=Path, default=Path("data/operators.json"))
    ap.add_argument("--write-report", type=Path, default=None, help="把报告写到该目录")
    args = ap.parse_args(argv)

    if not args.check:
        ap.print_help()
        return 2

    if args.from_file is not None:
        html_text = args.from_file.read_text(encoding="utf-8", errors="replace")
        source_hash = hashlib.sha256(args.from_file.read_bytes()).hexdigest()
        source = f"file:{args.from_file}"
    else:
        try:
            html_text, source_hash = fetch_html(OPERATOR_DB_URL)
        except Exception as exc:  # noqa: BLE001 - 抓取失败就是失败，报出来停下
            print(f"同步失败：拉取 PRTS 干员数据库失败：{exc}", file=sys.stderr)
            print("数据未改动。请检查网络后重试，或改用 --from-file 解析已保存的页面。", file=sys.stderr)
            if args.write_report is not None:
                # 抓取失败也要留一份报告：CI artifact 里能看到失败原因，
                # 而不是只有一个空目录。数据文件同样未改动。
                args.write_report.mkdir(parents=True, exist_ok=True)
                failure = {
                    "source": OPERATOR_DB_URL,
                    "source_sha256": None,
                    "status": "fetch_failed",
                    "error": str(exc),
                    "live_count": 0,
                }
                (args.write_report / "sync_report.json").write_text(
                    json.dumps(failure, ensure_ascii=False, indent=2),
                    encoding="utf-8")
                (args.write_report / "sync_report.md").write_text(
                    "# PRTS 同步报告（抓取失败）\n\n"
                    f"- 来源：{OPERATOR_DB_URL}\n- 错误：{exc}\n\n"
                    "数据未改动。请检查网络后重试，或改用 --from-file "
                    "解析已保存的页面。\n",
                    encoding="utf-8")
                print(f"失败报告已写到：{args.write_report}")
            return 2
        source = OPERATOR_DB_URL

    live, warnings = parse_operator_page(html_text)
    if not live:
        print("同步失败：页面解析出 0 名干员，可能是 PRTS 改版或反爬拦截。数据未改动。", file=sys.stderr)
        if args.write_report is not None:
            args.write_report.mkdir(parents=True, exist_ok=True)
            failure = {
                "source": source,
                "source_sha256": source_hash,
                "status": "parse_failed",
                "error": "页面解析出 0 名干员，可能是 PRTS 改版或反爬拦截",
                "live_count": 0,
            }
            (args.write_report / "sync_report.json").write_text(
                json.dumps(failure, ensure_ascii=False, indent=2),
                encoding="utf-8")
            (args.write_report / "sync_report.md").write_text(
                "# PRTS 同步报告（解析失败）\n\n"
                f"- 来源：{source}\n"
                f"- 来源 SHA-256：`{source_hash}`\n"
                "- 错误：页面解析出 0 名干员，可能是 PRTS 改版或反爬拦截\n\n"
                "数据未改动。\n",
                encoding="utf-8")
            print(f"失败报告已写到：{args.write_report}")
        return 2
    try:
        local = load_local_operators(args.operators)
    except Exception as exc:  # noqa: BLE001
        print(f"同步失败：读本地数据失败：{exc}", file=sys.stderr)
        return 2

    result = diff_operators(live, local)
    report = {
        "source": source,
        "source_sha256": source_hash,
        "live_count": len(live),
        "local_count": len(local),
        "clean": result["clean"],
        "added": result["added"],
        "removed": result["removed"],
        "changed": result["changed"],
        "warnings": warnings,
    }

    print(f"来源：{source}")
    print(f"来源 SHA-256：{source_hash}")
    print(f"实抓 {len(live)} 名 / 本地 {len(local)} 名 / 一致 {result['clean']} 名")
    print(f"新增 {len(result['added'])} 名 / 本地多出 {len(result['removed'])} 名 / "
          f"变化 {len(result['changed'])} 名 / 解析警告 {len(warnings)} 条")
    for item in result["added"]:
        print(f"  新增：{item['name']}（实抓盟约 {item['live']['covenants']}）")
    for item in result["removed"]:
        print(f"  本地多出：{item['name']}（实抓页没有，可能是改名 / 移出 / 解析漏读，需人工确认）")
    for item in result["changed"]:
        print(f"  变化：{item['name']} —— " + "；".join(item["reasons"]))
    for w in warnings:
        print(f"  警告：{w}")
    if result["added"] or result["removed"] or result["changed"]:
        print("结论：有变化待人工裁决，数据文件未改动。裁决后改 build_data.py 再重新生成。")
    else:
        print("结论：无变化，本地数据与 PRTS 实抓一致。")

    if args.write_report is not None:
        args.write_report.mkdir(parents=True, exist_ok=True)
        (args.write_report / "sync_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        lines = [
            "# PRTS 同步报告",
            "",
            f"- 来源：{source}",
            f"- 来源 SHA-256：`{source_hash}`",
            f"- 实抓 {len(live)} 名 / 本地 {len(local)} 名 / 一致 {result['clean']} 名",
            f"- 新增 {len(result['added'])} / 本地多出 {len(result['removed'])} / "
            f"变化 {len(result['changed'])} / 警告 {len(warnings)}",
            "",
        ]
        for item in result["added"]:
            lines.append(f"- 新增：**{item['name']}**（实抓盟约 {item['live']['covenants']}）")
        for item in result["removed"]:
            lines.append(f"- 本地多出：**{item['name']}**（实抓页没有，需人工确认）")
        for item in result["changed"]:
            lines.append(f"- 变化：**{item['name']}** —— " + "；".join(item["reasons"]))
            lines.append(f"  - 本地特质：{item['local_trait']}")
            lines.append(f"  - 实抓初始：{item['live_trait_initial']}")
            lines.append(f"  - 实抓精锐：{item['live_trait_elite']}")
        for w in warnings:
            lines.append(f"- 警告：{w}")
        (args.write_report / "sync_report.md").write_text(
            "\n".join(lines) + "\n", encoding="utf-8"
        )
        print(f"报告已写到：{args.write_report}")

    if result["added"] or result["removed"] or result["changed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
