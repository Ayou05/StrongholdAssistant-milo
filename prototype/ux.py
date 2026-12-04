"""T11：交互规范的可机检部分（`docs/ux-spec.md` 的代码版）。

只做离线可验证的口径，不连游戏、不调大模型、零依赖：
- 一键读完的 10 类信息（ux-spec.md 第 1 节）；
- 高校雅雅 vs 本产品的手动操作次数对照表（ux-spec.md 第 4 节），
  计数口径按用户描述与 STATUS.md 第 9.2 节实测记录，本产品一栏是目标值，
  不是实测值，实测值待 Windows 实机后补；
- 一屏一个问题的屏幕规范校验器：每屏只许一个主答案、不许手动刷新按钮；
- 模式：用户设计稿里是三种（新人 / 抛弃大脑 / 大触），共用同一份计算，
  只改呈现；其中新人模式待落地（见 ux-spec.md 第 0.1 节），本模块只登记
  口径，不编一套新人模式的呈现规则充数。
"""

# 一键读完的 10 类信息（ux-spec.md 第 1 节）。
ONE_CLICK_READ_SOURCES = (
    "盟约", "禁表", "商店", "场上", "备战区",
    "敌人", "路线", "金币", "回合", "指令",
)

# 对局阶段 -> 这一屏回答的问题（ux-spec.md 第 2 节）。
SCREEN_QUESTIONS = {
    "opening": "走哪家？",
    "shop": "买哪张？",
    "upgrade": "现在升，还是先买？",
    "rest": "怎么摆？",
    "review": "这局打得怎么样？",
}

# 模式（用户设计稿口径，三种，共用同一份计算，只改呈现）。
# newcomer 待落地：status 标 pending，不编呈现规则。
MODES = {
    "newcomer": {"name": "新人模式", "status": "pending",
                 "note": "只给最直观的一步，不给路线比较；待落地"},
    "brain_off": {"name": "抛弃大脑模式", "status": "implemented",
                  "note": "高亮一个首选，不自动点击，不阻碍点别的"},
    "expert": {"name": "大触模式", "status": "implemented",
               "note": "最多两三条路线卡片，点开看概率与资金账"},
}

# 高校雅雅手动操作次数对照（ux-spec.md 第 4 节）。
# gxyy 一栏按用户描述与 STATUS.md 第 9.2 节；ours 一栏是目标值。
CLICK_COMPARISON = (
    {"info": "场上站了谁", "gxyy_clicks": 1, "gxyy_note": "点 1 次刷新",
     "ours_clicks": 0, "ours_note": "一次触发自动读"},
    {"info": "备战区有什么", "gxyy_clicks": 1, "gxyy_note": "点 1 次刷新",
     "ours_clicks": 0, "ours_note": "一次触发自动读"},
    {"info": "可选盟约 / 禁表", "gxyy_clicks": 1, "gxyy_note": "点 1 次刷新",
     "ours_clicks": 0, "ours_note": "一次触发自动读"},
    {"info": "敌人路线 + 敌人内容", "gxyy_clicks": 2,
     "gxyy_note": "点 1 次刷新 + 手动点开敌人界面 1 次",
     "ours_clicks": 0, "ours_note": "休整期展开层，不用另点"},
)


def total_clicks(table, who):
    """合计某一方的手动操作次数。who 为 'gxyy' 或 'ours'。"""
    if who not in ("gxyy", "ours"):
        raise ValueError("who must be 'gxyy' or 'ours'")
    return sum(row[f"{who}_clicks"] for row in table)


def clicks_fewer_than_gxyy(table=CLICK_COMPARISON):
    """本产品手动操作次数必须比高校雅雅少（ux-spec.md 第 4 节结论）。"""
    return total_clicks(table, "ours") < total_clicks(table, "gxyy")


def validate_screen(screen):
    """校验一屏的规范。screen 是 dict：

    - stage：SCREEN_QUESTIONS 的键之一；
    - main_answers：主答案列表，必须恰好 1 个（一屏只回答一个问题）；
    - has_manual_refresh_button：不许有手动刷新按钮；
    - expanded_layers：展开层列表（次要信息，可为空）。
    违反任一条即 ValueError，写明哪条规范。
    """
    stage = screen.get("stage")
    if stage not in SCREEN_QUESTIONS:
        raise ValueError(f"unknown stage: {stage!r}")
    answers = screen.get("main_answers")
    if not isinstance(answers, list) or len(answers) != 1:
        raise ValueError(
            f"stage {stage}: 一屏只许一个主答案，得到了 {answers!r}")
    if screen.get("has_manual_refresh_button"):
        raise ValueError(
            f"stage {stage}: 不许设手动刷新按钮（ux-spec.md 第 1 节）")
    layers = screen.get("expanded_layers")
    if layers is not None and not isinstance(layers, list):
        raise ValueError(f"stage {stage}: expanded_layers 必须是列表")
    return {
        "stage": stage,
        "question": SCREEN_QUESTIONS[stage],
        "main_answer": answers[0],
        "expanded_layers": list(layers or []),
        "manual_refresh_buttons": 0,
    }


# 常驻信息层（ux-spec.md 第 1.1 节）：始终可见、实时刷新的四项。
PERSISTENT_LAYER_ITEMS = (
    "区域开放情况", "场上站位情况", "备战区情况", "金币",
)

# 敌人信息允许进来的四类价值（ux-spec.md 第 1.2 节）。
# 敌人内容原文如果只是把玩家已看到的东西再抄一遍，不属于这四类，不许进。
ENEMY_INFO_VALUES = ("敌人路线", "波次", "对空判断", "对盾判断")


def validate_persistent_layer(items, refresh_mode):
    """校验常驻信息层（ux-spec.md 第 1.1 节）。

    items 必须恰好是 PERSISTENT_LAYER_ITEMS 四项；refresh_mode 必须是
    "realtime"（随画面自动实时更新），手动刷新（"manual"）不通过。
    """
    if list(items) != list(PERSISTENT_LAYER_ITEMS):
        raise ValueError(
            f"常驻信息层必须是 {list(PERSISTENT_LAYER_ITEMS)}，得到了 {list(items)!r}")
    if refresh_mode != "realtime":
        raise ValueError(
            f"常驻信息层必须随画面自动实时更新，得到了 refresh_mode={refresh_mode!r}")
    return {"items": list(items), "refresh_mode": refresh_mode,
            "manual_refresh_buttons": 0}


def enemy_value_allowed(value):
    """某条敌人信息的价值是否属于允许进来的四类（ux-spec.md 第 1.2 节）。"""
    return value in ENEMY_INFO_VALUES


def check_enemy_recognition(manual_open=False, dwell_seconds=0):
    """校验敌人识别方式（ux-spec.md 第 1.2 节）。

    依赖玩家手动点开敌人界面（manual_open=True），或要求停留等待
    （dwell_seconds > 0），一律视为识别失败，返回 ok=False；
    全自动识别（两者皆无）才通过。
    """
    problems = []
    if manual_open:
        problems.append("依赖玩家手动点开敌人界面")
    if dwell_seconds > 0:
        problems.append(f"要求停留等待 {dwell_seconds} 秒")
    return {"ok": not problems, "problems": problems}


def first_principles_check(screen):
    """第一性原则检查（ux-spec.md 第 0.1 节）：

    第一屏必须同时说清三件事——现在该干嘛、看哪里、下一步是什么；
    缺任何一件即返回 False 并列出缺项。screen 需含这三个字段。
    """
    required = ("what_to_do_now", "where_to_look", "next_step")
    missing = [k for k in required if not screen.get(k)]
    return {"ok": not missing, "missing": missing}
