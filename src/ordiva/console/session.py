"""Presentation-neutral state for the interactive world console.

This module contains no NiceGUI imports.  A :class:`WorldSession` is one
browser tab's independent laboratory: selecting a cell deliberately observes
it through the Runtime, while redraws use non-activating previews so a lazy
world does not accidentally catch up just because the dashboard is open.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..core.dsl import BinOp, BoolLit, BoolOp, Compare, Expr, IntLit, Neg, T1Module, Var
from ..core.errors import OrdError
from ..core.kernel import CellPreview, ProtocolSnapshot, Runtime, TraceEvent
from ..core.presets import defense_scenario
from ..core.scenario import AppointmentSpec, ConflictPolicy


@dataclass(frozen=True)
class Preset:
    """A built-in experiment presented by the console."""

    id: str
    number: str
    title: str
    eyebrow: str
    description: str
    policy: str
    lazy: bool
    ticks: int

    def make_scenario(self):
        return defense_scenario(
            conflict_policy=self.policy,
            lazy=self.lazy,
            ticks=self.ticks,
        )


PRESETS: dict[str, Preset] = {
    "defense": Preset(
        id="defense",
        number="01",
        title="Frozen Growth",
        eyebrow="EXPERIMENT 01 / CONSTRAINTS BIND WRITERS",
        description=(
            "T3 用持续付费的协议冻结局部增长；T4 任命的 T1 同样必须遵守。"
            "观察储备耗尽后协议失效、增长重新发生。"
        ),
        policy=ConflictPolicy.CONSTRAINTS_BIND_WRITERS,
        lazy=False,
        ticks=6,
    ),
    "exempt": Preset(
        id="exempt",
        number="02",
        title="Appointee Exemption",
        eyebrow="EXPERIMENT 02 / T4 APPOINTEE EXEMPT",
        description=(
            "同一个世界，换成另一种待讨论的裁判策略：T4 任命的 T1 不受 T3 协议约束，"
            "而 T3 的扣费与失效仍照常发生。"
        ),
        policy=ConflictPolicy.T4_APPOINTEE_EXEMPT,
        lazy=False,
        ticks=6,
    ),
    "lazy": Preset(
        id="lazy",
        number="03",
        title="Sleeping Sector",
        eyebrow="EXPERIMENT 03 / LAZY ENVIRONMENT",
        description=(
            "全局账本每 Tick 推进，局部环境只在被观测或处于唤醒集时执行。"
            "补齐遗漏的 Tick 需要真实计算，不是免费获得时间。"
        ),
        policy=ConflictPolicy.CONSTRAINTS_BIND_WRITERS,
        lazy=True,
        ticks=20,
    ),
}
PRESET_ORDER = ("defense", "exempt", "lazy")
DEFAULT_PRESET = "defense"


@dataclass(frozen=True)
class EventView:
    """A trace event rendered for humans; ``tone`` drives colour only."""

    seq: int
    tick: int
    kind: str
    label: str
    tone: str
    message: str


# --------------------------------------------------------------------- DSL text


def _int_atom(expr: Expr) -> str:
    text = format_int_expr(expr)
    return f"({text})" if isinstance(expr, BinOp) else text


def format_int_expr(expr: Expr) -> str:
    """Render a validated integer expression as a short, readable formula."""

    match expr:
        case IntLit(value):
            return str(value)
        case Var(name):
            return name
        case Neg(operand):
            return f"-{_int_atom(operand)}"
        case BinOp(op, left, right):
            return f"{_int_atom(left)} {op} {_int_atom(right)}"
        case _:
            return f"<{type(expr).__name__}>"


def _bool_atom(expr: Expr) -> str:
    text = format_bool_expr(expr)
    return f"({text})" if isinstance(expr, BoolOp) else text


def format_bool_expr(expr: Expr) -> str:
    """Render a validated condition without pretending to be valid input DSL."""

    match expr:
        case BoolLit(value):
            return "true" if value else "false"
        case Compare(op, left, right):
            return f"{format_int_expr(left)} {op} {format_int_expr(right)}"
        case BoolOp("not", args):
            return f"not {_bool_atom(args[0])}"
        case BoolOp(op, args):
            return f" {op} ".join(_bool_atom(arg) for arg in args)
        case _:
            return f"<{type(expr).__name__}>"


def format_module_condition(module: T1Module) -> str:
    return f"when {format_bool_expr(module.condition)}"


def format_module_action(module: T1Module) -> str:
    operand = format_int_expr(module.operand)
    if module.operation == "add":
        return f"{module.target} += {operand}"
    return f"{module.target} = {operand}"


# ------------------------------------------------------------------- event text


def describe_event(event: TraceEvent) -> EventView:
    """Turn a Runtime trace record into a concise console message."""

    data: dict[str, Any] = dict(event.data)
    kind = event.kind
    if kind == "rule.applied":
        delta = data["delta"]
        appended = f" [{delta:+d}]"
        exempt = " / T4 exempt from T3" if data.get("exempt_from_t3") else ""
        return EventView(
            event.seq,
            event.tick,
            kind,
            "T1 APPLIED",
            "applied",
            f"CELL {data['cell']:02d} · {data['module']} "
            f"{data['before']} → {data['after']}{appended}{exempt}",
        )
    if kind == "rule.rejected":
        if data.get("reason") == "protocol_constraint":
            detail = f"stopped by protocol {data.get('protocol', '?')}"
            label, tone = "T1 BLOCKED", "blocked"
        else:
            detail = f"out of range · attempted {data.get('attempted')}"
            label, tone = "T1 REJECTED", "warning"
        return EventView(
            event.seq,
            event.tick,
            kind,
            label,
            tone,
            f"CELL {data['cell']:02d} · {data['module']} "
            f"{data['before']} → {data['attempted']} · {detail}",
        )
    if kind == "protocol.charged":
        return EventView(
            event.seq,
            event.tick,
            kind,
            "T3 CHARGED",
            "protocol",
            f"{data['protocol']} billed {data['amount']} from {data['account']} · "
            f"{data['balance_before']} → {data['balance_after']}",
        )
    if kind == "protocol.lapsed":
        return EventView(
            event.seq,
            event.tick,
            kind,
            "T3 LAPSED",
            "alert",
            f"{data['protocol']} needs {data['required']}; "
            f"{data['account']} holds {data['balance']} · protection ended",
        )
    if kind == "energy.generated":
        return EventView(
            event.seq,
            event.tick,
            kind,
            "T4 ENERGY",
            "energy",
            f"{data['generator']} created {data['amount']} for {data['account']} · "
            f"{data['balance_before']} → {data['balance_after']}",
        )
    if kind == "cell.catchup":
        return EventView(
            event.seq,
            event.tick,
            kind,
            "LAZY REPLAY",
            "lazy",
            f"CELL {data['cell']:02d} replayed Ticks {data['from_tick']} → {data['to_tick']}",
        )
    return EventView(event.seq, event.tick, kind, kind.upper(), "neutral", str(data))


# ------------------------------------------------------------------- the session


class WorldSession:
    """Mutable, browser-tab-local control over one deterministic Runtime."""

    def __init__(self, preset_id: str = DEFAULT_PRESET) -> None:
        if preset_id not in PRESETS:
            raise OrdError(f"unknown preset {preset_id!r}")
        self.preset_id = preset_id
        self.runtime = Runtime(PRESETS[preset_id].make_scenario())
        self.selected_cell = 0
        self.awake: set[int] = set()
        self.energy_history: list[dict[str, int]] = [self.energy_accounts]

    # -------------------------------------------------------------- lifecycle
    @property
    def preset(self) -> Preset:
        return PRESETS[self.preset_id]

    @property
    def tick(self) -> int:
        return self.runtime.tick

    @property
    def lazy(self) -> bool:
        return self.runtime.lazy

    @property
    def policy(self) -> str:
        return self.runtime.conflict_policy

    @property
    def energy_accounts(self) -> dict[str, int]:
        balance = self.runtime.energy_balance()
        assert isinstance(balance, dict)
        return balance

    def reset(self, preset_id: str | None = None) -> None:
        """Start over, optionally switching to another built-in experiment."""

        if preset_id is not None:
            if preset_id not in PRESETS:
                raise OrdError(f"unknown preset {preset_id!r}")
            self.preset_id = preset_id
        self.runtime = Runtime(self.preset.make_scenario())
        self.selected_cell = 0
        self.awake = set()
        self.energy_history = [self.energy_accounts]

    def switch_preset(self, preset_id: str) -> None:
        self.reset(preset_id)

    # ------------------------------------------------------------ interaction
    def observe(self, cell_id: int) -> CellPreview:
        """Select a cell and materialize it through the Runtime's read path."""

        self.runtime.cell(cell_id)  # deliberate observation; may catch up a lazy cell
        self.selected_cell = cell_id
        return self.preview(cell_id)

    def preview(self, cell_id: int) -> CellPreview:
        """Safe redraw read: never advances or materializes anything."""

        return self.runtime.peek_cell(cell_id)

    def toggle_awake(self, cell_id: int) -> bool:
        """Toggle a lazy cell's participation in future local advancement."""

        self.runtime.peek_cell(cell_id)  # validates the id without activating it
        if not self.lazy:
            return False
        if cell_id in self.awake:
            self.awake.remove(cell_id)
            return False
        self.awake.add(cell_id)
        return True

    def step(self, ticks: int = 1) -> None:
        """Advance one or more Ticks, recording an energy point after each."""

        if type(ticks) is not int or ticks <= 0:
            raise OrdError("ticks must be a positive integer")
        for _ in range(ticks):
            if self.lazy:
                self.runtime.step(1, activate=sorted(self.awake))
            else:
                self.runtime.step(1)
            self.energy_history.append(self.energy_accounts)

    def protocols(self) -> tuple[ProtocolSnapshot, ...]:
        return self.runtime.protocol_snapshots()

    def stats(self) -> dict[str, Any]:
        return self.runtime.stats()

    def events(self, limit: int | None = None) -> list[EventView]:
        """Newest first, already formatted for the event stream."""

        trace = self.runtime.trace
        selected = reversed(trace) if limit is None else reversed(trace[-limit:])
        return [describe_event(event) for event in selected]

    def cell_appointments(self, cell_id: int) -> tuple[AppointmentSpec, ...]:
        self.runtime.peek_cell(cell_id)
        return tuple(
            appointment
            for appointment in self.runtime.scenario.appointments
            if appointment.cell == cell_id
        )

    def max_value(self, variable: str) -> int | None:
        """Static per-cell capacity for a variable, if declared by the scenario."""

        for spec in self.runtime.scenario.variables:
            if spec.name == variable:
                return spec.max_value
        return None

    def module_for(self, cell_id: int, variable: str) -> T1Module | None:
        """The T1 module bound to one cell variable, if any."""

        for appointment in self.cell_appointments(cell_id):
            if appointment.variable == variable:
                for module in self.runtime.scenario.modules:
                    if module.id == appointment.module_id:
                        return module
        return None

    def latest_cell_event(self, cell_id: int) -> TraceEvent | None:
        """Most recently emitted rule decision for a cell, if any."""

        for event in reversed(self.runtime.trace):
            if event.kind in {"rule.applied", "rule.rejected"} and event.data.get("cell") == cell_id:
                return event
        return None

    def digest(self) -> str:
        """Explicit full observation; dashboard redraws intentionally avoid it."""

        return self.runtime.digest()


__all__ = [
    "DEFAULT_PRESET",
    "PRESET_ORDER",
    "PRESETS",
    "EventView",
    "Preset",
    "WorldSession",
    "describe_event",
    "format_bool_expr",
    "format_int_expr",
    "format_module_action",
    "format_module_condition",
]
