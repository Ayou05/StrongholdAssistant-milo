"""T2 数据全量测试：144 干员 / 16 小盟约 / 61 策略，逐项对 PRTS 核对结论。

只用标准库 unittest，离线跑。任何一条失败都意味着数据与 PRTS 核对报告不一致。
"""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data"


def load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


class TestCounts(unittest.TestCase):
    def test_operator_counts(self):
        ops = load("operators.json")
        self.assertEqual(ops["count"], 144)
        self.assertEqual(len(ops["operators"]), 144)
        self.assertEqual(ops["layer_granting"], 88)
        self.assertEqual(ops["non_stacker"], 56)
        for tier, n in [(1, 20), (2, 24), (3, 27), (4, 27), (5, 26), (6, 20)]:
            got = [o for o in ops["operators"].values() if o["tier"] == tier]
            self.assertEqual(len(got), n, f"tier {tier}")

    def test_minor_counts(self):
        minors = load("minors.json")
        self.assertEqual(minors["count"], 16)
        self.assertEqual(len(minors["minors"]), 16)

    def test_strategy_counts(self):
        s = load("strategies.json")
        self.assertEqual(s["count"], 61)
        self.assertEqual(s["generic"], 44)
        self.assertEqual(s["covenant_type"], 17)
        self.assertEqual(s["effect_verified"], 8)

    def test_bench_stackers_exactly_four(self):
        # 只有夏栎、星源、复奏、镜匠四人特质明写整备区生效。
        ops = load("operators.json")["operators"]
        bench = sorted(n for n, o in ops.items() if o.get("bench"))
        self.assertEqual(bench, ["复奏", "夏栎", "星源", "镜匠"])

    def test_every_operator_has_covenants(self):
        ops = load("operators.json")["operators"]
        for name, o in ops.items():
            self.assertTrue(o["covenants"], name)
            self.assertIn(o["tier"], (1, 2, 3, 4, 5, 6), name)


class TestKnownPits(unittest.TestCase):
    def test_zheguang_must_be_on_field(self):
        # 折光：特质无整备区生效字样，必须上场。
        ops = load("operators.json")["operators"]
        self.assertFalse(ops["折光"]["bench"])
        self.assertEqual(ops["折光"]["gains"]["莱塔尼亚"], {"base": 3, "elite": 6})
        self.assertEqual(ops["折光"]["gains"]["精准"], {"base": 3, "elite": 6})

    def test_investor_threshold_is_100(self):
        # 投资人 100 层才触发 3 次；最脆 5 人/激活 3。
        minors = load("minors.json")["minors"]
        inv = minors["投资人"]
        self.assertEqual(inv["activation"], "3人")
        self.assertEqual(len(inv["members"]), 5)
        self.assertEqual(inv["thresholds"][0]["layers"], 100)
        self.assertTrue(inv["bench_activation"])

    def test_argor_swallow(self):
        # 阿戈尔：吞噬 5000 点、6 人前 3 名复活。
        majors = load("covenants.json")["majors"]
        formula = majors["阿戈尔"]["formula"]
        self.assertIn("5000", formula)
        self.assertIn("前3名", majors["阿戈尔"]["six_person"])

    def test_minor_thresholds(self):
        minors = load("minors.json")["minors"]
        self.assertEqual([t["layers"] for t in minors["远见"]["thresholds"]], [80, 150])
        self.assertEqual(minors["奇迹"]["thresholds"][0]["layers"], 100)
        self.assertEqual(minors["迅捷"]["thresholds"][0]["layers"], 40)
        self.assertEqual(minors["灵巧"]["thresholds"][0]["layers"], 40)
        self.assertEqual(minors["突袭"]["thresholds"][0]["layers"], 50)
        self.assertTrue(minors["远见"]["bench_activation"])
        self.assertTrue(minors["奇迹"]["bench_activation"])

    def test_minor_memberships(self):
        minors = load("minors.json")["minors"]
        self.assertEqual(len(minors["迅捷"]["members"]), 15)
        self.assertEqual(len(minors["灵巧"]["members"]), 14)
        self.assertEqual(len(minors["突袭"]["members"]), 10)
        self.assertIn("赫拉格", minors["突袭"]["members"])
        self.assertEqual(len(minors["不屈"]["members"]), 12)
        self.assertIn("海沫", minors["不屈"]["members"])
        self.assertEqual(len(minors["奥术"]["members"]), 15)
        self.assertEqual(len(minors["坚守"]["members"]), 14)
        self.assertTrue(minors["独行"]["never_banned"])
        self.assertTrue(minors["协防"]["never_banned"])
        self.assertTrue(minors["绝技"]["never_banned"])
        self.assertEqual(minors["绝技"]["members"], [])  # PRTS 未列成员表
        self.assertEqual(minors["独行"]["members"], ["艾丝黛尔", "地灵", "水灯心", "艾丽妮"])

    def test_strategies_verified_eight(self):
        s = load("strategies.json")["strategies"]
        verified = [x for x in s if x["effect_verified"]]
        self.assertEqual(len(verified), 8)
        self.assertEqual(sorted(x["initiator"] for x in verified),
                         ["坎诺特", "引星棘刺", "杜遥夜", "老鲤", "耶拉", "裁度", "贾维", "陈"])
        chen = next(x for x in s if x["initiator"] == "陈")
        self.assertIn("弱点伤害", chen["effect"])
        self.assertIn("16%", chen["effect"])
        unverified = [x for x in s if not x["effect_verified"]]
        self.assertEqual(len(unverified), 53)
        for x in unverified:
            self.assertIsNone(x["effect"], x["initiator"])
            self.assertIsNone(x["kind"], x["initiator"])
        # 初始生命值、发起人、指令名、盟约归属已核实
        self.assertEqual(chen["initial_hp"], 26)
        du = next(x for x in s if x["initiator"] == "杜遥夜")
        self.assertEqual(du["covenant"], "炎")
        self.assertEqual(du["initial_hp"], 26)

    def test_special_pricing_operators(self):
        ops = load("operators.json")["operators"]
        self.assertEqual(ops["真理"]["effect"], "购买价格为 1")
        self.assertEqual(ops["至简"]["effect"], "购买价格为 1")
        self.assertEqual(ops["温蒂"]["effect"], "售出价格为 3")
        self.assertEqual(ops["温蒂"]["elite_effect"], "售出价格为 6")
        self.assertEqual(ops["奥斯塔"]["effect"], "获得时，获得 1 次免费刷新（触发 2 次后升级，至多获得 3 次免费刷新）")

    def test_hantan_double_trigger_kept_verbatim(self):
        # 寒檀双触发点按 PRTS 原文照录，不擅自合并。
        ops = load("operators.json")["operators"]
        self.assertIn("休整期结束时", ops["寒檀"]["trigger"])
        self.assertIn("休整期开始时", ops["寒檀"]["trigger"])


class TestRolesV030(unittest.TestCase):
    """v0.3.0：特质原文、本家/户口、定位标签、人设留空。"""

    def setUp(self):
        self.ops = load("operators.json")["operators"]

    def test_every_operator_has_trait_and_partition(self):
        for name, o in self.ops.items():
            self.assertTrue(o.get("trait"), name)
            self.assertEqual(
                sorted(o["major_covenants"] + o["minor_covenants"]),
                sorted(o["covenants"]), name)
            self.assertTrue(o["roles"], name)
            self.assertNotEqual(o["roles"], ["未分类"], name)

    def test_persona_all_null_unverified(self):
        # 人设/剧情定位：PRTS 盟约记录未写，全部留空标未核实，不编。
        for name, o in self.ops.items():
            self.assertIsNone(o["persona"], name)
            self.assertIn("未核实", o["persona_status"], name)

    def test_engine_roles(self):
        self.assertEqual(self.ops["角峰"]["roles"], ["叠层人", "单次叠层"])
        self.assertEqual(self.ops["折光"]["roles"], ["叠层人", "发动机"])
        self.assertEqual(self.ops["夏栎"]["roles"], ["叠层人", "发动机"])
        self.assertIn("单次叠层", self.ops["拉普兰德"]["roles"])
        self.assertIn("单次叠层", self.ops["逻各斯"]["roles"])
        self.assertIn("输出", self.ops["逻各斯"]["roles"])
        self.assertIn("条件叠层", self.ops["旅骨"]["roles"])
        self.assertIn("临时层", self.ops["烈夏"]["roles"])
        self.assertEqual(self.ops["凛御银灰"]["roles"], ["上限提升"])
        self.assertEqual(self.ops["阿米娅"]["roles"], ["叠层放大"])
        self.assertEqual(self.ops["塔露拉"]["roles"], ["盟约强化"])
        self.assertEqual(self.ops["折桠"]["roles"], ["临时层转化"])
        self.assertEqual(self.ops["华法琳"]["roles"], ["授特质"])

    def test_non_stacker_roles(self):
        self.assertEqual(self.ops["真理"]["roles"], ["经济"])
        self.assertEqual(self.ops["极光"]["roles"], ["控制"])
        self.assertEqual(self.ops["杰克"]["roles"], ["输出", "承伤"])  # 12 月 2 日更新新增生命上限+25%/+50%
        self.assertEqual(self.ops["星极"]["roles"], ["速成精锐"])
        self.assertEqual(self.ops["铃兰"]["roles"], ["效果联动"])
        self.assertEqual(self.ops["塞雷娅"]["roles"], ["特质复制"])
        self.assertEqual(self.ops["白铁"]["roles"], ["装备相关"])
        self.assertIn("经济", self.ops["吉星"]["roles"])
        self.assertIn("速成精锐", self.ops["吉星"]["roles"])
        self.assertIn("召唤", self.ops["历阵锐枪芬"]["roles"])
        self.assertIn("辅助", self.ops["远牙"]["roles"])

    def test_no_economic_mislabel_for_stackers(self):
        # 溯光星源“每消耗 3 资金”是叠层条件不是经济卡；
        # 涤火杰西卡“携带装备的干员”是叠层条件不是装备卡。
        self.assertNotIn("经济", self.ops["溯光星源"]["roles"])
        self.assertNotIn("装备相关", self.ops["涤火杰西卡"]["roles"])

    def test_major_minor_partition(self):
        self.assertEqual(self.ops["折光"]["major_covenants"], ["莱塔尼亚"])
        self.assertEqual(self.ops["折光"]["minor_covenants"], ["精准"])
        self.assertEqual(self.ops["复奏"]["major_covenants"], ["莱塔尼亚", "叙拉古"])
        self.assertEqual(self.ops["复奏"]["minor_covenants"], ["奇迹"])
        self.assertEqual(self.ops["卡涅利安"]["major_covenants"],
                         ["莱塔尼亚", "萨尔贡"])
        self.assertEqual(self.ops["卡涅利安"]["minor_covenants"], ["迅捷"])

    def test_trait_texts_are_prts_verbatim(self):
        self.assertEqual(self.ops["折光"]["trait"], "休整期结束时，使已激活的【莱塔尼亚】【精准】层数+3（精锐+6），无上限")
        self.assertEqual(self.ops["真理"]["trait"], "购买价格为 1")
        self.assertEqual(self.ops["真理"]["trait_elite"], "购买价格为 1")
        self.assertIsNone(self.ops["折光"]["trait_elite"])


class TestTuning(unittest.TestCase):
    def test_tuning_file_exists_and_matches_defaults(self):
        tuning = load("tuning.json")
        self.assertEqual(tuning["horizon_rounds"], 3)
        self.assertEqual(tuning["weights"]["attack_per_pct"], 1.0)
        self.assertEqual(tuning["verdict_thresholds"]["worth_playing"], 60)
        self.assertEqual(tuning["verdict_thresholds"]["playable"], 30)

    def test_versions_registry(self):
        versions = load("versions.json")
        for fname in ("operators.json", "minors.json", "strategies.json",
                      "covenants.json", "economy.json", "tuning.json"):
            self.assertIn(fname, versions["files"], fname)
            self.assertIn("version", versions["files"][fname], fname)
            self.assertIn("source", versions["files"][fname], fname)


class TestDec02(unittest.TestCase):
    """v0.4.0 T2c：PRTS 2026-12-04 实抓（12 月 2 日更新）落库断言。"""

    def setUp(self):
        self.ops = load("operators.json")["operators"]
        self.minors = load("minors.json")["minors"]
        self.majors = load("covenants.json")["majors"]
        self.strats = {x["initiator"]: x
                       for x in load("strategies.json")["strategies"]}

    def test_minor_counts_v040(self):
        # 与盟约报告成员表一致的 5 家：精准 13、奇迹 11、协防 9、奥术 15、聚合 13。
        self.assertEqual(len(self.minors["精准"]["members"]), 13)
        self.assertEqual(len(self.minors["奇迹"]["members"]), 11)
        self.assertEqual(len(self.minors["协防"]["members"]), 9)
        self.assertEqual(len(self.minors["奥术"]["members"]), 15)
        self.assertEqual(len(self.minors["聚合"]["members"]), 13)
        # 与盟约报告计数有出入的 5 家：本地按干员数据库图标为准，差值已在 note 里标明。
        self.assertEqual(len(self.minors["迅捷"]["members"]), 15)
        self.assertEqual(len(self.minors["灵巧"]["members"]), 14)
        self.assertEqual(len(self.minors["坚守"]["members"]), 14)
        self.assertEqual(len(self.minors["不屈"]["members"]), 12)
        self.assertEqual(len(self.minors["独行"]["members"]), 4)
        for m in ("迅捷", "灵巧", "坚守", "不屈", "独行"):
            self.assertIn("待同步管线复核", self.minors[m]["note"], m)

    def test_new_operator_jingjiang(self):
        j = self.ops["镜匠"]
        self.assertEqual(j["tier"], 1)
        self.assertEqual(j["covenants"], ["协防"])
        self.assertTrue(j["bench"])
        self.assertEqual(j["gains"], {"*minors*": {"base": 1, "elite": 1}})
        self.assertEqual(j["roles"], ["叠层人", "发动机"])

    def test_jieyun_absent_ju_kept(self):
        # 截云与矩的关系未决：截云不入库，矩的条目保留不动。
        self.assertNotIn("截云", self.ops)
        self.assertIn("矩", self.ops)
        self.assertEqual(self.ops["矩"]["gains"]["炎"], {"base": "shop_level", "elite": "shop_level_x2"})

    def test_swaps_dec02(self):
        # 角峰/极光互换、奥斯塔/忍冬错位、褐果/铸铁/宴改为整备能力。
        self.assertEqual(self.ops["角峰"]["kind"], "stacker")
        self.assertEqual(self.ops["角峰"]["gains"], {"谢拉格": {"base": 1, "elite": 1}})
        self.assertEqual(self.ops["极光"]["kind"], "non_stacker")
        self.assertIn("寒冷", self.ops["极光"]["effect"])
        self.assertEqual(self.ops["忍冬"]["kind"], "stacker")
        self.assertEqual(self.ops["忍冬"]["gains"]["叙拉古"], {"base": 6, "elite": 12})
        self.assertEqual(self.ops["忍冬"]["gains"]["迅捷"], {"base": 6, "elite": 12})
        self.assertEqual(self.ops["哈洛德"]["kind"], "stacker")
        self.assertEqual(self.ops["哈洛德"]["gains"]["维多利亚"], {"base": 4, "elite": 8})
        self.assertEqual(self.ops["哈洛德"]["gains"]["谢拉格"], {"base": 4, "elite": 8})
        self.assertEqual(self.ops["锏"]["kind"], "stacker")
        self.assertEqual(self.ops["锏"]["mode"], "per_round")
        self.assertEqual(self.ops["锏"]["gains"]["卡西米尔"], {"base": 8, "elite": 16})
        self.assertEqual(self.ops["锏"]["cap"], {"base": 24, "elite": 48})
        self.assertEqual(self.ops["锏"]["cap_scope"], "per_battle")
        for name in ("褐果", "铸铁", "宴"):
            self.assertEqual(self.ops[name]["kind"], "non_stacker", name)
            self.assertEqual(self.ops[name]["trait_kind"], "整备能力", name)

    def test_dual_gains(self):
        # 双目标叠层人：本地只记首个盟约是系统性转录问题，T2c 逐项补全。
        duals = {
            "泡泡": {"萨尔贡": (5, 10), "坚守": (5, 10)},
            "雪猎": {"精准": (4, 8)},
            "砾": {"不屈": (2, 4)},
            "安哲拉": {"助力": (3, 6)},
            "风絮": {"聚合": (2, 4)},
            "涤火杰西卡": {"坚守": (2, 4)},
            "维娜·维多利亚": {"奇迹": (2, 4)},
            "迷迭香": {"助力": (10, 20)},
            "烛煌": {"维多利亚": (1, 2)},
            "冻河": {"迅捷": (1, 2)},
            "仇白": {"灵巧": (6, 12)},
            "遥": {"奇迹": (1, 2)},
            "夕": {"奥术": (2, 4)},
            "史尔特尔": {"不屈": (4, 8)},
            "引星棘刺": {"伊比利亚": (16, 32), "迅捷": (16, 32)},
            "森蚺": {"萨尔贡": (6, 12), "不屈": (6, 12)},
            "耀骑士临光": {"突袭": (6, 12)},
            "帕拉斯": {"助力": (9, 18)},
            "瑕光": {"突袭": (3, 6)},
            "空弦": {"远见": (3, 6)},
            "青枳": {"迅捷": (3, 6)},
            "罗比菈塔": {"助力": (2, 4)},
            "佩佩": {"灵巧": (1, 2)},
            "余": {"坚守": (1, 2)},
            "流明": {"聚合": (1, 2)},
            "夜莺": {"协防": (1, 2)},
            "鸿雪": {"精准": (4, 8)},
            "伺夜": {"精准": (2, 4)},
            "赫拉格": {"突袭": (4, 8)},
            "摆渡人": {"不屈": (1, 2)},
            "拜松": {"坚守": (2, 4)},
            "陨星": {"灵巧": (1, 2)},
            "Miss.Christine": {"奥术": (3, 6)},
            "卡达": {"灵巧": (1, 2)},
        }
        for name, gains in duals.items():
            for cov, (base, elite) in gains.items():
                self.assertEqual(self.ops[name]["gains"][cov],
                                 {"base": base, "elite": elite}, f"{name} {cov}")
        self.assertEqual(self.ops["冻河"]["cap"]["by_covenant"]["乌萨斯"], {"base": 16, "elite": 32})
        self.assertEqual(self.ops["冻河"]["cap"]["by_covenant"]["迅捷"], {"base": 8, "elite": 16})
        self.assertEqual(self.ops["焰尾"]["gains"]["卡西米尔"], {"base": 2, "elite": 4})
        self.assertEqual(self.ops["焰尾"]["gains"]["迅捷"], {"base": 1, "elite": 2})

    def test_numerics_dec02(self):
        self.assertEqual(self.ops["艾丝黛尔"]["gains"]["萨尔贡"], {"base": 3, "elite": 6})
        self.assertEqual(self.ops["艾丝黛尔"]["cap"], {"base": 3, "elite": 6})
        self.assertEqual(self.ops["慕斯"]["gains"]["维多利亚"], {"base": 3, "elite": 6})
        self.assertEqual(self.ops["深靛"]["gains"]["伊比利亚"], {"base": 3, "elite": 6})
        self.assertEqual(self.ops["拉普兰德"]["gains"]["叙拉古"], {"base": 3, "elite": 6})
        self.assertEqual(self.ops["地灵"]["gains"]["莱塔尼亚"], {"base": 2, "elite": 4})
        self.assertEqual(self.ops["地灵"]["cap"], {"base": 4, "elite": 8})
        self.assertEqual(self.ops["复奏"]["gains"]["莱塔尼亚"], {"base": 3, "elite": 6})
        self.assertIn("25%", self.ops["杰克"]["effect"])
        self.assertIn("50%", self.ops["杰克"]["elite_effect"])
        self.assertIn("灵巧涡轮手套", self.ops["承曦格雷伊"]["effect"])
        self.assertEqual(self.ops["黑键"]["cap"], {"base": 14, "elite": 28})
        self.assertEqual(self.ops["霍尔海雅"]["cap"], {"base": 8, "elite": 16})
        self.assertEqual(self.ops["棘刺"]["cap"], {"base": 16, "elite": 32})

    def test_six_person_v040(self):
        self.assertIn("20%", self.majors["炎"]["six_person"])
        self.assertIn("(80+1.5*层数)%", self.majors["炎"]["six_person"])
        self.assertIn("(1200+8*层数)", self.majors["萨尔贡"]["six_person"])
        self.assertIn("寒风", self.majors["谢拉格"]["six_person"])
        self.assertNotIn("雪山巨人", self.majors["谢拉格"]["six_person"])
        self.assertIn("隐匿", self.majors["叙拉古"]["six_person"])
        self.assertIn("(5000+50*层数)", self.majors["叙拉古"]["six_person"])
        self.assertIn("55%", self.majors["卡西米尔"]["six_person"])
        self.assertNotIn("65%", self.majors["卡西米尔"]["six_person"])
        self.assertIn("弹射", self.majors["伊比利亚"]["six_person"])
        self.assertIn("300%", self.majors["伊比利亚"]["six_person"])

    def test_strategies_v040(self):
        caidu = self.strats["裁度"]
        self.assertTrue(caidu["effect_verified"])
        self.assertEqual(caidu["kind"], "被动")
        self.assertEqual(caidu["unlock"], "累计获得 50 名干员")
        self.assertIn("65%", caidu["effect"])
        self.assertIn("(1400+12×层数)", caidu["effect"])
        self.assertTrue(self.strats["贾维"]["effect_verified"])
        self.assertIn("刷新 4 次", self.strats["贾维"]["effect"])
        self.assertTrue(self.strats["耶拉"]["effect_verified"])
        self.assertIn("不眠雪山", self.strats["耶拉"]["effect"])
        self.assertTrue(self.strats["引星棘刺"]["effect_verified"])
        self.assertIn("拖拽使用", self.strats["引星棘刺"]["effect"])
        self.assertEqual(self.strats["老鲤"]["unlock"], "通关任意模拟2次")


if __name__ == "__main__":
    unittest.main()
