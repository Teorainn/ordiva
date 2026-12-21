"""The single restricted DSL used by presets, composed cards and model output.

There is no ``eval`` and no unrestricted script execution.  A card is JSON:
metadata, parameters, and ordered prefix-expression rules.  Every caller
(preset, GUI editor, simulated model, real Host model) is checked by the same
``validate_card`` function before it may be persisted or loaded.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Any

CARD_FORMAT = "ordiva.card.v1"
DSL_VERSION = "1.2"
MAX_DEPTH = 10
MAX_NODES = 120
MAX_RULES = 24
SCOPES = ("T1", "T2", "T3", "T4")
SOURCES = ("preset", "composed", "sim-llm", "host-llm", "user", "debug")

OPS = {
    "and", "or", "not", "=", "!=", "<", "<=", ">", ">=",
    "+", "-", "*", "mod", "min", "max",
}
ACTIONS = {
    "gather_once", "begin_return", "step_toward", "deliver", "collect",
    "attack", "guard", "survey", "produce", "enable_vision", "wait",
    "set_policy", "produce_from_preset", "replenish_wallet",
}
TARGETS = ("core", "source", "target")
PRODUCTS = ("collector", "raider", "guardian")
UNITS = ("credit", "wood", "stone", "plank")

# Fields are an explicit capability surface.  In particular there is no
# ``$tick`` wrinkle: tick is a read-only scalar, only available when the actor
# currently has read permission (the engine removes it from the context when
# hidden).  No field can name another entity's private inventory.
COMMON_VARS = {
    "tick",
    "threshold", "target_amount", "reserve", "empty_return",
    "min_wallet",
    "self.carry", "self.carry_credit", "self.credit", "self.capacity",
    "self.wallet",
    "self.intent", "self.hp", "self.max_hp", "self.kind", "self.x", "self.y",
    "self.at_source", "self.at_core", "self.in_range", "self.room",
    "core.credit", "core.at", "core.distance", "core.wood", "core.stone",
    "core.plank", "core.hostile_near", "core.stock_credit",
    "source.available", "source.distance", "source.at", "source.negentropy",
    "target.hp", "target.hostile", "target.visible", "target.in_range",
    "target.in_los", "target.distance", "target.kind",
    "room.cells", "room.owner_id", "world.tick_readable",
}

_SCOPE_VARS = {
    "T1": {"tick", "self.carry", "threshold", "reserve"},
    "T2": COMMON_VARS,
    "T3": COMMON_VARS | {"self.quota"},
    "T4": COMMON_VARS | {"world.tick_readable"},
}


class CardError(ValueError):
    """A card failed validation; nothing has been persisted or charged."""

    def __init__(self, message: str, *, code: str = "invalid-card"):
        super().__init__(message)
        self.code = code


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _expr(node: Any, scope: str, depth: int, counter: list[int]) -> None:
    counter[0] += 1
    if counter[0] > MAX_NODES:
        raise CardError(f"表达式超过 {MAX_NODES} 个节点", code="too-large")
    if depth > MAX_DEPTH:
        raise CardError(f"表达式超过最大深度 {MAX_DEPTH}", code="too-deep")
    if isinstance(node, (bool, int, str)):
        if isinstance(node, str) and node.startswith("$"):
            name = node[1:]
            if name not in _SCOPE_VARS[scope]:
                raise CardError(f"越权或未知字段 {node}", code="forbidden-field")
        return
    if not isinstance(node, list) or not node:
        raise CardError("表达式必须是标量或前缀操作树", code="bad-expression")
    op = node[0]
    if op in ("and", "or"):
        args = node[1:]
        if len(args) < 1 or len(args) > 8:
            raise CardError(f"{op} 需要 1–8 个布尔参数")
        for x in args:
            _expr(x, scope, depth + 1, counter)
        return
    if op == "not":
        if len(node) != 2:
            raise CardError("not 需要一个参数")
        _expr(node[1], scope, depth + 1, counter)
        return
    if op in ("=", "!=", "<", "<=", ">", ">="):
        if len(node) != 3:
            raise CardError(f"{op} 需要两个参数")
        _expr(node[1], scope, depth + 1, counter)
        _expr(node[2], scope, depth + 1, counter)
        return
    if op in ("+", "-", "*", "mod"):
        if len(node) != 3:
            raise CardError(f"{op} 需要两个参数")
        _expr(node[1], scope, depth + 1, counter)
        _expr(node[2], scope, depth + 1, counter)
        return
    if op in ("min", "max"):
        if not 3 <= len(node) <= 6:
            raise CardError(f"{op} 需要 2–5 个参数")
        for x in node[1:]:
            _expr(x, scope, depth + 1, counter)
        return
    raise CardError(f"未知操作符 {op!r}", code="unknown-operator")


def _action(node: Any, scope: str) -> None:
    if not isinstance(node, list) or not node:
        raise CardError("then 必须是动作列表")
    op = node[0]
    if op not in ACTIONS:
        raise CardError(f"未知动作 {op!r}", code="unknown-action")
    if op in ("gather_once", "begin_return", "wait", "guard"):
        if len(node) != 1:
            raise CardError(f"{op} 不接受参数")
        return
    if op in ("step_toward",):
        if len(node) != 2 or node[1] not in TARGETS:
            raise CardError("step_toward 只接受 core、source 或 target")
        return
    if op in ("deliver", "collect"):
        if len(node) != 3 or node[1] not in UNITS:
            raise CardError(f"{op} 需要 (资源, 明确数量表达式)")
        _expr(node[2], scope, 0, [0])
        return
    if op == "attack":
        if len(node) != 2 or node[1] not in ("nearest_hostile", "target"):
            raise CardError("attack 只接受 nearest_hostile 或 target")
        return
    if op == "survey":
        if len(node) != 2:
            raise CardError("survey 需要一个字段")
        _expr(node[1], scope, 0, [0])
        return
    if op == "enable_vision":
        if len(node) != 2 or not _is_int(node[1]) or not 1 <= node[1] <= 9:
            raise CardError("enable_vision 半径必须为 1–9 的整数")
        return
    if op == "replenish_wallet":
        if len(node) != 2:
            raise CardError("replenish_wallet 需要一个目标钱包余额表达式")
        _expr(node[1], scope, 0, [0])
        if scope != "T2":
            raise CardError("只有 T2 可以请求从核心地面补给行动钱包", code="wrong-scope")
        return
    if op in ("produce", "produce_from_preset"):
        if len(node) != 2 or node[1] not in PRODUCTS:
            raise CardError("produce 只接受预设单位名称")
        if scope != "T3":
            raise CardError("只有 T3 可以执行生产动作", code="wrong-scope")
        return
    if op == "set_policy":
        if len(node) != 2 or node[1] not in ("open", "blocked"):
            raise CardError("set_policy 只接受 open 或 blocked")
        if scope not in ("T3", "T4"):
            raise CardError("该尺度不能设置库存政策", code="wrong-scope")


def validate_card(raw: Any, *, expected_scope: str | None = None) -> dict[str, Any]:
    """Validate and return a defensive deep copy of a card.

    The error messages are intentionally useful in the GUI: they say whether
    the failure is shape, scope, permission, depth or a missing capability.
    """

    if not isinstance(raw, dict):
        raise CardError("卡片必须是 JSON 对象")
    card = deepcopy(raw)
    required = {"format", "id", "name", "version", "scope", "source", "nl", "params", "rules"}
    missing = sorted(required - set(card))
    if missing:
        raise CardError("缺少字段: " + ", ".join(missing))
    if card["format"] != CARD_FORMAT:
        raise CardError("未知卡片格式（只接受 ordiva.card.v1）", code="bad-format")
    if card["scope"] not in SCOPES:
        raise CardError("scope 必须是 T1–T4 之一", code="wrong-scope")
    if expected_scope and card["scope"] != expected_scope:
        raise CardError(f"该槽位需要 {expected_scope} 卡，收到 {card['scope']}", code="wrong-scope")
    if card["source"] not in SOURCES:
        raise CardError("未知卡片来源")
    if not isinstance(card["id"], str) or not card["id"] or len(card["id"]) > 96:
        raise CardError("卡片 id 不合法")
    if not _is_int(card["version"]) or card["version"] < 1:
        raise CardError("卡片 version 必须为正整数")
    if not isinstance(card["name"], str) or not card["name"].strip():
        raise CardError("卡片必须有自然语言名称")
    if not isinstance(card["nl"], str) or len(card["nl"]) > 2000:
        raise CardError("卡面说明过长")
    if not isinstance(card["params"], dict):
        raise CardError("params 必须是对象")
    for k, v in card["params"].items():
        if not isinstance(k, str) or k.startswith("$"):
            raise CardError("参数名不合法")
        if not isinstance(v, (int, bool, str)) or isinstance(v, float):
            raise CardError(f"参数 {k} 只能是整数、布尔或短文本")
    rules = card["rules"]
    if not isinstance(rules, list) or not 1 <= len(rules) <= MAX_RULES:
        raise CardError(f"规则数必须在 1–{MAX_RULES} 之间")
    for i, rule in enumerate(rules):
        if not isinstance(rule, dict) or set(rule) != {"when", "then"}:
            raise CardError(f"第 {i + 1} 条规则必须只含 when 与 then")
        _expr(rule["when"], card["scope"], 0, [0])
        _action(rule["then"], card["scope"])
    if card["scope"] == "T1":
        for rule in rules:
            if not rule["when"] and rule["then"] == ["wait"]:
                continue
        # T1 rules are separately required to be predictable by the engine.
        if card.get("evolution") not in (None, "const", "linear", "periodic"):
            raise CardError("T1 只接受可验证的演化方式，复杂决策须使用 T2+ 卡", code="unpredictable-T1")
    return card


def compose_cards(card_id: str, name: str, cards: list[dict[str, Any]], *, source: str,
                  nl: str = "", params: dict[str, Any] | None = None) -> dict[str, Any]:
    """Assemble several validated card segments into one new version."""

    if not cards:
        raise CardError("没有可组合的卡段")
    scope = cards[0]["scope"]
    if any(c["scope"] != scope for c in cards):
        raise CardError("不能把不同尺度的卡直接组合")
    merged = {
        "format": CARD_FORMAT, "id": card_id, "name": name, "version": 1,
        "scope": scope, "source": source,
        "nl": nl or "组合：" + " + ".join(c["name"] for c in cards),
        "params": dict(params or {}),
        "rules": [deepcopy(r) for c in cards for r in validate_card(c)["rules"]],
        "composed_of": [{"id": c["id"], "version": c["version"]} for c in cards],
    }
    return validate_card(merged)


def _get(context: dict[str, Any], name: str) -> Any:
    if name in context:
        return context[name]
    parts = name.split(".")
    cur: Any = context
    for part in parts:
        if not isinstance(cur, dict) or part not in cur:
            raise CardError(f"上下文中无字段 {name}", code="missing-field")
        cur = cur[part]
    return cur


def evaluate(node: Any, context: dict[str, Any]) -> Any:
    """Evaluate an already-validated expression against a resolved context."""

    if isinstance(node, str) and node.startswith("$"):
        return _get(context, node[1:])
    if isinstance(node, (bool, int, str)):
        return node
    op = node[0]
    if op == "and":
        return all(bool(evaluate(x, context)) for x in node[1:])
    if op == "or":
        return any(bool(evaluate(x, context)) for x in node[1:])
    if op == "not":
        return not bool(evaluate(node[1], context))
    if op in ("min", "max"):
        vals = [evaluate(x, context) for x in node[1:]]
        return min(vals) if op == "min" else max(vals)
    a, b = evaluate(node[1], context), evaluate(node[2], context)
    if op == "=":
        return a == b
    if op == "!=":
        return a != b
    if op in ("<", "<=", ">", ">="):
        if not isinstance(a, (int, float)) or not isinstance(b, (int, float)) or isinstance(a, bool) or isinstance(b, bool):
            raise CardError("大小比较只接受数字")
        return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]
    if op in ("+", "-", "*", "mod"):
        if not _is_int(a) or not _is_int(b):
            raise CardError("算术只接受整数")
        if op == "+":
            return a + b
        if op == "-":
            return a - b
        if op == "*":
            return a * b
        if b == 0:
            raise CardError("不能除以 0")
        return a % b
    raise CardError(f"未知操作符 {op}")


def describe_card(card: dict[str, Any]) -> str:
    """A compact, human-readable face for the inspector."""

    segs = []
    for r in card["rules"]:
        act = r["then"][0]
        segs.append(act)
    return f"{card['name']} · v{card['version']} · {card['scope']} · " + " → ".join(dict.fromkeys(segs))


@dataclass(frozen=True)
class RuleVersion:
    id: str
    version: int

    @classmethod
    def of(cls, card: dict[str, Any]) -> "RuleVersion":
        return cls(card["id"], int(card["version"]))
