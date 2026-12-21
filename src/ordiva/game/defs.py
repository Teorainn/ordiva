"""Versioned game definitions and exact valuation helpers for Ordiva v1.2."""

from __future__ import annotations

from fractions import Fraction
from typing import Any

RULES_VERSION = "ordiva-rules-v1.2"
WORLD_FORMAT = "ordiva.world.v1"

RESOURCE_DEFAULTS: dict[str, dict[str, Any]] = {
    "credit": {
        "name": "credit", "display": "信用点", "unit_value": "1", "usage": "行动费用、配方投入与计价单位",
        "registered": True, "lo": 0, "hi": 100000, "origin": "内置通用结算物", "visible": True,
    },
    "wood": {
        "name": "wood", "display": "木材", "unit_value": "10", "usage": "可加工成木板，也是建墙的材料",
        "registered": True, "lo": 0, "hi": 100000, "origin": "T4 初始注册", "visible": True,
    },
    "stone": {
        "name": "stone", "display": "石材", "unit_value": "8", "usage": "建塔与加固的材料",
        "registered": True, "lo": 0, "hi": 100000, "origin": "T4 初始注册", "visible": True,
    },
    "plank": {
        "name": "plank", "display": "木板", "unit_value": "18", "usage": "高级墙体与扩容的材料",
        "registered": True, "lo": 0, "hi": 100000, "origin": "T4 初始注册", "visible": True,
    },
}

# Kind is a gameplay archetype, not a separate card type.  Every T2 occupies
# exactly one cell.  Three of them are intentionally immovable.
T2_DEFS: dict[str, dict[str, Any]] = {
    "collector": {
        "name": "采集员", "price": 60, "initial_value": 50, "capacity": 500, "hp": 60,
        "vision": 3, "attack": 6, "range": 1, "movable": True, "can_gather": True,
        "role": "采集、搬运、交付；也能学习战斗或侦察卡",
    },
    "raider": {
        "name": "袭击者", "price": 76, "initial_value": 64, "capacity": 120, "hp": 86,
        "vision": 4, "attack": 14, "range": 1, "movable": True, "can_gather": False,
        "role": "战斗与投放，能破坏障碍并争夺 T2 格",
    },
    "guardian": {
        "name": "守卫", "price": 68, "initial_value": 56, "capacity": 200, "hp": 92,
        "vision": 4, "attack": 11, "range": 1, "movable": True, "can_gather": True,
        "role": "护卫本地本体与资源，配合防御卡拦截",
    },
    "wall": {
        "name": "墙", "price": 38, "initial_value": 30, "capacity": 0, "hp": 120,
        "vision": 1, "attack": 0, "range": 0, "movable": False, "can_gather": False,
        "role": "不可移动的 T2 建筑；占据一格，阻挡移动、视线与攻击弹道",
    },
    "tower": {
        "name": "塔", "price": 74, "initial_value": 60, "capacity": 60, "hp": 78,
        "vision": 4, "attack": 16, "range": 3, "movable": False, "can_gather": False,
        "role": "不可移动的防御建筑；付费攻击射程内的可见敌对目标",
    },
    "vault": {
        "name": "信用库", "price": 58, "initial_value": 46, "capacity": 5000, "hp": 86,
        "vision": 2, "attack": 0, "range": 0, "movable": False, "can_gather": False,
        "role": "不可移动的专用库存桶；只能由相邻 T2 实际交付或提取",
    },
}

RECIPE_DEFAULTS: dict[str, dict[str, Any]] = {
    "r.wood": {
        "name": "信用点压制成木材", "inputs": {"credit": 11}, "outputs": {"wood": 1},
        "extra_loss": "0", "fee": 1, "description": "投入价值 11，产出登记价值 10；另付 1 credit 行动费。",
    },
    "r.stone": {
        "name": "信用点烧结为石材", "inputs": {"credit": 9}, "outputs": {"stone": 1},
        "extra_loss": "0", "fee": 1, "description": "投入价值 9，产出登记价值 8；另付 1 credit 行动费。",
    },
    "r.plank": {
        "name": "木材再加工为木板", "inputs": {"wood": 2}, "outputs": {"plank": 1},
        "extra_loss": "0", "fee": 1, "description": "两份木材登记价值 20，一块木板价值 18；另付 1 credit 行动费。",
    },
    "r.recycle_wood": {
        "name": "回收木材（经 T4 核准）", "inputs": {"wood": 1}, "outputs": {"credit": 8},
        "extra_loss": "0", "fee": 1, "description": "回收上限低于登记价：木材 10 → 至多 8 credit，并付 1 行动费。",
        "recovery": True,
    },
}

ROOM_NAMES = ["炉心工坊", "回响庭院", "静默矿廊", "折光仓", "远庭"]
TUTORIAL_STEPS = [
    ("A", "打开默认采集卡，实时跑到第一次交付", "选择采集员 → 点「运行一步」或「自动运行」。观察余额 8→2、产点 100→150，以及每一笔 1 credit 费用。"),
    ("B", "用预设生产一台 T2", "在「装配厂」选采集员，确认材料/内含值/行动费/装载额度/出生位，点「生产并装载」。缺任一项应整笔失败。"),
    ("C", "修改预设决策，造第二台 T2", "在「卡牌工坊」复制基础预设，改阈值或组合片段，校验并保存新版本；装配它。也可以交给模拟模型生成。"),
    ("D", "用回运卡换策略", "到「卡牌工坊」输入“有 30 就交回生产点，来源空了时有货也先回来”，选择模拟模型生成、装载，然后观察工人在 30 或源空时回程。"),
    ("E", "看见并破坏障碍", "在「图层」选障碍耐久，点一个障碍格。选中相邻单位，点「破坏障碍」；成功按攻击扣费并扣 T1 耐久，归零后阻挡和遮挡同时解除。"),
    ("F", "造墙、塔与信用库", "在装配厂分别选墙、塔、信用库，出生位选不同的空格。它们是不可移动的 T2；用「破障」把自然障碍和建筑墙区分开。"),
    ("G", "造资源并再加工", "打开「资源与配方」：先制造木材/石材，再用两份木材加工木板。每一步显示输入、产出、登记价值与额外损耗。"),
    ("H", "预拦截、白名单与一次攻入", "在「本体防线」充防御款、开关拦截、改库存政策/白名单；派袭击者试入。失守后本体不能自救，旧 T2 仍能行动；用「重置演练」重开。"),
    ("I", "空白练习：不靠示范重做", "点「重置为空白练习」：没有预装工人和成品卡，只有独立练习资金。选择来源、造 T2、选卡、装载、下令，再由 T4 检查结果。"),
]


def frac(value: Any) -> Fraction:
    """Parse an exact decimal/rational value without binary float arithmetic."""

    if isinstance(value, Fraction):
        return value
    if isinstance(value, bool):
        raise ValueError("布尔值不是价格")
    if isinstance(value, (int, str)):
        return Fraction(str(value).strip())
    if isinstance(value, float):
        return Fraction(str(value))
    raise ValueError("价格必须是十进制数或整数的字符串")


def production_charge(theoretical_cost: Any, extra_loss: Any = 0) -> int:
    """Credit-priced production: ceil(cost + extra loss), with a floor of 2."""

    x = frac(theoretical_cost) + frac(extra_loss)
    return max(2, -(-x.numerator // x.denominator))


def recycle_proceeds(theoretical_proceeds: Any, extra_loss: Any = 0) -> int:
    """Credit-priced recovery: floor(proceeds - extra loss), clamped to [0, 1]."""

    x = frac(theoretical_proceeds) - frac(extra_loss)
    return max(0, min(1, x.numerator // x.denominator))


def recipe_valuation(recipe: dict[str, Any], resources: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Compute V_in/V_out from exact registry prices; never use rounded inputs."""

    vin = Fraction(0)
    vout = Fraction(0)
    for name, qty in recipe["inputs"].items():
        price = Fraction(1) if name == "credit" else frac(resources[name]["unit_value"])
        vin += int(qty) * price
    for name, qty in recipe["outputs"].items():
        price = Fraction(1) if name == "credit" else frac(resources[name]["unit_value"])
        vout += int(qty) * price
    extra = frac(recipe.get("extra_loss", "0"))
    return {"vin": vin, "vout": vout, "extra_loss": extra, "strictly_lossy": vout < vin}


def recipe_error(recipe: dict[str, Any], resources: dict[str, dict[str, Any]]) -> str | None:
    for name in list(recipe.get("inputs", {})) + list(recipe.get("outputs", {})):
        if name != "credit" and not resources.get(name, {}).get("registered"):
            return f"配方引用了未注册资源 {name}"
    for side in ("inputs", "outputs"):
        items = recipe.get(side, {})
        if not isinstance(items, dict) or not items:
            return f"{side} 必须是非空的对象"
        for name, qty in items.items():
            if not isinstance(qty, int) or isinstance(qty, bool) or qty <= 0:
                return "配方数量必须是正整数"
    try:
        fee = int(recipe.get("fee", 1))
        if fee <= 0:
            return "每次制造/回收必须另付正 credit 行动费"
        extra = frac(recipe.get("extra_loss", "0"))
        if extra < 0:
            return "额外损耗不能为负"
        val = recipe_valuation(recipe, resources)
    except (ValueError, ZeroDivisionError) as exc:
        return f"计价错误：{exc}"
    if not val["strictly_lossy"]:
        return "登记价值未严格折损：全部产物与副产物价值之和必须小于投入价值"
    if extra > val["vin"] - val["vout"]:
        return "额外损耗超过投入与产出的登记价值差，配方不成立"
    return None
