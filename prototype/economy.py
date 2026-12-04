"""经济模型（T3）：四张表 + 逐回合收支推演 + 最早升本回合。

数据分层，绝不混用：
- CONFIRMED（PRTS 帮助 v2，2026-12-04 核对）：卖出返还默认 1、刷新 1、
  升本每回合 -1（下限 0，升完重置为初始需求数）、每回合剩余资金清零
  （坎诺特策略除外）、晋升与临时商店规则。
- TEMPLATE（旧赛季卫戍协议：盟约数据，未在规程版核实）：每回合收入、
  升本基础价、逐阶买入价。所有用到模板的函数都在返回值里带
  basis="template"，调用方必须把这个标签展示给用户；PRTS-only 模式
  （mode="prts"）下涉及模板的量返回 unknown，绝不拿模板数冒充 PRTS。

离线、零依赖、零大模型调用。
"""
from __future__ import annotations

import json
from pathlib import Path

DATA_PATH = Path(__file__).parent / "data" / "economy.json"


def load_economy() -> dict:
    return json.loads(DATA_PATH.read_text(encoding="utf-8"))


def sellback(op_name: str, elite: bool = False, data: dict | None = None) -> int:
    """卖出返还资金（PRTS 已确认：默认 1）。"""
    data = data or load_economy()
    special = data["confirmed"]["special_sellback"].get(op_name)
    if special:
        return int(special["elite"] if elite else special["base"])
    return int(data["confirmed"]["sellback_default"])


def refresh_cost(data: dict | None = None) -> int:
    """手动刷新一次的资金（PRTS 已确认：默认 1）。"""
    data = data or load_economy()
    return int(data["confirmed"]["refresh_cost"])


def buy_price(op_name: str, tier: int, data: dict | None = None,
              mode: str = "template") -> dict:
    """买入价。真理/至简为 PRTS 已确认的 1；其余只有模板价。

    返回 {"price": int | None, "basis": "prts" | "template" | "unknown", ...}。
    mode="prts" 时非特价干员返回 unknown，不编数。
    """
    data = data or load_economy()
    special = data["confirmed"]["special_buy_price"].get(op_name)
    if special is not None:
        return {"price": int(special), "basis": "prts",
                "note": f"{op_name} 特质明写购买价格为 1"}
    if mode == "prts":
        return {"price": None, "basis": "unknown",
                "note": "规程版逐阶买入价 PRTS 未给出，模板价不可冒充"}
    price = data["template"]["buy_price_by_tier"][str(tier)]
    return {"price": int(price), "basis": "template",
            "note": "旧赛季模板价，未在规程版核实"}


def flip_net(op_name: str, tier: int, data: dict | None = None) -> dict:
    """买入再卖出的净资金：买价 - 卖价（负数 = 亏损）。

    真理/至简：买 1 卖 1，净 0（PRTS 已确认，无损翻转成立）。
    其余：买价用模板，卖价用 PRTS 确认的 1，basis 标 template。
    """
    data = data or load_economy()
    buy = buy_price(op_name, tier, data)
    sell = sellback(op_name, data=data)
    if buy["price"] is None:
        return {"net": None, "basis": "unknown",
                "note": "买价未知，无法算翻转净额"}
    return {"net": sell - buy["price"], "buy": buy["price"], "sell": sell,
            "basis": buy["basis"],
            "note": "无损" if sell - buy["price"] == 0
                    else f"每翻转一次亏 {buy['price'] - sell} 资金"}


def income(round_no: int, strategy: str | None = None,
           data: dict | None = None, mode: str = "template") -> dict:
    """第 round_no 回合的固定收入。

    老鲤「得闲饮茶」（PRTS 已确认）：R1/R2 收入 0，R3 收入 15。
    其余：模板收入表 R1=4、R2=5、R3=6 之后 +1，上限 10。
    mode="prts" 时非老鲤返回 unknown。
    """
    data = data or load_economy()
    if strategy == "老鲤":
        if round_no in (1, 2):
            return {"income": 0, "basis": "prts",
                    "note": "老鲤：R1/R2 资金暂存至 R3"}
        if round_no == 3:
            return {"income": 15, "basis": "prts",
                    "note": "老鲤：R3 获得基础资金 15，另赠 2/4 阶随机干员各 1 名"}
    if mode == "prts":
        return {"income": None, "basis": "unknown",
                "note": "规程版每回合固定收入 PRTS 未给出数字"}
    table = data["template"]["income_by_round"]
    value = int(table[min(round_no, len(table)) - 1])
    return {"income": value, "basis": "template",
            "note": "旧赛季模板收入，未在规程版核实"}


def upgrade_cost(from_level: int, rounds_waited: int,
                 data: dict | None = None, mode: str = "template") -> dict:
    """从 from_level 升到下一级，在当前等级已停留 rounds_waited 回合后的花费。

    PRTS 已确认规则：每回合 -1，下限 0；升完后下一级的所需资金重置为初始需求数。
    初始需求数只有模板值；mode="prts" 返回 unknown。
    """
    data = data or load_economy()
    if mode == "prts":
        return {"cost": None, "basis": "unknown",
                "note": "规程版升本初始需求数 PRTS 未给出"}
    base = data["template"]["upgrade_base_cost"][f"{from_level}->{from_level + 1}"]
    decay = int(data["confirmed"]["upgrade_decay_per_round"])
    floor = int(data["confirmed"]["upgrade_decay_floor"])
    cost = max(int(base) - decay * int(rounds_waited), floor)
    return {"cost": cost, "basis": "template", "base": int(base),
            "note": f"基础 {base}，已等 {rounds_waited} 回合，每回合 -1，下限 {floor}"}


def sells_needed_for(cost: int, funds: int, op_name: str = "任意 I 阶干员",
                     elite: bool = False, data: dict | None = None) -> dict:
    """为凑够 cost 还差多少资金、要卖几个干员（按卖出返还算，PRTS 已确认）。

    例子：进账 5 升本 7——还差 2，卖 2 个（默认返还 1）就够。
    """
    data = data or load_economy()
    short = max(int(cost) - int(funds), 0)
    per = sellback(op_name, elite, data)
    n = (short + per - 1) // per if short else 0
    return {"short": short, "sells_needed": n, "per_sell": per,
            "basis": "prts",
            "note": f"卖 {n} 个{op_name}（每卖一个返 {per} 资金）即可凑够" if n
                    else "资金已够，不用卖"}


def simulate(actions_by_round: dict[int, list[dict]], start_round: int = 1,
             start_funds: int = 0, shop_level: int = 1,
             strategy: str | None = None, data: dict | None = None,
             mode: str = "template") -> dict:
    """逐回合收支推演。

    actions_by_round: {回合: [动作]}，动作形如：
      {"buy": ("拉普兰德", 1)} / {"refresh": 1} / {"upgrade": True} / {"sell": ("奥斯塔", 2, False)}
    每回合：收入到账（坎诺特：上回合结余继承，结余 >=5 时 +1）→ 按顺序执行动作
    （资金不够时该动作失败并记入 ledger，不中断）→ 回合结束资金清零（坎诺特除外）。
    返回 {"ledger": [...], "basis": ..., "final_shop_level": ..., "final_funds": ...}。
    """
    data = data or load_economy()
    ledger = []
    funds = int(start_funds)
    level = int(shop_level)
    waits = {level: 0}  # 在当前等级停留的回合数（用于升本 -1）
    carry = 0
    for rnd in sorted(actions_by_round):
        inc = income(rnd, strategy=strategy, data=data, mode=mode)
        if inc["income"] is None:
            ledger.append({"round": rnd, "error": "收入未知（PRTS-only 模式）",
                           "basis": "unknown"})
            return {"ledger": ledger, "basis": "unknown",
                    "final_shop_level": level, "final_funds": funds}
        funds = carry + inc["income"]
        if strategy == "坎诺特" and carry >= 5:
            funds += 1
            ledger.append({"round": rnd, "kanot_bonus": 1,
                           "note": "坎诺特：结余 >=5，每回合额外 +1 资金"})
        round_start_funds = funds
        spent = []
        for action in actions_by_round[rnd]:
            if "buy" in action:
                name, tier = action["buy"]
                bp = buy_price(name, tier, data, mode)
                if bp["price"] is None or funds < bp["price"]:
                    spent.append({"action": action, "ok": False,
                                  "reason": "资金不足或买价未知"})
                else:
                    funds -= bp["price"]
                    spent.append({"action": action, "ok": True,
                                  "cost": bp["price"], "basis": bp["basis"]})
            elif "sell" in action:
                name, tier, elite = action["sell"]
                got = sellback(name, elite, data)
                funds += got
                spent.append({"action": action, "ok": True, "gained": got,
                              "basis": "prts"})
            elif "refresh" in action:
                n = int(action["refresh"])
                cost = refresh_cost(data) * n
                if funds < cost:
                    spent.append({"action": action, "ok": False, "reason": "资金不足"})
                else:
                    funds -= cost
                    spent.append({"action": action, "ok": True, "cost": cost,
                                  "basis": "prts"})
            elif "upgrade" in action:
                uc = upgrade_cost(level, waits.get(level, 0), data, mode)
                if uc["cost"] is None or funds < uc["cost"]:
                    spent.append({"action": action, "ok": False,
                                  "reason": "资金不足或升本价未知"})
                else:
                    funds -= uc["cost"]
                    level += 1
                    waits[level] = 0
                    spent.append({"action": action, "ok": True,
                                  "cost": uc["cost"], "basis": uc["basis"],
                                  "new_level": level})
            else:
                spent.append({"action": action, "ok": False, "reason": "未知动作"})
        # 回合结束：资金清零（坎诺特继承）
        if strategy == "坎诺特":
            carry = funds
            end_funds = funds
        else:
            carry = 0
            end_funds = 0
        ledger.append({"round": rnd, "income": inc["income"],
                       "funds_at_start": round_start_funds,
                       "actions": spent, "funds_at_end": end_funds,
                       "shop_level": level, "basis": inc["basis"]})
        waits[level] = waits.get(level, 0) + 1
    return {"ledger": ledger, "basis": mode,
            "final_shop_level": level, "final_funds": carry}


def earliest_upgrade_round(start_round: int, start_shop_level: int,
                           start_funds: int = 0, strategy: str | None = None,
                           data: dict | None = None,
                           mode: str = "template") -> dict:
    """只靠每回合固定收入（不买不刷），最早第几回合能升本。

    关键：每回合剩余资金清零（PRTS 已确认），所以不能跨回合攒钱——
    每一回合能花的只有当回合收入（坎诺特除外：结余继承）。
    每回合：收入到账 → 若当前升本价 <= 手头资金则升。升本价每回合 -1。
    mode="prts" 时返回 unknown（收入与升本基础价都未在 PRTS 给出）。
    """
    data = data or load_economy()
    if mode == "prts":
        return {"round": None, "basis": "unknown",
                "reason": "规程版收入与升本基础价 PRTS 未给出，无法算最早升本回合"}
    carry = int(start_funds)  # 仅坎诺特有效：上回合结余
    level = int(start_shop_level)
    waited = 0
    rnd = int(start_round)
    while rnd <= start_round + 20:
        inc = income(rnd, strategy=strategy, data=data, mode=mode)
        # 起始回合：start_funds 是本回合内已获得的资金（如卖干员所得）；
        # 之后回合：非坎诺特每回合清零，结余不继承；坎诺特继承结余。
        if rnd == start_round:
            funds = carry + inc["income"]
        else:
            funds = (carry if strategy == "坎诺特" else 0) + inc["income"]
        kanot_bonus = 0
        if strategy == "坎诺特" and carry >= 5:
            kanot_bonus = 1
            funds += 1
        uc = upgrade_cost(level, waited, data, mode)
        if funds >= uc["cost"]:
            return {"round": rnd, "basis": "template", "cost": uc["cost"],
                    "funds_before": funds,
                    "leftover": funds - uc["cost"],
                    "kanot_bonus": kanot_bonus,
                    "note": f"第 {rnd} 回合升本：当回合可用 {funds}（收入 "
                            f"{inc['income']}" +
                            (f"+坎诺特结余 {carry}+奖励 {kanot_bonus}" if strategy == "坎诺特" else "") +
                            f"），升本价 {uc['cost']}（基础 {uc['base']}，已等 {waited} 回合）"}
        if strategy == "坎诺特":
            carry = funds  # 结余继承到下回合
        waited += 1
        rnd += 1
    return {"round": None, "basis": "template",
            "reason": "20 回合内单回合收入攒不够升本（按模板收入；每回合清零，不能跨回合攒）"}


if __name__ == "__main__":
    import sys
    data = load_economy()
    print("卖出返还（PRTS）：", sellback("拉普兰德", data=data))
    print("真理翻转：", flip_net("真理", 2, data))
    print("I 阶翻转：", flip_net("拉普兰德", 1, data))
    print("最早升本（模板，1 本起手）：",
          earliest_upgrade_round(1, 1, data=data))
    print("最早升本（模板，卖 1 个 I 阶后）：",
          earliest_upgrade_round(1, 1, start_funds=1, data=data))
    print("PRTS-only 最早升本：",
          earliest_upgrade_round(1, 1, data=data, mode="prts"))
    print("老鲤收入：", [income(r, strategy="老鲤", data=data)["income"]
          for r in (1, 2, 3)])
    print("推演示例：",
          json.dumps(simulate({1: [{"buy": ("拉普兰德", 1)}],
                               2: [{"upgrade": True}]}, data=data),
                     ensure_ascii=False, indent=1))
