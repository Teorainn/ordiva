"""Deterministic, single-process Runtime for the Ordiva rule laboratory.

The Runtime owns every write.  T1 modules are declarative ASTs, not callbacks:
the Runtime validates them once and interprets them against immutable
per-Tick snapshots.  T4 settings (variable definitions, appointments,
generators, conflict policy) and one T3 defence policy are ordinary data.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

from .dsl import T1Module, eval_bool, eval_int, validate_module
from .errors import AppointmentError, BudgetError, OrdError
from .scenario import (
    CELL_COUNT,
    AppointmentSpec,
    ConflictPolicy,
    GeneratorSpec,
    ProtocolSpec,
    Scenario,
    VariableSpec,
)


@dataclass(frozen=True)
class TraceEvent:
    """One committed observation.  ``seq`` is emission order, not Tick order."""

    seq: int
    tick: int
    kind: str
    data: Mapping[str, Any]


@dataclass(frozen=True)
class CellSnapshot:
    """Immutable readout of one cell after any pending local catch-up."""

    cell: int
    variables: Mapping[str, int]


@dataclass(frozen=True)
class CellPreview:
    """A non-activating view of a cell, for dashboards and diagnostics.

    Unlike :meth:`Runtime.cell`, reading a preview never runs a lazy rule.
    ``variables`` therefore describes the last materialized local snapshot,
    not what the cell would become after catch-up.
    """

    cell: int
    variables: Mapping[str, int]
    tick: int
    last_synced_tick: int

    @property
    def pending_ticks(self) -> int:
        return max(0, self.tick - self.last_synced_tick)


@dataclass(frozen=True)
class ProtocolSnapshot:
    """A non-mutating readout of one T3 standing protocol."""

    id: str
    account: str
    cost_per_tick: int
    max_increase: int | None
    max_decrease: int | None
    enabled: bool


@dataclass
class _Cell:
    variables: dict[str, int]
    last_synced_tick: int = 0


@dataclass
class _Binding:
    id: str
    cell: int
    variable: str
    module: T1Module
    appointed_by: str


@dataclass
class _Protocol:
    id: str
    account: str
    cost_per_tick: int
    max_increase: int | None
    max_decrease: int | None
    enabled: bool = True


@dataclass(frozen=True)
class _Charge:
    tick: int
    protocol_ids: tuple[str, ...]


@dataclass
class _Stats:
    rule_evaluations: int = 0
    rules_applied: int = 0
    rules_rejected: int = 0
    tick_visits: int = 0
    evaluations_by_cell: list[int] = field(default_factory=lambda: [0] * CELL_COUNT)


def build_runtime(scenario: Scenario, *, conflict_policy: str | None = None) -> Runtime:
    """Build and validate a Runtime without advancing it."""

    return Runtime(scenario, conflict_policy=conflict_policy)


class Runtime:
    """A small deterministic transaction kernel for one T3 jurisdiction."""

    def __init__(self, scenario: Scenario, *, conflict_policy: str | None = None) -> None:
        if not isinstance(scenario, Scenario):
            raise TypeError("scenario must be a Scenario")
        self.scenario = scenario
        self._policy = scenario.conflict_policy if conflict_policy is None else conflict_policy
        if self._policy not in ConflictPolicy.ALL:
            raise OrdError(
                f"invalid scenario: conflict_policy must be one of {list(ConflictPolicy.ALL)}, "
                f"got {self._policy!r}"
            )
        self._tick = 0
        self._cells: list[_Cell] = []
        self._accounts: dict[str, int] = {}
        self._bindings: list[_Binding] = []
        self._generators: list[GeneratorSpec] = []
        self._protocols: list[_Protocol] = []
        self._trace: list[TraceEvent] = []
        self._charges: dict[int, _Charge] = {}
        self._stats = _Stats()
        self._build()

    # ------------------------------------------------------------------ setup

    def _build(self) -> None:
        scenario = self.scenario
        seen_variables: set[str] = set()
        specs: list[VariableSpec] = []
        for spec in scenario.variables:
            if not isinstance(spec, VariableSpec):
                raise OrdError("invalid scenario: variables must be VariableSpec instances")
            if not isinstance(spec.name, str) or not spec.name:
                raise OrdError("invalid scenario: variable names must be non-empty strings")
            if spec.name in seen_variables:
                raise OrdError(f"invalid scenario: duplicate variable definition {spec.name!r}")
            seen_variables.add(spec.name)
            if spec.name == "energy":
                raise OrdError(
                    "invalid scenario: 'energy' is a reserved Runtime account namespace, "
                    "not an ordinary variable"
                )
            for field_name in ("max_value", "initial"):
                value = getattr(spec, field_name)
                if type(value) is not int:
                    raise OrdError(f"invalid scenario: {spec.name}.{field_name} must be an integer")
            if spec.max_value < 0:
                raise OrdError(f"invalid scenario: {spec.name}.max_value must be >= 0")
            if not 0 <= spec.initial <= spec.max_value:
                raise OrdError(
                    f"invalid scenario: {spec.name}.initial must be between 0 and max_value"
                )
            specs.append(spec)

        modules: dict[str, T1Module] = {}
        for module in scenario.modules:
            if not isinstance(module, T1Module):
                raise OrdError("invalid scenario: modules must be T1Module instances")
            if module.id in modules:
                raise OrdError(f"invalid scenario: duplicate module id {module.id!r}")
            if module.target not in seen_variables:
                raise OrdError(
                    f"invalid scenario: module {module.id!r} targets unknown variable {module.target!r}"
                )
            validate_module(module, scenario.limits)
            modules[module.id] = module

        accounts: dict[str, int] = {}
        for account, amount in scenario.initial_energy.items():
            if not isinstance(account, str) or not account:
                raise OrdError("invalid scenario: energy account names must be non-empty strings")
            if type(amount) is not int:
                raise OrdError(f"invalid scenario: energy.{account} must be an integer")
            if amount < 0:
                raise OrdError(f"invalid scenario: energy.{account} must be >= 0")
            accounts[account] = amount

        generators: list[GeneratorSpec] = []
        generator_ids: set[str] = set()
        for generator in scenario.generators:
            if not isinstance(generator, GeneratorSpec):
                raise OrdError("invalid scenario: generators must be GeneratorSpec instances")
            if not isinstance(generator.id, str) or not generator.id:
                raise OrdError("invalid scenario: generator id must be non-empty")
            if generator.id in generator_ids:
                raise OrdError(f"invalid scenario: duplicate generator id {generator.id!r}")
            if generator.account not in accounts:
                raise OrdError(
                    f"invalid scenario: generator {generator.id!r} uses unknown account "
                    f"{generator.account!r}"
                )
            if type(generator.amount) is not int or generator.amount <= 0:
                raise OrdError(
                    f"invalid scenario: generator {generator.id!r} amount must be a positive integer"
                )
            generator_ids.add(generator.id)
            generators.append(generator)

        protocols: list[_Protocol] = []
        protocol_ids: set[str] = set()
        for spec in scenario.protocols:
            if not isinstance(spec, ProtocolSpec):
                raise OrdError("invalid scenario: protocols must be ProtocolSpec instances")
            if not isinstance(spec.id, str) or not spec.id:
                raise OrdError("invalid scenario: protocol id must be non-empty")
            if spec.id in protocol_ids:
                raise OrdError(f"invalid scenario: duplicate protocol id {spec.id!r}")
            if spec.account not in accounts:
                raise OrdError(
                    f"invalid scenario: protocol {spec.id!r} uses unknown account {spec.account!r}"
                )
            if type(spec.cost_per_tick) is not int or spec.cost_per_tick <= 0:
                raise OrdError(
                    f"invalid scenario: protocol {spec.id!r} cost_per_tick must be a positive integer"
                )
            for field_name in ("max_increase", "max_decrease"):
                value = getattr(spec, field_name)
                if value is not None and (type(value) is not int or value < 0):
                    raise OrdError(
                        f"invalid scenario: protocol {spec.id!r} {field_name} must be a "
                        "non-negative integer or null"
                    )
            protocol_ids.add(spec.id)
            protocols.append(
                _Protocol(
                    id=spec.id,
                    account=spec.account,
                    cost_per_tick=spec.cost_per_tick,
                    max_increase=spec.max_increase,
                    max_decrease=spec.max_decrease,
                )
            )

        bindings: list[_Binding] = []
        binding_ids: set[str] = set()
        occupied: set[tuple[int, str]] = set()
        max_bindings = scenario.limits.max_rules_per_tick
        for index, appointment in enumerate(scenario.appointments):
            label = f"appointment[{index}]"
            if not isinstance(appointment, AppointmentSpec):
                raise OrdError("invalid scenario: appointments must be AppointmentSpec instances")
            try:
                cell_id = _check_cell_id(appointment.cell)
            except OrdError as exc:
                raise AppointmentError(f"{label}: {exc}") from exc
            if appointment.variable not in seen_variables:
                raise AppointmentError(
                    f"{label}: unknown target variable {appointment.variable!r}"
                )
            module = modules.get(appointment.module_id)
            if module is None:
                raise AppointmentError(f"{label}: unknown module {appointment.module_id!r}")
            if module.target != appointment.variable:
                raise AppointmentError(
                    f"{label}: module {module.id!r} controls {module.target!r}, "
                    f"not {appointment.variable!r}"
                )
            if appointment.appointed_by not in {"T4", "T3"}:
                raise AppointmentError(
                    f"{label}: appointed_by must be 'T4' or 'T3', got {appointment.appointed_by!r}"
                )
            binding_id = appointment.binding_id or f"binding-{index + 1:02d}"
            if not isinstance(binding_id, str) or not binding_id:
                raise AppointmentError(f"{label}: id must be a non-empty string")
            if binding_id in binding_ids:
                raise AppointmentError(f"{label}: duplicate binding id {binding_id!r}")
            if (cell_id, appointment.variable) in occupied:
                raise AppointmentError(
                    f"{label}: cell {cell_id} variable {appointment.variable!r} "
                    "already has a T1 binding"
                )
            if len(bindings) >= max_bindings:
                raise BudgetError(
                    f"appointment would create {len(bindings) + 1} T1 bindings; "
                    f"max_rules_per_tick is {max_bindings}"
                )
            binding_ids.add(binding_id)
            occupied.add((cell_id, appointment.variable))
            bindings.append(
                _Binding(
                    id=binding_id,
                    cell=cell_id,
                    variable=appointment.variable,
                    module=module,
                    appointed_by=appointment.appointed_by,
                )
            )

        # Commit only after every setting has validated.
        self._cells = [
            _Cell({spec.name: spec.initial for spec in specs}) for _ in range(CELL_COUNT)
        ]
        self._accounts = accounts
        self._bindings = bindings
        self._generators = generators
        self._protocols = protocols

    # --------------------------------------------------------------- inspection

    @property
    def tick(self) -> int:
        return self._tick

    @property
    def conflict_policy(self) -> str:
        return self._policy

    @property
    def lazy(self) -> bool:
        return self.scenario.lazy

    @property
    def trace(self) -> tuple[TraceEvent, ...]:
        """All trace events, including local catch-up caused by reads so far."""

        return tuple(self._trace)

    def energy_balance(self, account: str | None = None) -> int | Mapping[str, int]:
        if account is None:
            return dict(self._accounts)
        if account not in self._accounts:
            raise OrdError(f"unknown energy account {account!r}")
        return self._accounts[account]

    def stats(self) -> dict[str, Any]:
        """Counters only.  Reading stats does not activate lazy environments."""

        return {
            "rule_evaluations": self._stats.rule_evaluations,
            "rules_applied": self._stats.rules_applied,
            "rules_rejected": self._stats.rules_rejected,
            "tick_visits": self._stats.tick_visits,
            "evaluations_by_cell": list(self._stats.evaluations_by_cell),
        }

    def peek_cell(self, cell_id: int) -> CellPreview:
        """Read a cell's materialized snapshot without running pending rules.

        This is the observing side of laziness: it is safe for a periodic UI
        refresh to call it.  Use :meth:`cell` to deliberately catch the cell up.
        """

        cell = _check_cell_id(cell_id)
        state = self._cells[cell]
        return CellPreview(
            cell=cell,
            variables=MappingProxyType(dict(state.variables)),
            tick=self._tick,
            last_synced_tick=state.last_synced_tick,
        )

    def peek_cells(self) -> tuple[CellPreview, ...]:
        """Return every cell preview without materializing any environment."""

        return tuple(self.peek_cell(cell_id) for cell_id in range(CELL_COUNT))

    def protocol_snapshots(self) -> tuple[ProtocolSnapshot, ...]:
        """Return protocol status without materializing local environments."""

        return tuple(
            ProtocolSnapshot(
                id=protocol.id,
                account=protocol.account,
                cost_per_tick=protocol.cost_per_tick,
                max_increase=protocol.max_increase,
                max_decrease=protocol.max_decrease,
                enabled=protocol.enabled,
            )
            for protocol in self._protocols
        )

    def cell(self, cell_id: int) -> CellSnapshot:
        """Read one cell, materializing its pending lazy Ticks if necessary."""

        cell = _check_cell_id(cell_id)
        self._sync_cell(cell, self._tick)
        return CellSnapshot(
            cell=cell,
            variables=MappingProxyType(dict(self._cells[cell].variables)),
        )

    def cells(self) -> tuple[CellSnapshot, ...]:
        return tuple(self.cell(cell_id) for cell_id in range(CELL_COUNT))

    def materialize_all(self) -> tuple[CellSnapshot, ...]:
        """Bring every cell through the current global Tick (an observation)."""

        return self.cells()

    def state_dict(self) -> dict[str, Any]:
        """Return a stable representation of all logical state.

        For a lazy Runtime this observes every cell, so it counts as activating
        those pending environments.  Compare two modes after calling this.
        """

        return {
            "tick": self._tick,
            "conflict_policy": self._policy,
            "energy": dict(self._accounts),
            "cells": [
                {"cell": cell.cell, "variables": dict(cell.variables)}
                for cell in self.materialize_all()
            ],
            "protocols": [
                {
                    "id": protocol.id,
                    "account": protocol.account,
                    "cost_per_tick": protocol.cost_per_tick,
                    "enabled": protocol.enabled,
                }
                for protocol in self._protocols
            ],
        }

    def digest(self) -> str:
        payload = json.dumps(self.state_dict(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    # ---------------------------------------------------------------- evolution

    def step(self, ticks: int = 1, *, activate: Iterable[int] | None = None) -> None:
        """Advance global Ticks.

        In eager mode every cell runs each Tick and ``activate`` must be omitted.
        In lazy mode only cells listed in ``activate`` run that Tick; all other
        cells are caught up later from the per-Tick defence charge history.
        ``activate`` applies to every Tick covered by this call.
        """

        if type(ticks) is not int or ticks <= 0:
            raise OrdError("ticks must be a positive integer")
        active: set[int] | None
        if activate is None:
            active = None
        else:
            if not self.lazy:
                raise OrdError("activate is only meaningful for a lazy Runtime")
            if isinstance(activate, (str, bytes)) or not isinstance(activate, Iterable):
                raise OrdError("activate must be an iterable of cell ids")
            active = set()
            for cell_id in activate:
                active.add(_check_cell_id(cell_id))
        for _ in range(ticks):
            self._advance_one(active if self.lazy else None)

    def _advance_one(self, active: set[int] | None) -> None:
        self._tick += 1
        tick = self._tick

        # Protocol renewal is a global standing cost, independent of activity.
        charged: list[str] = []
        for protocol in self._protocols:
            if not protocol.enabled:
                continue
            before = self._accounts[protocol.account]
            if before >= protocol.cost_per_tick:
                after = before - protocol.cost_per_tick
                self._accounts[protocol.account] = after
                charged.append(protocol.id)
                self._emit(
                    "protocol.charged",
                    {
                        "protocol": protocol.id,
                        "account": protocol.account,
                        "amount": protocol.cost_per_tick,
                        "balance_before": before,
                        "balance_after": after,
                    },
                )
            else:
                protocol.enabled = False
                self._emit(
                    "protocol.lapsed",
                    {
                        "protocol": protocol.id,
                        "account": protocol.account,
                        "required": protocol.cost_per_tick,
                        "balance": before,
                    },
                )
        self._charges[tick] = _Charge(tick=tick, protocol_ids=tuple(charged))

        for generator in self._generators:
            before = self._accounts[generator.account]
            after = before + generator.amount
            self._accounts[generator.account] = after
            self._emit(
                "energy.generated",
                {
                    "generator": generator.id,
                    "account": generator.account,
                    "amount": generator.amount,
                    "balance_before": before,
                    "balance_after": after,
                },
            )

        if not self.lazy:
            cells = range(CELL_COUNT)
        else:
            cells = sorted(active) if active is not None else ()
        for cell_id in cells:
            self._sync_cell(cell_id, tick)

    def _sync_cell(self, cell_id: int, through_tick: int) -> None:
        cell = self._cells[cell_id]
        start = cell.last_synced_tick
        if through_tick <= start:
            return
        # A normal one-Tick activation is not a catch-up.  Emit this diagnostic
        # only when missed Ticks are being replayed in one observation.
        if self.lazy and through_tick > start + 1:
            self._emit(
                "cell.catchup",
                {"cell": cell_id, "from_tick": start, "to_tick": through_tick},
            )
        bindings = [binding for binding in self._bindings if binding.cell == cell_id]
        for tick in range(start + 1, through_tick + 1):
            charge = self._charges.get(tick)
            if charge is None:
                # This can only be reached by corrupting Runtime internals.
                raise OrdError(f"missing protocol charge record for tick {tick}")
            self._stats.tick_visits += 1
            snapshot = dict(cell.variables)
            pending: dict[str, int] = {}
            for binding in bindings:
                assert binding.variable == binding.module.target
                new_value = self._evaluate_binding(
                    binding,
                    snapshot,
                    tick,
                    charge.protocol_ids,
                )
                if new_value is not None:
                    pending[binding.variable] = new_value
            if pending:
                cell.variables.update(pending)
            cell.last_synced_tick = tick

    def _evaluate_binding(
        self,
        binding: _Binding,
        snapshot: Mapping[str, int],
        tick: int,
        charged_protocol_ids: tuple[str, ...],
    ) -> int | None:
        """Evaluate one T1 against the snapshot; return a proposed value or None."""

        self._stats.rule_evaluations += 1
        self._stats.evaluations_by_cell[binding.cell] += 1
        module = binding.module
        if not eval_bool(module.condition, snapshot):
            return None
        current = snapshot[module.target]
        operand = eval_int(module.operand, snapshot)
        attempted = current + operand if module.operation == "add" else operand
        delta = attempted - current
        base = {
            "cell": binding.cell,
            "target": binding.variable,
            "module": module.id,
            "binding": binding.id,
            "appointed_by": binding.appointed_by,
            "before": current,
            "attempted": attempted,
            "delta": delta,
        }
        cap = self._variable_cap(module.target)
        if not 0 <= attempted <= cap:
            self._stats.rules_rejected += 1
            self._emit("rule.rejected", {**base, "reason": "out_of_range"}, tick=tick)
            return None

        exempt = (
            binding.appointed_by == "T4"
            and self._policy == ConflictPolicy.T4_APPOINTEE_EXEMPT
        )
        if not exempt:
            blocking = self._first_blocking_protocol(delta, charged_protocol_ids)
            if blocking is not None:
                self._stats.rules_rejected += 1
                self._emit(
                    "rule.rejected",
                    {**base, "reason": "protocol_constraint", "protocol": blocking},
                    tick=tick,
                )
                return None

        self._stats.rules_applied += 1
        self._emit(
            "rule.applied",
            {
                **base,
                "after": attempted,
                "exempt_from_t3": bool(
                    binding.appointed_by == "T4"
                    and self._policy == ConflictPolicy.T4_APPOINTEE_EXEMPT
                ),
            },
            tick=tick,
        )
        return attempted

    def _variable_cap(self, variable: str) -> int:
        for spec in self.scenario.variables:
            if spec.name == variable:
                return spec.max_value
        raise AssertionError(f"validated variable missing from scenario: {variable}")

    def _first_blocking_protocol(
        self, delta: int, charged_protocol_ids: tuple[str, ...]
    ) -> str | None:
        for protocol_id in charged_protocol_ids:
            protocol = next(p for p in self._protocols if p.id == protocol_id)
            if delta > 0 and protocol.max_increase is not None and delta > protocol.max_increase:
                return protocol.id
            if delta < 0 and protocol.max_decrease is not None and -delta > protocol.max_decrease:
                return protocol.id
        return None

    def _emit(self, kind: str, data: Mapping[str, Any], *, tick: int | None = None) -> None:
        self._trace.append(
            TraceEvent(
                seq=len(self._trace) + 1,
                tick=self._tick if tick is None else tick,
                kind=kind,
                data=MappingProxyType(dict(data)),
            )
        )


def _check_cell_id(cell_id: int) -> int:
    if type(cell_id) is not int or not 0 <= cell_id < CELL_COUNT:
        raise OrdError(f"cell id must be an integer from 0 to {CELL_COUNT - 1}")
    return cell_id
