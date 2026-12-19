"""The MVP rule language.

The DSL is deliberately a small data tree of integer expressions and bounded
boolean expressions.  It has no function calls, assignment, loops, or
recursion.  Rules are *data*; only :mod:`ordiva.core.kernel` can turn a rule into a
state change.

Scenario authors normally build modules through :mod:`ordiva.core.scenario`, which
also accepts a JSON encoding of the same trees.
"""

from __future__ import annotations

import operator
from collections.abc import Mapping
from dataclasses import dataclass

from .errors import DslError

Env = Mapping[str, int]


class Expr:
    """Base class for expression nodes."""

    __slots__ = ()


@dataclass(frozen=True, slots=True)
class IntLit(Expr):
    value: int


@dataclass(frozen=True, slots=True)
class Var(Expr):
    name: str


@dataclass(frozen=True, slots=True)
class Neg(Expr):
    operand: Expr


@dataclass(frozen=True, slots=True)
class BinOp(Expr):
    op: str  # "+", "-", "*"
    left: Expr
    right: Expr


@dataclass(frozen=True, slots=True)
class BoolLit(Expr):
    value: bool


@dataclass(frozen=True, slots=True)
class Compare(Expr):
    op: str  # "==", "!=", "<", "<=", ">", ">="
    left: Expr
    right: Expr


@dataclass(frozen=True, slots=True)
class BoolOp(Expr):
    """``and`` / ``or`` over one or more arguments, or ``not`` over one."""

    op: str
    args: tuple[Expr, ...]


@dataclass(frozen=True, slots=True)
class Limits:
    """Static execution budgets for the MVP.

    These are host-computation limits, not game resources.  They are checked
    when a module is registered or a binding is appointed, so an accepted
    rule set cannot make one Tick run an unbounded amount of DSL work.
    """

    max_rules_per_tick: int = 256
    max_expr_nodes: int = 64
    max_expr_depth: int = 16

    def __post_init__(self) -> None:
        if self.max_rules_per_tick < 1:
            raise DslError("max_rules_per_tick must be at least 1")
        if self.max_expr_nodes < 1:
            raise DslError("max_expr_nodes must be at least 1")
        if self.max_expr_depth < 1:
            raise DslError("max_expr_depth must be at least 1")


@dataclass(frozen=True, slots=True)
class T1Module:
    """A T1 rule module: a condition and one operation on one target variable.

    ``target`` is part of the module.  Appointing the module to a different
    variable is rejected by the runtime; so is a condition or operand that
    refers to any variable other than ``target``.
    """

    id: str
    target: str
    condition: Expr
    operation: str  # "add" or "set"
    operand: Expr


_INT_BINARY = {"+": operator.add, "-": operator.sub, "*": operator.mul}
_COMPARE = {
    "==": operator.eq,
    "!=": operator.ne,
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
}


def validate_int_expr(
    expr: Expr,
    *,
    allowed_vars: set[str] | frozenset[str],
    limits: Limits,
    label: str = "integer expression",
) -> None:
    """Reject malformed, overly large, or out-of-scope integer expressions."""

    _check_int(expr, allowed_vars, limits, depth=1, counter=[0], label=label)


def validate_bool_expr(
    expr: Expr,
    *,
    allowed_vars: set[str] | frozenset[str],
    limits: Limits,
    label: str = "condition",
) -> None:
    """Reject malformed, overly large, or out-of-scope conditions."""

    _check_bool(expr, allowed_vars, limits, depth=1, counter=[0], label=label)


def _count(counter: list[int], limits: Limits, label: str) -> None:
    counter[0] += 1
    if counter[0] > limits.max_expr_nodes:
        raise DslError(
            f"{label} exceeds max_expr_nodes={limits.max_expr_nodes}"
        )


def _check_depth(depth: int, limits: Limits, label: str) -> None:
    if depth > limits.max_expr_depth:
        raise DslError(f"{label} exceeds max_expr_depth={limits.max_expr_depth}")


def _check_int(
    expr: object,
    allowed: set[str] | frozenset[str],
    limits: Limits,
    *,
    depth: int,
    counter: list[int],
    label: str,
) -> None:
    _check_depth(depth, limits, label)
    _count(counter, limits, label)
    match expr:
        case IntLit(value):
            if type(value) is not int:
                raise DslError(f"{label}: integer literal must be an int")
        case Var(name):
            if not isinstance(name, str) or name not in allowed:
                raise DslError(
                    f"{label}: variable {name!r} is not visible to this rule "
                    f"(visible: {sorted(allowed)})"
                )
        case Neg(operand):
            _check_int(
                operand,
                allowed,
                limits,
                depth=depth + 1,
                counter=counter,
                label=label,
            )
        case BinOp(op, left, right):
            if op not in _INT_BINARY:
                raise DslError(f"{label}: unsupported binary operator {op!r}")
            _check_int(
                left,
                allowed,
                limits,
                depth=depth + 1,
                counter=counter,
                label=label,
            )
            _check_int(
                right,
                allowed,
                limits,
                depth=depth + 1,
                counter=counter,
                label=label,
            )
        case _:
            raise DslError(f"{label}: expected an integer expression, got {type(expr).__name__}")


def _check_bool(
    expr: object,
    allowed: set[str] | frozenset[str],
    limits: Limits,
    *,
    depth: int,
    counter: list[int],
    label: str,
) -> None:
    _check_depth(depth, limits, label)
    _count(counter, limits, label)
    match expr:
        case BoolLit(value):
            if type(value) is not bool:
                raise DslError(f"{label}: boolean literal must be a bool")
        case Compare(op, left, right):
            if op not in _COMPARE:
                raise DslError(f"{label}: unsupported comparison {op!r}")
            _check_int(
                left,
                allowed,
                limits,
                depth=depth + 1,
                counter=counter,
                label=label,
            )
            _check_int(
                right,
                allowed,
                limits,
                depth=depth + 1,
                counter=counter,
                label=label,
            )
        case BoolOp(op, args):
            if op not in {"and", "or", "not"}:
                raise DslError(f"{label}: unsupported boolean operator {op!r}")
            if not isinstance(args, tuple) or not args:
                raise DslError(f"{label}: {op!r} needs at least one argument")
            if op == "not" and len(args) != 1:
                raise DslError(f"{label}: 'not' needs exactly one argument")
            for arg in args:
                _check_bool(
                    arg,
                    allowed,
                    limits,
                    depth=depth + 1,
                    counter=counter,
                    label=label,
                )
        case _:
            raise DslError(f"{label}: expected a boolean expression, got {type(expr).__name__}")


def eval_int(expr: Expr, env: Env) -> int:
    """Evaluate an already validated integer expression."""

    match expr:
        case IntLit(value):
            return value
        case Var(name):
            try:
                return env[name]
            except KeyError as exc:
                raise DslError(f"variable {name!r} is not available") from exc
        case Neg(operand):
            return -eval_int(operand, env)
        case BinOp(op, left, right):
            try:
                return _INT_BINARY[op](eval_int(left, env), eval_int(right, env))
            except KeyError as exc:
                raise DslError(f"unsupported integer operator {op!r}") from exc
        case _:
            raise DslError(f"not an integer expression: {type(expr).__name__}")


def eval_bool(expr: Expr, env: Env) -> bool:
    """Evaluate an already validated boolean expression."""

    match expr:
        case BoolLit(value):
            return value
        case Compare(op, left, right):
            try:
                return bool(_COMPARE[op](eval_int(left, env), eval_int(right, env)))
            except KeyError as exc:
                raise DslError(f"unsupported comparison {op!r}") from exc
        case BoolOp(op, args):
            if op == "and":
                return all(eval_bool(arg, env) for arg in args)
            if op == "or":
                return any(eval_bool(arg, env) for arg in args)
            if op == "not" and len(args) == 1:
                return not eval_bool(args[0], env)
            raise DslError(f"malformed boolean operator {op!r}")
        case _:
            raise DslError(f"not a boolean expression: {type(expr).__name__}")


def validate_module(module: T1Module, limits: Limits) -> None:
    """Validate one T1 module against the static DSL limits."""

    if not isinstance(module.id, str) or not module.id.strip():
        raise DslError("module id must be a non-empty string")
    if not isinstance(module.target, str) or not module.target.strip():
        raise DslError(f"module {module.id!r}: target must be a non-empty string")
    if module.operation not in {"add", "set"}:
        raise DslError(
            f"module {module.id!r}: operation must be 'add' or 'set', "
            f"got {module.operation!r}"
        )
    allowed = frozenset({module.target})
    validate_bool_expr(
        module.condition,
        allowed_vars=allowed,
        limits=limits,
        label=f"module {module.id!r} condition",
    )
    validate_int_expr(
        module.operand,
        allowed_vars=allowed,
        limits=limits,
        label=f"module {module.id!r} operand",
    )
