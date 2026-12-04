"""sync_prts.py 的测试：解析器 fixture + diff 口径。

只测解析与比对逻辑，不联网（fetch 不在这里测；联网实跑走 CI）。
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sync_prts import (  # noqa: E402
    clean_avatar_name,
    diff_operators,
    parse_operator_page,
    trait_numbers,
)

# 按 MediaWiki 表格结构手写的最小 fixture：两行正常 + 一行双头像（应警告跳过）。
FIXTURE_HTML = """<html><body><table class="wikitable">
<tr><th>预设/原型干员</th><th>盟约</th><th>特质</th></tr>
<tr>
<td><a><img alt="头像_艾丝黛尔"></a></td>
<td><img alt="卫戍协议_盟约_萨尔贡"><img alt="卫戍协议_盟约_独行"></td>
<td><img alt="卫戍协议_特质类型_持续叠加">
持续叠加&lt;战斗中&gt;每次开启技能时使已激活的【萨尔贡】层数+3（每回合至多叠加3层）<br>
&lt;战斗中&gt;每次开启技能时使已激活的【萨尔贡】层数+6（每回合至多叠加6层）</td>
</tr>
<tr>
<td><a><img alt="头像_幽灵鲨"></a></td>
<td><img alt="卫戍协议_盟约_阿戈尔"></td>
<td><img alt="卫戍协议_特质类型_持续叠加">
持续叠加&lt;战斗中&gt;每次开启技能时使已激活的【阿戈尔】层数+1（每回合至多叠加1层）<br>
&lt;战斗中&gt;每次开启技能时使已激活的【阿戈尔】层数+2（每回合至多叠加2层）</td>
</tr>
<tr>
<td><a><img alt="头像_卡涅利安"></a><a><img alt="头像_Pith（卫戍协议）"></a></td>
<td><img alt="卫戍协议_盟约_谢拉格"></td>
<td>整备能力&lt;获得时&gt;获得一件"迅捷作战粮"</td>
</tr>
</table></body></html>
"""

# 本地数据（按 operators.json 的字段口径手写两条）。
LOCAL = {
    "艾丝黛尔": {
        "name": "艾丝黛尔",
        "covenants": ["萨尔贡", "独行"],
        "trait": "战斗中，每次开启技能时+1（精锐+2；每回合至多叠加 2/4 层）",
        "trait_elite": None,
    },
    "幽灵鲨": {
        "name": "幽灵鲨",
        "covenants": ["阿戈尔"],
        "trait": "战斗中，每次开启技能时+1（精锐+2；每回合至多叠加 1/2 层）",
        "trait_elite": None,
    },
    "折光": {
        "name": "折光",
        "covenants": ["莱塔尼亚"],
        "trait": "休整期结束时+4（精锐+8）",
        "trait_elite": None,
    },
}


class TestParser(unittest.TestCase):
    def test_parses_two_normal_rows(self):
        ops, warnings = parse_operator_page(FIXTURE_HTML)
        self.assertEqual([o["name"] for o in ops], ["艾丝黛尔", "幽灵鲨"])

    def test_avatar_suffix_stripped(self):
        self.assertEqual(clean_avatar_name("头像_Pith（卫戍协议）"), "Pith")
        self.assertEqual(clean_avatar_name("头像_艾丝黛尔"), "艾丝黛尔")

    def test_covenants_and_kind_parsed(self):
        ops, _ = parse_operator_page(FIXTURE_HTML)
        self.assertEqual(ops[0]["covenants"], ["萨尔贡", "独行"])
        self.assertEqual(ops[0]["kind"], "持续叠加")

    def test_initial_elite_split(self):
        ops, _ = parse_operator_page(FIXTURE_HTML)
        self.assertIn("+3", ops[0]["trait_initial"])
        self.assertIn("+6", ops[0]["trait_elite"])
        self.assertIn("至多叠加3层", ops[0]["trait_initial"])

    def test_double_avatar_row_warned_and_skipped(self):
        ops, warnings = parse_operator_page(FIXTURE_HTML)
        self.assertEqual(len(ops), 2)
        self.assertEqual(len(warnings), 1)
        self.assertIn("卡涅利安", warnings[0])
        self.assertIn("Pith", warnings[0])

    def test_empty_page_parses_zero(self):
        ops, warnings = parse_operator_page("<html><body>no table</body></html>")
        self.assertEqual(ops, [])


class TestDiff(unittest.TestCase):
    def test_changed_numbers_flagged(self):
        # 实抓艾丝黛尔 +3/+6，本地 +1/+2：必须报变化。
        ops, _ = parse_operator_page(FIXTURE_HTML)
        result = diff_operators(ops, LOCAL)
        changed = {c["name"]: c for c in result["changed"]}
        self.assertIn("艾丝黛尔", changed)
        self.assertIn("特质数字不同", changed["艾丝黛尔"]["reasons"][0])

    def test_matching_numbers_clean(self):
        # 幽灵鲨两边都是 +1/+2、至多 1/2：不报。
        ops, _ = parse_operator_page(FIXTURE_HTML)
        result = diff_operators(ops, LOCAL)
        self.assertNotIn("幽灵鲨", {c["name"] for c in result["changed"]})
        self.assertEqual(result["clean"], 1)

    def test_missing_local_operator_reported_removed(self):
        # 折光在本地有、实抓 fixture 里没有：报"本地多出"，不静默删。
        ops, _ = parse_operator_page(FIXTURE_HTML)
        result = diff_operators(ops, LOCAL)
        self.assertEqual([r["name"] for r in result["removed"]], ["折光"])

    def test_covenant_mismatch_flagged(self):
        # 实抓折光多了精准盟约：盟约集合不同要报。
        live = [{
            "name": "折光",
            "covenants": ["莱塔尼亚", "精准"],
            "kind": "持续叠加",
            "trait_initial": "休整期结束时+4",
            "trait_elite": "休整期结束时+8",
            "trait_raw": "",
        }]
        result = diff_operators(live, LOCAL)
        self.assertEqual(len(result["changed"]), 1)
        self.assertIn("盟约不同", result["changed"][0]["reasons"][0])

    def test_trait_numbers_sorted(self):
        self.assertEqual(trait_numbers("每回合至多叠加 2/4 层，+1（精锐+2）"),
                         ["1", "2", "2", "4"])


class TestFailureReports(unittest.TestCase):
    """T8 收尾：抓取/解析失败时也要留报告（CI artifact 里能查原因），
    数据文件未改动，退出码为 2。"""

    def test_parse_failure_writes_report_and_returns_2(self):
        import tempfile
        import json as _json
        from sync_prts import main
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp) / "empty.html"
            empty.write_text("<html><body>no table</body></html>",
                             encoding="utf-8")
            report_dir = Path(tmp) / "report"
            rc = main(["--check", "--from-file", str(empty),
                       "--write-report", str(report_dir)])
            self.assertEqual(rc, 2)
            report = _json.loads(
                (report_dir / "sync_report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "parse_failed")
            self.assertEqual(report["live_count"], 0)
            self.assertIn("解析失败",
                          (report_dir / "sync_report.md").read_text(encoding="utf-8"))

    def test_fetch_failure_writes_report_and_returns_2(self):
        import tempfile
        import json as _json
        import sync_prts
        orig = sync_prts.fetch_html
        sync_prts.fetch_html = lambda url, timeout=30: (_ for _ in ()).throw(
            RuntimeError("HTTP Error 403: Forbidden"))
        try:
            with tempfile.TemporaryDirectory() as tmp:
                report_dir = Path(tmp) / "report"
                rc = sync_prts.main(["--check", "--write-report",
                                     str(report_dir)])
                self.assertEqual(rc, 2)
                report = _json.loads(
                    (report_dir / "sync_report.json").read_text(encoding="utf-8"))
                self.assertEqual(report["status"], "fetch_failed")
                self.assertIn("403", report["error"])
        finally:
            sync_prts.fetch_html = orig


if __name__ == "__main__":
    unittest.main()
