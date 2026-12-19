"""Code-defined scenarios used by the CLI demonstrations and tests."""

from __future__ import annotations

from .dsl import BinOp, Compare, IntLit, T1Module, Var
from .scenario import (
    CELL_COUNT,
    AppointmentSpec,
    ConflictPolicy,
    GeneratorSpec,
    ProtocolSpec,
    Scenario,
    VariableSpec,
)


def defense_scenario(
    *,
    conflict_policy: str = ConflictPolicy.CONSTRAINTS_BIND_WRITERS,
    lazy: bool = False,
    ticks: int = 6,
) -> Scenario:
    """Nine identical cells, generous growth, one paid freeze protocol.

    These small round numbers are *illustrative*, not a proposed economy:
    the reserve starts at 3, renewal costs 2 per Tick and T4 supplies 1 per
    Tick back to the reserve.  Consequently the protocol can be paid at Ticks
    1 and 2, then lapses at Tick 3.  Every T4-appointed ``grow`` module wants
    to add 1 to its own cell's ``matter`` variable.

    Under ``constraints_bind_writers`` the freeze wins while it is funded.
    Under ``t4_appointee_exempt`` growth continues while the T3 freeze is
    funded.  Both variants lapse when the reserve cannot pay.
    """

    grow = T1Module(
        id="grow",
        target="matter",
        condition=Compare("<", Var("matter"), IntLit(100)),
        operation="add",
        operand=IntLit(1),
    )
    return Scenario(
        name="frozen_growth",
        description=(
            "Illustrative defence-policy experiment: uniform paid freeze versus "
            "uniform growth in nine identical cells."
        ),
        variables=(VariableSpec(name="matter", max_value=100, initial=0),),
        modules=(grow,),
        appointments=tuple(
            AppointmentSpec(
                cell=cell,
                variable="matter",
                module_id="grow",
                appointed_by="T4",
                binding_id=f"grow-{cell}",
            )
            for cell in range(CELL_COUNT)
        ),
        initial_energy={"reserve": 3},
        generators=(GeneratorSpec(id="t4_renewal", account="reserve", amount=1),),
        protocols=(
            ProtocolSpec(
                id="absolute_defence",
                account="reserve",
                cost_per_tick=2,
                max_increase=0,
                max_decrease=0,
            ),
        ),
        conflict_policy=conflict_policy,
        lazy=lazy,
        ticks=ticks,
    )


__all__ = ["defense_scenario"]
