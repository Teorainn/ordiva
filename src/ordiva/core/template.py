"""Static world templates for the template-backed world engine.

Nothing in this module allocates entity ids or mutates world state.  A
template contains *prototypes* (entity types, variables and rules) plus a
layout tree.  :mod:`ordiva.core.world` materializes that tree into persistent
world data when a new game starts.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from .errors import TemplateError


FORMAT = "ordiva.world-template"
VERSION = 1
_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_ID = re.compile(r"^[a-z][a-z0-9_-]*$")
_INT_OPS = {"+", "-", "*"}
_CMP_OPS = {"==", "!=", "<", "<=", ">", ">="}
_BOOL_OPS = {"and", "or", "not"}
_DIRECT_OPS = {"=", "+=", "-="}


def _require_dict(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise TemplateError(f"{where} must be an object")
    return value


def _check_keys(
    value: Mapping[str, Any],
    *,
    required: set[str],
    allowed: set[str],
    where: str,
) -> None:
    missing = sorted(required - value.keys())
    if missing:
        raise TemplateError(f"{where} is missing required field(s): {', '.join(missing)}")
    extra = sorted(value.keys() - allowed)
    if extra:
        raise TemplateError(f"{where} has unknown field(s): {', '.join(extra)}")


def _check_name(value: Any, where: str) -> str:
    if not isinstance(value, str) or not _NAME.fullmatch(value):
        raise TemplateError(f"{where} must be an identifier, got {value!r}")
    return value


def _check_text(value: Any, where: str, *, nonempty: bool = False) -> str:
    if not isinstance(value, str) or (nonempty and not value):
        raise TemplateError(f"{where} must be a {'non-empty ' if nonempty else ''}string")
    return value


def _check_bool(value: Any, where: str) -> bool:
    if type(value) is not bool:
        raise TemplateError(f"{where} must be a boolean")
    return value


def _positive_int(value: Any, where: str) -> int:
    if type(value) is not int or value <= 0:
        raise TemplateError(f"{where} must be a positive integer")
    return value


def _string_list(value: Any, where: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise TemplateError(f"{where} must be an array")
    result: list[str] = []
    for index, item in enumerate(value):
        name = _check_name(item, f"{where}[{index}]")
        if name in result:
            raise TemplateError(f"{where} contains duplicate name {name!r}")
        result.append(name)
    return tuple(result)


# ------------------------------------------------------------------ expression


@dataclass(frozen=True)
class Literal:
    value: int | bool


@dataclass(frozen=True)
class ParamRef:
    name: str


@dataclass(frozen=True)
class VarRef:
    name: str
    scope: str | None = None


@dataclass(frozen=True)
class Arithmetic:
    op: str
    args: tuple[Expr, ...]


@dataclass(frozen=True)
class Comparison:
    op: str
    left: Expr
    right: Expr


@dataclass(frozen=True)
class Boolean:
    op: str
    args: tuple[Expr, ...]


Expr = Literal | ParamRef | VarRef | Arithmetic | Comparison | Boolean


@dataclass(frozen=True)
class Effect:
    """One direct mutation or call in a rule's effect list."""

    target_var: str
    target_scope: str | None
    op: str
    value: Expr

    @property
    def is_call(self) -> bool:
        return self.op not in _DIRECT_OPS


@dataclass(frozen=True)
class RuleSpec:
    name: str
    tier: int
    scopes: tuple[str, ...]
    params: tuple[str, ...]
    when: Expr | None
    effects: tuple[Effect, ...]
    description: str = ""
    explicit_all: bool = False


@dataclass(frozen=True)
class VariableSpec:
    name: str
    tier: int
    type: str
    initial: int | bool
    description: str = ""
    minimum: int | None = None
    maximum: int | None = None


@dataclass(frozen=True)
class EntityType:
    name: str
    tier: int
    vars: Mapping[str, VariableSpec]
    rules: Mapping[str, RuleSpec]
    description: str = ""


@dataclass(frozen=True)
class LayoutNode:
    type: str
    name: str | None = None
    controller: str | None = None
    children: tuple[LayoutNode, ...] = ()
    lattice: tuple[int, int] | None = None
    meta: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Template:
    id: str
    name: str
    description: str
    raw: Mapping[str, Any]
    defaults: Mapping[str, Any]
    entity_types: Mapping[str, EntityType]
    root: LayoutNode
    digest: str

    @property
    def root_type(self) -> EntityType:
        return self.entity_types[self.root.type]

    @property
    def rules(self) -> Mapping[str, RuleSpec]:
        return self.root_type.rules


def _readable_variables(types: Mapping[str, EntityType], root_type: str) -> set[str]:
    # A bare variable read checks the receiver first and then the root.  Every
    # rule currently lives on the root type, so the union is its readable set.
    return set(types[root_type].vars)


def _all_variable_names(types: Mapping[str, EntityType]) -> set[str]:
    return {name for definition in types.values() for name in definition.vars}


def _parse_expr(
    raw: Any,
    *,
    params: tuple[str, ...],
    scopes: tuple[str, ...],
    readable: set[str],
    all_vars: set[str],
    where: str,
) -> Expr:
    if type(raw) is bool or type(raw) is int:
        return Literal(raw)
    if isinstance(raw, str):
        if raw not in params:
            raise TemplateError(f"{where}: unknown parameter {raw!r}")
        return ParamRef(raw)
    if isinstance(raw, dict):
        _check_keys(raw, required={"var"}, allowed={"var", "scope"}, where=where)
        name = _check_name(raw["var"], f"{where}.var")
        scope = raw.get("scope")
        if scope is not None:
            scope = _check_name(scope, f"{where}.scope")
            if scope not in scopes:
                raise TemplateError(f"{where}: scope {scope!r} is not declared by the rule")
            if name not in all_vars:
                raise TemplateError(f"{where}: no entity type declares variable {name!r}")
        elif name not in readable:
            raise TemplateError(f"{where}: unknown variable {name!r}")
        return VarRef(name, scope)
    if not isinstance(raw, list) or not raw or not isinstance(raw[0], str):
        raise TemplateError(f"{where} must be a literal, parameter, variable, or operator array")
    op, operands = raw[0], raw[1:]
    if op in _INT_OPS:
        if op == "-" and len(operands) == 1:
            pass
        elif len(operands) != 2:
            raise TemplateError(f"{where}: arithmetic operator {op!r} expects two operands")
        parsed = tuple(
            _parse_expr(
                item,
                params=params,
                scopes=scopes,
                readable=readable,
                all_vars=all_vars,
                where=f"{where}.arg[{index}]",
            )
            for index, item in enumerate(operands)
        )
        return Arithmetic(op, parsed)
    if op in _CMP_OPS:
        if len(operands) != 2:
            raise TemplateError(f"{where}: comparison {op!r} expects two operands")
        left = _parse_expr(
            operands[0],
            params=params,
            scopes=scopes,
            readable=readable,
            all_vars=all_vars,
            where=f"{where}.left",
        )
        right = _parse_expr(
            operands[1],
            params=params,
            scopes=scopes,
            readable=readable,
            all_vars=all_vars,
            where=f"{where}.right",
        )
        return Comparison(op, left, right)
    if op in _BOOL_OPS:
        if op == "not" and len(operands) != 1:
            raise TemplateError(f"{where}: boolean operator 'not' expects one operand")
        parsed = tuple(
            _parse_expr(
                item,
                params=params,
                scopes=scopes,
                readable=readable,
                all_vars=all_vars,
                where=f"{where}.arg[{index}]",
            )
            for index, item in enumerate(operands)
        )
        return Boolean(op, parsed)
    raise TemplateError(f"{where}: unknown operator {op!r}")


def _parse_rule(
    name: str,
    raw: Any,
    *,
    all_rules: set[str],
    readable: set[str],
    all_vars: set[str],
    where: str,
) -> RuleSpec:
    data = _require_dict(raw, where)
    _check_keys(
        data,
        required={"tier", "scopes", "params", "effects"},
        allowed={"tier", "scopes", "params", "when", "effects", "description"},
        where=where,
    )
    tier = _positive_int(data["tier"], f"{where}.tier")
    scopes = _string_list(data["scopes"], f"{where}.scopes")
    params = _string_list(data["params"], f"{where}.params")
    if set(scopes) & set(params):
        raise TemplateError(f"{where}: names cannot be both scopes and params")
    description = _check_text(data.get("description", ""), f"{where}.description")
    when_raw = data.get("when", [])
    if when_raw == []:
        when = None
    else:
        when = _parse_expr(
            when_raw,
            params=params,
            scopes=scopes,
            readable=readable,
            all_vars=all_vars,
            where=f"{where}.when",
        )
    effects_raw = data["effects"]
    if not isinstance(effects_raw, list):
        raise TemplateError(f"{where}.effects must be an array")
    explicit_all = bool(effects_raw) and effects_raw[0] == "all"
    operation_rows = effects_raw[1:] if explicit_all else effects_raw
    if not explicit_all and "all" in effects_raw:
        raise TemplateError(f"{where}.effects: 'all' must be the first item of the effect list")
    effects: list[Effect] = []
    for index, row in enumerate(operation_rows):
        item_where = f"{where}.effects[{index + (1 if explicit_all else 0)}]"
        if not isinstance(row, list) or len(row) != 3:
            raise TemplateError(f"{item_where} must be [target, operation, expression]")
        target_raw, op, operand_raw = row
        if not isinstance(target_raw, dict):
            raise TemplateError(f"{item_where}: target must be a variable reference object")
        _check_keys(
            target_raw,
            required={"var"},
            allowed={"var", "scope"},
            where=f"{item_where}.target",
        )
        target_var = _check_name(target_raw["var"], f"{item_where}.target.var")
        target_scope = target_raw.get("scope")
        if target_scope is not None:
            target_scope = _check_name(target_scope, f"{item_where}.target.scope")
            if target_scope not in scopes:
                raise TemplateError(f"{item_where}: scope {target_scope!r} is not declared")
            if target_var not in all_vars:
                raise TemplateError(f"{item_where}: no entity type declares {target_var!r}")
        elif target_var not in readable:
            raise TemplateError(f"{item_where}: unknown variable {target_var!r}")
        if not isinstance(op, str):
            raise TemplateError(f"{item_where}.operation must be a string")
        if op not in _DIRECT_OPS:
            if op not in all_rules:
                raise TemplateError(f"{item_where}: unknown rule {op!r}")
        operand = _parse_expr(
            operand_raw,
            params=params,
            scopes=scopes,
            readable=readable,
            all_vars=all_vars,
            where=f"{item_where}.expression",
        )
        effects.append(Effect(target_var, target_scope, op, operand))
    return RuleSpec(
        name=name,
        tier=tier,
        scopes=scopes,
        params=params,
        when=when,
        effects=tuple(effects),
        description=description,
        explicit_all=explicit_all,
    )


def _check_calls(rules: Mapping[str, RuleSpec]) -> None:
    for rule in rules.values():
        for effect in rule.effects:
            if effect.is_call and len(rules[effect.op].params) != 1:
                raise TemplateError(
                    f"rule {rule.name!r}: call to {effect.op!r} must target a one-parameter rule"
                )

    visiting: set[str] = set()
    done: set[str] = set()

    def visit(name: str, trail: list[str]) -> None:
        if name in done:
            return
        if name in visiting:
            start = trail.index(name)
            raise TemplateError(
                "recursive rule calls are not allowed: " + " -> ".join(trail[start:] + [name])
            )
        visiting.add(name)
        for effect in rules[name].effects:
            if effect.is_call:
                visit(effect.op, trail + [effect.op])
        visiting.remove(name)
        done.add(name)

    for name in rules:
        visit(name, [name])


def _parse_layout_node(
    raw: Any,
    *,
    type_names: set[str],
    where: str,
) -> LayoutNode:
    data = _require_dict(raw, where)
    _check_keys(
        data,
        required={"type"},
        allowed={"type", "name", "controller", "children", "lattice", "meta", "cell"},
        where=where,
    )
    type_name = _check_text(data["type"], f"{where}.type", nonempty=True)
    if type_name not in type_names:
        raise TemplateError(f"{where}: unknown entity type {type_name!r}")
    name = None
    if "name" in data:
        name = _check_text(data["name"], f"{where}.name", nonempty=True)
    controller = None
    if data.get("controller") is not None:
        controller = _check_text(data["controller"], f"{where}.controller", nonempty=True)
        if controller not in type_names:
            raise TemplateError(f"{where}: unknown controller type {controller!r}")
    if "children" in data and "lattice" in data:
        raise TemplateError(f"{where}: use either children or lattice, not both")
    children: tuple[LayoutNode, ...] = ()
    if "children" in data:
        raw_children = data["children"]
        if not isinstance(raw_children, list):
            raise TemplateError(f"{where}.children must be an array")
        children = tuple(
            _parse_layout_node(
                item,
                type_names=type_names,
                where=f"{where}.children[{index}]",
            )
            for index, item in enumerate(raw_children)
        )
    lattice = None
    if "lattice" in data:
        raw_lattice = data["lattice"]
        if (
            not isinstance(raw_lattice, list)
            or len(raw_lattice) != 2
            or any(type(item) is not int or item <= 0 for item in raw_lattice)
        ):
            raise TemplateError(f"{where}.lattice must be [positive_rows, positive_columns]")
        lattice = (raw_lattice[0], raw_lattice[1])
    if "meta" in data and "cell" in data:
        raise TemplateError(f"{where}: put cell inside meta or use the cell shorthand, not both")
    meta: dict[str, Any] = {}
    if "meta" in data:
        meta = dict(_require_dict(data["meta"], f"{where}.meta"))
        _json_metadata(meta, f"{where}.meta")
    if "cell" in data:
        cell = data["cell"]
        if type(cell) is not int or cell < 0:
            raise TemplateError(f"{where}.cell must be a non-negative integer")
        meta["cell"] = cell
    return LayoutNode(type_name, name, controller, children, lattice, meta)


def _json_metadata(value: Any, where: str) -> None:
    if value is None or type(value) in {bool, int, str}:
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _json_metadata(item, f"{where}[{index}]")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise TemplateError(f"{where}: metadata keys must be strings")
            _json_metadata(item, f"{where}.{key}")
        return
    raise TemplateError(f"{where}: metadata must contain only JSON null/bool/int/string values")


def _parse_variable(
    name: str,
    raw: Any,
    *,
    where: str,
) -> VariableSpec:
    data = _require_dict(raw, where)
    _check_keys(
        data,
        required={"tier", "type", "initial"},
        allowed={
            "tier",
            "type",
            "initial",
            "description",
            "min",
            "max",
        },
        where=where,
    )
    tier = _positive_int(data["tier"], f"{where}.tier")
    type_name = data["type"]
    if type_name not in {"int", "bool"}:
        raise TemplateError(f"{where}.type must be 'int' or 'bool'")
    initial = data["initial"]
    if type_name == "bool":
        initial = _check_bool(initial, f"{where}.initial")
        if "min" in data or "max" in data:
            raise TemplateError(f"{where}: bool variables cannot declare min/max")
        minimum = maximum = None
    else:
        if type(initial) is not int:
            raise TemplateError(f"{where}.initial must be an integer")
        minimum = data.get("min")
        maximum = data.get("max")
        if minimum is not None and type(minimum) is not int:
            raise TemplateError(f"{where}.min must be an integer")
        if maximum is not None and type(maximum) is not int:
            raise TemplateError(f"{where}.max must be an integer")
        if minimum is not None and maximum is not None and minimum > maximum:
            raise TemplateError(f"{where}: min cannot exceed max")
        if minimum is not None and initial < minimum:
            raise TemplateError(f"{where}.initial is below min")
        if maximum is not None and initial > maximum:
            raise TemplateError(f"{where}.initial is above max")
    description = _check_text(data.get("description", ""), f"{where}.description")
    return VariableSpec(name, tier, type_name, initial, description, minimum, maximum)


def template_from_dict(raw: Any) -> Template:
    """Parse and validate a template without instantiating any entities."""

    data = _require_dict(raw, "template")
    _check_keys(
        data,
        required={"format", "version", "id", "name", "entity_types", "root"},
        allowed={
            "format",
            "version",
            "id",
            "name",
            "description",
            "defaults",
            "entity_types",
            "root",
        },
        where="template",
    )
    if data["format"] != FORMAT:
        raise TemplateError(f"template.format must be {FORMAT!r}")
    if type(data["version"]) is not int or data["version"] != VERSION:
        raise TemplateError(f"template.version must be {VERSION}")
    template_id = data["id"]
    if not isinstance(template_id, str) or not _ID.fullmatch(template_id):
        raise TemplateError("template.id must be a lower-case identifier")
    name = _check_text(data["name"], "template.name", nonempty=True)
    description = _check_text(data.get("description", ""), "template.description")
    defaults_raw = _require_dict(data.get("defaults", {}), "template.defaults")
    _check_keys(defaults_raw, required=set(), allowed={"ticks"}, where="template.defaults")
    defaults: dict[str, Any] = {}
    if "ticks" in defaults_raw:
        defaults["ticks"] = _positive_int(defaults_raw["ticks"], "template.defaults.ticks")

    raw_types = _require_dict(data["entity_types"], "template.entity_types")
    if not raw_types:
        raise TemplateError("template.entity_types must declare at least one entity type")
    raw_root = _require_dict(data["root"], "template.root")
    root_type_name = _check_text(raw_root.get("type"), "template.root.type", nonempty=True)
    if root_type_name not in raw_types:
        raise TemplateError(f"template.root: unknown entity type {root_type_name!r}")

    variable_specs: dict[str, dict[str, VariableSpec]] = {}
    all_vars: set[str] = set()
    for type_name, raw_type in raw_types.items():
        _check_name(type_name, "template.entity_types key")
        type_data = _require_dict(raw_type, f"entity_types.{type_name}")
        _check_keys(
            type_data,
            required={"tier"},
            allowed={"tier", "vars", "rules", "description"},
            where=f"entity_types.{type_name}",
        )
        _positive_int(type_data["tier"], f"entity_types.{type_name}.tier")
        _check_text(
            type_data.get("description", ""),
            f"entity_types.{type_name}.description",
        )
        raw_vars = _require_dict(type_data.get("vars", {}), f"entity_types.{type_name}.vars")
        parsed_vars: dict[str, VariableSpec] = {}
        for var_name, raw_var in raw_vars.items():
            _check_name(var_name, f"entity_types.{type_name}.vars key")
            parsed_vars[var_name] = _parse_variable(
                var_name,
                raw_var,
                where=f"entity_types.{type_name}.vars.{var_name}",
            )
        raw_rules = _require_dict(type_data.get("rules", {}), f"entity_types.{type_name}.rules")
        if type_name != root_type_name and raw_rules:
            raise TemplateError(
                f"entity_types.{type_name}: only root type {root_type_name!r} may declare rules"
            )
        variable_specs[type_name] = parsed_vars
        all_vars.update(parsed_vars)

    # Fill in rules only after every rule name is known, so forward calls work.
    root_raw = _require_dict(raw_types[root_type_name], f"entity_types.{root_type_name}")
    raw_rules = _require_dict(root_raw.get("rules", {}), f"entity_types.{root_type_name}.rules")
    rule_names = set(raw_rules)
    for rule_name in raw_rules:
        _check_name(rule_name, f"entity_types.{root_type_name}.rules key")
    readable = set(variable_specs[root_type_name])

    entity_types: dict[str, EntityType] = {}
    for type_name, raw_type in raw_types.items():
        rules: dict[str, RuleSpec] = {}
        if type_name == root_type_name:
            for rule_name, raw_rule in raw_rules.items():
                rules[rule_name] = _parse_rule(
                    rule_name,
                    raw_rule,
                    all_rules=rule_names,
                    readable=readable,
                    all_vars=all_vars,
                    where=f"entity_types.{type_name}.rules.{rule_name}",
                )
            _check_calls(rules)
        entity_types[type_name] = EntityType(
            name=type_name,
            tier=raw_type["tier"],
            vars=variable_specs[type_name],
            rules=rules,
            description=raw_type.get("description", ""),
        )

    root = _parse_layout_node(raw_root, type_names=set(raw_types), where="template.root")
    if root.type != root_type_name:
        raise TemplateError("template.root.type no longer matches the root entity type")
    # A controller reference names a role, not an ordinary blueprint instance.
    # Keeping the two namespaces disjoint makes it possible to verify later
    # that every ``controller_id`` points at an actual controller entity and
    # that no controller is itself managed by another entity.
    layout_types: set[str] = set()
    controller_types: set[str] = set()
    pending = [root]
    while pending:
        node = pending.pop()
        layout_types.add(node.type)
        if node.controller is not None:
            controller_types.add(node.controller)
        pending.extend(node.children)
    ambiguous = sorted(layout_types & controller_types)
    if ambiguous:
        raise TemplateError(
            "entity types cannot be both layout nodes and controllers: "
            + ", ".join(repr(name) for name in ambiguous)
        )
    canonical = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return Template(
        id=template_id,
        name=name,
        description=description,
        raw=data,
        defaults=defaults,
        entity_types=entity_types,
        root=root,
        digest=digest,
    )


def load_template_file(path: str | Path) -> Template:
    """Read one strict JSON template file (comments and trailing commas are rejected)."""

    template_path = Path(path)
    text = template_path.read_text(encoding="utf-8")
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as exc:
        raise TemplateError(f"{template_path}: invalid JSON: {exc}") from exc
    try:
        return template_from_dict(raw)
    except TemplateError as exc:
        raise TemplateError(f"{template_path}: {exc}") from exc


__all__ = [
    "Arithmetic",
    "Boolean",
    "Comparison",
    "Effect",
    "EntityType",
    "Expr",
    "FORMAT",
    "LayoutNode",
    "Literal",
    "ParamRef",
    "RuleSpec",
    "Template",
    "VarRef",
    "VariableSpec",
    "VERSION",
    "load_template_file",
    "template_from_dict",
]
