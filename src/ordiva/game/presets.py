"""Built-in, editable-versioned preset cards for Ordiva v1.2."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from .dsl import CARD_FORMAT, compose_cards, validate_card


def _card(card_id: str, name: str, scope: str, nl: str, params: dict[str, Any],
          rules: list[dict[str, Any]], *, version: int = 1, source: str = "preset",
          evolution: str | None = None, description: str = "") -> dict[str, Any]:
    c = {
        "format": CARD_FORMAT, "id": card_id, "name": name, "version": version,
        "scope": scope, "source": source, "nl": nl, "params": deepcopy(params),
        "rules": deepcopy(rules), "description": description or nl,
    }
    if evolution:
        c["evolution"] = evolution
    return validate_card(c)


def collector_card(threshold: int = 50, *, empty_return: bool = True, card_id: str = "preset.collector",
                   name: str | None = None, source: str = "preset", nl: str | None = None,
                   reserve: int = 0, version: int = 1, description: str = "") -> dict[str, Any]:
    """The generated/DEMO collector. Its rules are ordinary DSL, not hardcoded."""

    if not 1 <= threshold <= 500:
        raise ValueError("采集阈值必须在 1–500 之间")
    if not 0 <= reserve <= 500:
        raise ValueError("储备参数必须在 0–500 之间")
    min_wallet = 8
    goal = nl or f"从可见采购点采集；携带达到 {threshold} 就返回交付，来源为空时若有货也先返回。"
    rules = [
        {
            "when": ["and", ["=", "$core.at", True], ["<", "$self.wallet", "$min_wallet"],
                     [">", "$core.credit", ["-", "$min_wallet", "$self.wallet"]]],
            "then": ["replenish_wallet", "$min_wallet"],
        },
        {
            "when": ["and", ["=", "$self.intent", "return"], [">", "$self.carry", 0]],
            "then": ["step_toward", "core"],
        },
        {
            "when": ["and", ["=", "$core.at", True], ["=", "$self.intent", "return"],
                     [">", "$self.carry", 0]],
            "then": ["deliver", "credit", "$self.carry"],
        },
        {
            "when": ["and", [">", "$self.carry", 0], [">=", "$self.carry", "$threshold"]],
            "then": ["begin_return"],
        },
        {
            "when": ["and", ["=", "$empty_return", True], [">", "$self.carry", 0],
                     ["<=", "$source.available", 0]],
            "then": ["begin_return"],
        },
        {
            "when": ["and", ["!=", "$self.intent", "return"],
                     ["<", "$self.carry", "$threshold"], [">", "$source.available", 0]],
            "then": ["gather_once"],
        },
        {"when": True, "then": ["wait"]},
    ]
    # Delivery has priority over walk: on the tick a carrier arrives at core it
    # delivers; no return begins while target is full because deliver fails
    # atomically and the first matching rule stops.
    rules[0], rules[2] = rules[2], rules[0]
    current = _card(
        card_id, name or f"回运采集卡（阈值 {threshold}）", "T2", goal,
        {"threshold": threshold, "empty_return": bool(empty_return), "reserve": reserve, "min_wallet": min_wallet},
        rules, version=version, source=source,
        description=description or "采集→回运→交付全由校验后的规则触发。现金低于 min_wallet 时在核心同格从地面余额实际补给并付行动费 1；交付失败保留随身货。",
    )
    return current


def preset_catalog() -> list[dict[str, Any]]:
    """Seven composable decision facets plus composites, governance and buildings."""

    out: list[dict[str, Any]] = []
    out.append(_card(
        "preset.gather", "采集", "T2",
        "只在来源格采集，不超过目标量、容量与来源余额；采集前必须留出费用。",
        {"target_amount": 50, "reserve": 1},
        [
            {"when": ["and", ["=", "$source.at", True], ["<", "$self.carry", "$target_amount"],
                      [">", "$source.available", 0]],
             "then": ["collect", "credit", ["min", ["-", "$target_amount", "$self.carry"],
                                                ["-", "$self.capacity", "$self.carry"],
                                                "$source.available"]]},
            {"when": True, "then": ["wait"]},
        ],
    ))
    out.append(_card(
        "preset.transport", "运输", "T2",
        "达到携带阈值或来源枯竭且有货时返回核心；到达后交付，付费成功才重置意图。",
        {"threshold": 50, "empty_return": True, "reserve": 1},
        [
            {"when": ["and", ["=", "$core.at", True], ["=", "$self.intent", "return"],
                      [">", "$self.carry", 0]], "then": ["deliver", "credit", "$self.carry"]},
            {"when": ["and", [">", "$self.carry", 0],
                      ["or", [">=", "$self.carry", "$threshold"],
                       ["and", ["=", "$empty_return", True], ["<=", "$source.available", 0]]]],
             "then": ["begin_return"]},
            {"when": ["and", ["=", "$self.intent", "return"], [">", "$self.carry", 0]],
             "then": ["step_toward", "core"]},
            {"when": True, "then": ["wait"]},
        ],
    ))
    out.append(_card(
        "preset.path", "寻路", "T2",
        "按当前意图沿合法路径走向来源或核心；每一格移动都另付 1 credit，堵路会重算。",
        {"reserve": 1},
        [
            {"when": ["and", ["!=", "$self.intent", "return"], ["!=", "$source.at", True],
                      [">", "$source.available", 0]], "then": ["step_toward", "source"]},
            {"when": ["and", ["=", "$self.intent", "return"], [">", "$self.carry", 0],
                      ["!=", "$core.at", True]], "then": ["step_toward", "core"]},
            {"when": True, "then": ["wait"]},
        ],
    ))
    out.append(_card(
        "preset.vision", "视觉", "T2",
        "启用 5 格真实视距；遮挡后不可见，不能借图层或隐藏值穿透。",
        {"radius": 5},
        [{"when": True, "then": ["enable_vision", 5]}],
    ))
    out.append(_card(
        "preset.attack", "攻击", "T2",
        "只追视野内的最近敌对 T2；进入射程才发起弹道攻击，缺费或缺遮挡时不会造成伤害。",
        {"reserve": 0},
        [
            {"when": ["and", ["=", "$target.visible", True], ["=", "$target.in_range", True]],
             "then": ["attack", "nearest_hostile"]},
            {"when": ["and", ["=", "$target.visible", True], ["!=", "$target.in_range", True],
                      ["!=", "$self.intent", "return"]], "then": ["step_toward", "target"]},
            {"when": True, "then": ["wait"]},
        ],
    ))
    out.append(_card(
        "preset.guard", "防御", "T2",
        "只有敌对目标靠近己方本体时才移动/攻击；护卫与塔同样受射程、遮挡、余额约束。",
        {"guard_radius": 3},
        [
            {"when": ["and", ["=", "$core.hostile_near", True], ["=", "$target.visible", True],
                      ["=", "$target.in_range", True]], "then": ["guard"]},
            {"when": ["and", ["=", "$core.hostile_near", True], ["=", "$target.visible", True],
                      ["!=", "$target.in_range", True]], "then": ["step_toward", "target"]},
            {"when": True, "then": ["wait"]},
        ],
    ))
    out.append(_card(
        "preset.survey", "获取信息", "T2",
        "在可见范围内读取来源余量；区分数值 0、未定义、无权限拒绝，隐藏工具值不会被替换。",
        {"cadence": 2},
        [{"when": True, "then": ["survey", "$source.available"]}],
    ))
    out.append(collector_card(50, card_id="preset.collector.composite", name="综合采集运输卡（默认）",
                              description="组合采集、运输与寻路行为；装载只需一次槽位与一次 L。"))
    out.append(collector_card(30, card_id="preset.collector.thirty", name="回运采集卡（30 就回）"))
    out.append(_card(
        "preset.t3.retain_produce", "本体：保留余额再生产", "T3",
        "每个决策节拍在余额足够时保留安全余额并生产一台采集员。",
        {"retain": 35, "cadence": 5, "product": "collector"},
        [{"when": ["and", [">=", "$core.credit", 102], ["=", ["mod", "$tick", 5], 0]],
          "then": ["produce", "collector"]},
         {"when": True, "then": ["wait"]}],
    ))
    out.append(_card(
        "preset.t3.lockdown", "本体：封锁库存", "T3",
        "把核心格库存政策设为封锁；白名单仍可逐条放行。",
        {}, [{"when": True, "then": ["set_policy", "blocked"]}],
    ))
    out.append(_card(
        "preset.t3.allow", "本体：开放交付", "T3",
        "把核心格库存政策设为开放；仍只按实际相邻交付结算。",
        {}, [{"when": True, "then": ["set_policy", "open"]}],
    ))
    out.append(_card(
        "preset.t3.intercept", "本体：预备拦截", "T3",
        "维持本地防御专户，发现本体附近有敌对 T2 时摆出拦截姿态；真正拦截在攻入提交前收费。",
        {"guard_radius": 2},
        [{"when": ["=", "$core.hostile_near", True], "then": ["guard"]},
         {"when": True, "then": ["wait"]}],
    ))
    out.append(_card(
        "preset.building.wall", "建筑：墙", "T2", "承重墙体：不可移动，占据一格并真实阻挡。",
        {}, [{"when": True, "then": ["wait"]}],
    ))
    out.append(_card(
        "preset.building.tower", "建筑：塔", "T2",
        "警戒射程内最近敌对 T2，先付攻击费再造成伤害；无目标就等待。",
        {}, [
            {"when": ["and", ["=", "$target.visible", True], ["=", "$target.in_range", True]],
             "then": ["attack", "nearest_hostile"]},
            {"when": True, "then": ["wait"]},
        ],
    ))
    out.append(_card(
        "preset.building.vault", "建筑：信用库", "T2", "接收相邻 T2 的交付并允许其实际提取；本身不行动。",
        {}, [{"when": True, "then": ["wait"]}],
    ))
    # Composite building guardians: they are just T2 cards too.
    out.append(compose_cards(
        "preset.tower.training", "靶场防御塔（防御卡板）",
        [out[4], out[5]], source="preset",
        nl="自动发现并攻击可见的敌对 T2，只在本体附近警戒。",
    ))
    return out


def find_preset(card_id: str) -> dict[str, Any] | None:
    for card in preset_catalog():
        if card["id"] == card_id:
            return card
    return None
