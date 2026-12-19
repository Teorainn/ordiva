"""Small reproducible experiments on the two policy switches in the MVP."""

from __future__ import annotations

from typing import Any

from .kernel import Runtime
from .presets import defense_scenario
from .scenario import ConflictPolicy


def defense_uniformity(ticks: int = 6) -> dict[str, Any]:
    """Run the frozen-growth scenario under both conflict policies.

    The report includes every cell's value at every Tick, so uniformity can be
    checked directly rather than inferred from an aggregate.
    """

    report: dict[str, Any] = {
        "experiment": "defense_uniformity",
        "ticks": ticks,
        "policies": {},
    }
    for policy in ConflictPolicy.ALL:
        runtime = Runtime(defense_scenario(conflict_policy=policy, ticks=ticks))
        rows: list[dict[str, Any]] = []

        def observe() -> None:
            state = runtime.state_dict()
            rows.append(
                {
                    "tick": state["tick"],
                    "energy": dict(state["energy"]),
                    "protocol_enabled": state["protocols"][0]["enabled"],
                    "matter_by_cell": [
                        cell["variables"]["matter"] for cell in state["cells"]
                    ],
                }
            )

        observe()
        for _ in range(ticks):
            runtime.step()
            observe()
        report["policies"][policy] = {
            "rows": rows,
            "stats": runtime.stats(),
            "digest": runtime.digest(),
        }
    return report


def lazy_equivalence(
    ticks: int = 20, *, activate_cell: int = 0, activate_from_tick: int = 11
) -> dict[str, Any]:
    """Compare an eager world with a lazy one activated partway through.

    The lazy Runtime leaves every local environment untouched while global T4
    rules and T3 renewal charges continue.  From ``activate_from_tick`` on it
    runs one cell per Tick.  Other cells stay pending until the final
    observation materializes them.
    """

    if not 1 <= activate_from_tick <= ticks:
        raise ValueError("activate_from_tick must be between 1 and ticks")
    eager = Runtime(defense_scenario(lazy=False, ticks=ticks))
    eager.step(ticks)
    eager_digest = eager.digest()
    eager_stats = eager.stats()

    lazy = Runtime(defense_scenario(lazy=True, ticks=ticks))
    for tick in range(1, ticks + 1):
        if tick >= activate_from_tick:
            lazy.step(activate=[activate_cell])
        else:
            lazy.step()
    before = {
        "stats": lazy.stats(),
        "energy": dict(lazy.energy_balance()),
        "activated_cell": {
            "cell": activate_cell,
            "matter": lazy.cell(activate_cell).variables["matter"],
        },
    }

    lazy_digest = lazy.digest()
    lazy_after_stats = lazy.stats()
    lazy_state = lazy.state_dict()
    eager_state = eager.state_dict()
    return {
        "experiment": "lazy_equivalence",
        "ticks": ticks,
        "activate_cell": activate_cell,
        "activate_from_tick": activate_from_tick,
        "equivalent": lazy_digest == eager_digest,
        "same_logical_state": lazy_state == eager_state,
        "eager": {"digest": eager_digest, "stats": eager_stats},
        "lazy": {
            "before_full_materialization": before,
            "after_full_materialization": {
                "digest": lazy_digest,
                "stats": lazy_after_stats,
            },
            "saved_evaluations_before_materialization": (
                eager_stats["rule_evaluations"] - before["stats"]["rule_evaluations"]
            ),
            "saved_evaluations_after_materialization": (
                eager_stats["rule_evaluations"]
                - lazy_after_stats["rule_evaluations"]
            ),
        },
        "eager_final_state": eager_state,
        "lazy_final_state": lazy_state,
    }


__all__ = ["defense_uniformity", "lazy_equivalence"]
