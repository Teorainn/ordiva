"""Scenario definitions and the small JSON encoding used by the MVP runner."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from .dsl import BinOp, BoolLit, BoolOp, Compare, Expr, IntLit, Limits, Neg, T1Module, Var
from .errors import ScenarioError


class ConflictPolicy:
    """The two experimental answers to the T4-appointee/T3-constraint question."""

    CONSTRAINTS_BIND_WRITERS = "constraints_bind_writers"
    T4_APPOINTEE_EXEMPT = "t4_appointee_exempt"
    ALL = (CONSTRAINTS_BIND_WRITERS, T4_APPOINTEE_EXEMPT)


DEFAULT_POLICY = ConflictPolicy.CONSTRAINTS_BIND_WRITERS
CELL_COUNT = 9


@dataclass(frozen=True)
class VariableSpec:
    """One ordinary T2V variable type.  MVP variables are non-negative integers."""

    name: str
    max_value: int
    initial: int = 0


@dataclass(frozen=True)
class AppointmentSpec:
    """A request to bind one T1 module to one cell variable."""

    cell: int
    variable: str
    module_id: str
    appointed_by: str = "T4"
    binding_id: str | None = None


@dataclass(frozen=True)
class GeneratorSpec:
    """A T4-licensed source of energy.  It is not a T1 variable controller."""

    id: str
    account: str
    amount: int


@dataclass(frozen=True)
class ProtocolSpec:
    """A T3 standing protocol, paid per Tick by the Runtime.

    The MVP only models the absolute-defence shape: a uniform limit on the
    per-Tick change of every ordinary variable in every cell.  ``None`` means
    that side is unlimited.  A protocol starts enabled in the MVP.
    """

    id: str
    account: str
    cost_per_tick: int
    max_increase: int | None = 0
    max_decrease: int | None = 0


@dataclass(frozen=True)
class Scenario:
    name: str
    description: str = ""
    variables: tuple[VariableSpec, ...] = ()
    modules: tuple[T1Module, ...] = ()
    appointments: tuple[AppointmentSpec, ...] = ()
    initial_energy: Mapping[str, int] = field(default_factory=dict)
    generators: tuple[GeneratorSpec, ...] = ()
    protocols: tuple[ProtocolSpec, ...] = ()
    conflict_policy: str = DEFAULT_POLICY
    lazy: bool = False
    limits: Limits = field(default_factory=Limits)
    ticks: int = 1

    def but(self, **changes: Any) -> Scenario:
        """Return a copy with selected fields replaced."""

        return replace(self, **changes)


def _fail(source: str, message: str) -> ScenarioError:
    return ScenarioError(f"{source}: {message}")


def load_scenario_file(path: str | Path) -> Scenario:
    """Read and parse one JSON scenario."""

    path = Path(path)
    text = path.read_text(encoding="utf-8")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise _fail(str(path), f"invalid JSON: {exc}") from exc
    return scenario_from_dict(data, source=str(path))


def scenario_from_dict(data: Any, *, source: str = "<scenario>") -> Scenario:
    """Parse the JSON-shaped scenario mapping.

    Parsing only checks data shape.  Semantic checks (unknown variables,
    invalid bindings, bad account names, ...) belong to the Runtime.
    """

    if not isinstance(data, dict):
        raise _fail(source, "scenario must be a JSON object")
    allowed_top = {
        "name",
        "description",
        "variables",
        "modules",
        "appointments",
        "energy",
        "generators",
        "protocols",
        "conflict_policy",
        "lazy",
        "limits",
        "ticks",
    }
    extra = set(data) - allowed_top
    if extra:
        raise _fail(source, f"unknown top-level field(s): {sorted(extra)}")

    name = data.get("name")
    if not isinstance(name, str) or not name:
        raise _fail(source, "name must be a non-empty string")
    description = data.get("description", "")
    if not isinstance(description, str):
        raise _fail(source, "description must be a string")

    variables: list[VariableSpec] = []
    raw_variables = data.get("variables", {})
    if not isinstance(raw_variables, dict):
        raise _fail(source, "variables must be an object keyed by variable name")
    for var_name, raw in raw_variables.items():
        where = f"variables.{var_name}"
        if not isinstance(var_name, str) or not var_name:
            raise _fail(source, f"{where}: variable name must be non-empty")
        if not isinstance(raw, dict):
            raise _fail(source, f"{where}: must be an object")
        extra = set(raw) - {"max", "initial", "type"}
        if extra:
            raise _fail(source, f"{where}: unknown field(s) {sorted(extra)}")
        if raw.get("type", "int") != "int":
            raise _fail(source, f"{where}: MVP supports only type 'int'")
        if "max" not in raw:
            raise _fail(source, f"{where}: missing 'max'")
        variables.append(
            VariableSpec(
                name=var_name,
                max_value=_int_value(raw["max"], source, f"{where}.max"),
                initial=_int_value(raw.get("initial", 0), source, f"{where}.initial"),
            )
        )

    modules: list[T1Module] = []
    raw_modules = data.get("modules", {})
    if not isinstance(raw_modules, dict):
        raise _fail(source, "modules must be an object keyed by module id")
    for module_id, raw in raw_modules.items():
        where = f"modules.{module_id}"
        if not isinstance(module_id, str) or not module_id:
            raise _fail(source, f"{where}: module id must be non-empty")
        if not isinstance(raw, dict):
            raise _fail(source, f"{where}: must be an object")
        extra = set(raw) - {"target", "when", "effect"}
        if extra:
            raise _fail(source, f"{where}: unknown field(s) {sorted(extra)}")
        for required in ("target", "when", "effect"):
            if required not in raw:
                raise _fail(source, f"{where}: missing {required!r}")
        target = raw["target"]
        if not isinstance(target, str) or not target:
            raise _fail(source, f"{where}.target must be a non-empty string")
        effect = raw["effect"]
        if not isinstance(effect, dict):
            raise _fail(source, f"{where}.effect must be an object")
        op = effect.get("op")
        if op == "add":
            operand = effect.get("amount")
            wanted = {"op", "amount"}
        elif op == "set":
            operand = effect.get("value")
            wanted = {"op", "value"}
        else:
            raise _fail(source, f"{where}.effect.op must be 'add' or 'set'")
        extra = set(effect) - wanted
        if extra:
            raise _fail(source, f"{where}.effect: unknown field(s) {sorted(extra)}")
        if operand is None:
            raise _fail(source, f"{where}.effect: missing operand")
        modules.append(
            T1Module(
                id=module_id,
                target=target,
                condition=_parse_expr(raw["when"], source, f"{where}.when"),
                operation=op,
                operand=_parse_expr(operand, source, f"{where}.effect"),
            )
        )

    appointments: list[AppointmentSpec] = []
    raw_appointments = data.get("appointments", [])
    if not isinstance(raw_appointments, list):
        raise _fail(source, "appointments must be a list")
    for index, raw in enumerate(raw_appointments):
        where = f"appointments[{index}]"
        if not isinstance(raw, dict):
            raise _fail(source, f"{where}: must be an object")
        extra = set(raw) - {"id", "cell", "variable", "module", "appointed_by"}
        if extra:
            raise _fail(source, f"{where}: unknown field(s) {sorted(extra)}")
        for required in ("cell", "variable", "module"):
            if required not in raw:
                raise _fail(source, f"{where}: missing {required!r}")
        binding_id = raw.get("id")
        if binding_id is not None and (not isinstance(binding_id, str) or not binding_id):
            raise _fail(source, f"{where}.id must be a non-empty string")
        appointed_by = raw.get("appointed_by", "T4")
        if not isinstance(appointed_by, str):
            raise _fail(source, f"{where}.appointed_by must be a string")
        appointments.append(
            AppointmentSpec(
                cell=_int_value(raw["cell"], source, f"{where}.cell"),
                variable=_string_value(raw["variable"], source, f"{where}.variable"),
                module_id=_string_value(raw["module"], source, f"{where}.module"),
                appointed_by=appointed_by,
                binding_id=binding_id,
            )
        )

    energy_raw = data.get("energy", {})
    initial_energy: dict[str, int] = {}
    if not isinstance(energy_raw, dict):
        raise _fail(source, "energy must be an object keyed by account name")
    for account, amount in energy_raw.items():
        if not isinstance(account, str) or not account:
            raise _fail(source, "energy account names must be non-empty strings")
        initial_energy[account] = _int_value(amount, source, f"energy.{account}")

    generators: list[GeneratorSpec] = []
    raw_generators = data.get("generators", [])
    if not isinstance(raw_generators, list):
        raise _fail(source, "generators must be a list")
    for index, raw in enumerate(raw_generators):
        where = f"generators[{index}]"
        if not isinstance(raw, dict):
            raise _fail(source, f"{where}: must be an object")
        extra = set(raw) - {"id", "account", "amount"}
        if extra:
            raise _fail(source, f"{where}: unknown field(s) {sorted(extra)}")
        for required in ("id", "account", "amount"):
            if required not in raw:
                raise _fail(source, f"{where}: missing {required!r}")
        generators.append(
            GeneratorSpec(
                id=_string_value(raw["id"], source, f"{where}.id"),
                account=_string_value(raw["account"], source, f"{where}.account"),
                amount=_int_value(raw["amount"], source, f"{where}.amount"),
            )
        )

    protocols: list[ProtocolSpec] = []
    raw_protocols = data.get("protocols", [])
    if not isinstance(raw_protocols, list):
        raise _fail(source, "protocols must be a list")
    for index, raw in enumerate(raw_protocols):
        where = f"protocols[{index}]"
        if not isinstance(raw, dict):
            raise _fail(source, f"{where}: must be an object")
        extra = set(raw) - {"id", "account", "cost_per_tick", "max_increase", "max_decrease"}
        if extra:
            raise _fail(source, f"{where}: unknown field(s) {sorted(extra)}")
        for required in ("id", "account", "cost_per_tick"):
            if required not in raw:
                raise _fail(source, f"{where}: missing {required!r}")
        protocols.append(
            ProtocolSpec(
                id=_string_value(raw["id"], source, f"{where}.id"),
                account=_string_value(raw["account"], source, f"{where}.account"),
                cost_per_tick=_int_value(raw["cost_per_tick"], source, f"{where}.cost_per_tick"),
                max_increase=_optional_int(raw.get("max_increase", 0), source, f"{where}.max_increase"),
                max_decrease=_optional_int(raw.get("max_decrease", 0), source, f"{where}.max_decrease"),
            )
        )

    policy = data.get("conflict_policy", DEFAULT_POLICY)
    if policy not in ConflictPolicy.ALL:
        raise _fail(
            source,
            f"conflict_policy must be one of {list(ConflictPolicy.ALL)}, got {policy!r}",
        )
    lazy = data.get("lazy", False)
    if type(lazy) is not bool:
        raise _fail(source, "lazy must be a boolean")

    limits = Limits()
    raw_limits = data.get("limits")
    if raw_limits is not None:
        if not isinstance(raw_limits, dict):
            raise _fail(source, "limits must be an object")
        extra = set(raw_limits) - {"max_rules_per_tick", "max_expr_nodes", "max_expr_depth"}
        if extra:
            raise _fail(source, f"limits: unknown field(s) {sorted(extra)}")
        limits = Limits(
            max_rules_per_tick=_int_value(
                raw_limits.get("max_rules_per_tick", Limits.max_rules_per_tick),
                source,
                "limits.max_rules_per_tick",
            ),
            max_expr_nodes=_int_value(
                raw_limits.get("max_expr_nodes", Limits.max_expr_nodes),
                source,
                "limits.max_expr_nodes",
            ),
            max_expr_depth=_int_value(
                raw_limits.get("max_expr_depth", Limits.max_expr_depth),
                source,
                "limits.max_expr_depth",
            ),
        )

    ticks = _int_value(data.get("ticks", 1), source, "ticks")
    return Scenario(
        name=name,
        description=description,
        variables=tuple(variables),
        modules=tuple(modules),
        appointments=tuple(appointments),
        initial_energy=initial_energy,
        generators=tuple(generators),
        protocols=tuple(protocols),
        conflict_policy=policy,
        lazy=lazy,
        limits=limits,
        ticks=ticks,
    )


def _int_value(value: Any, source: str, where: str) -> int:
    if type(value) is not int:
        raise _fail(source, f"{where} must be an integer")
    return value


def _optional_int(value: Any, source: str, where: str) -> int | None:
    if value is None:
        return None
    return _int_value(value, source, where)


def _string_value(value: Any, source: str, where: str) -> str:
    if not isinstance(value, str) or not value:
        raise _fail(source, f"{where} must be a non-empty string")
    return value


def _parse_expr(value: Any, source: str, where: str) -> Expr:
    """Parse the JSON encoding of an expression.

    - integers and booleans are literals
    - ``{"var": "name"}`` reads a variable
    - ``{"op": "...", "args": [...]}`` builds arithmetic, comparison or boolean nodes
    """

    if type(value) is int:
        return IntLit(value)
    if type(value) is bool:
        return BoolLit(value)
    if not isinstance(value, dict):
        raise _fail(source, f"{where}: expected an integer, boolean, variable reference, or expression object")
    if set(value) == {"var"}:
        return Var(_string_value(value["var"], source, f"{where}.var"))
    if set(value) != {"op", "args"}:
        raise _fail(source, f"{where}: an expression object needs exactly 'op' and 'args', or exactly 'var'")
    op = value["op"]
    args = value["args"]
    if not isinstance(op, str) or not isinstance(args, list) or not args:
        raise _fail(source, f"{where}: 'op' must be a string and 'args' a non-empty list")
    parsed = tuple(_parse_expr(arg, source, f"{where}.args[{i}]") for i, arg in enumerate(args))

    if op in {"+", "*"}:
        if len(args) < 2:
            raise _fail(source, f"{where}: {op!r} needs at least two arguments")
        node: Expr = parsed[0]
        for right in parsed[1:]:
            node = BinOp(op, node, right)
        return node
    if op == "-":
        if len(args) == 1:
            return Neg(parsed[0])
        if len(args) == 2:
            return BinOp("-", parsed[0], parsed[1])
        raise _fail(source, f"{where}: '-' needs one or two arguments")
    if op in {"==", "!=", "<", "<=", ">", ">="}:
        if len(args) != 2:
            raise _fail(source, f"{where}: comparison {op!r} needs exactly two arguments")
        return Compare(op, parsed[0], parsed[1])
    if op in {"and", "or"}:
        return BoolOp(op, parsed)
    if op == "not":
        if len(args) != 1:
            raise _fail(source, f"{where}: 'not' needs exactly one argument")
        return BoolOp("not", parsed)
    raise _fail(source, f"{where}: unknown operator {op!r}")
