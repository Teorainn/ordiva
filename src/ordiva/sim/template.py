"""Declarative definitions for the first Credit world.

Everything in this module is ordinary template JSON, validated by the same
parser as ``frontier-v1``.  The native Runtime may only move entities, create
an empty Creep, and decide *when* to offer a rule an opportunity to run.  The
rules below decide whether a Creep is spawned, charged, assigned, harvesting,
returning, or depositing, and perform every economic transfer themselves.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from ..core.template import Template, template_from_dict

TEMPLATE_ID = "credit-colony"


def _v(name: str, scope: str | None = None) -> dict[str, str]:
    ref = {"var": name}
    if scope is not None:
        ref["scope"] = scope
    return ref


def _rule(
    description: str,
    *,
    scopes: list[str] | None = None,
    params: list[str] | None = None,
    when: list[Any] | None = None,
    effects: list[list[Any]] | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "tier": 10,
        "scopes": scopes or [],
        "params": params or [],
        "effects": effects or [],
        "description": description,
    }
    if when is not None:
        result["when"] = when
    return result


def _var(
    kind: str,
    initial: int,
    description: str,
    *,
    minimum: int | None = None,
    maximum: int | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "tier": 1,
        "type": kind,
        "initial": initial,
        "description": description,
    }
    if minimum is not None:
        result["min"] = minimum
    if maximum is not None:
        result["max"] = maximum
    return result


def colony_template_dict() -> dict[str, Any]:
    """Return a fresh JSON-serializable template.

    State codes are integers because the existing template language is
    deliberately scalar.  ``STATE_LABELS`` in :mod:`.runtime` is the single
    presentation mapping; the persisted data remains version-1 compatible.
    """

    # The Controller moves savings from its managed Base into its own treasury
    # before deciding whether a birth is affordable.
    refill = _rule(
        "Controller transfers one birth cost from its managed Base when its own treasury is short.",
        scopes=["base", "controller"],
        when=[
            "and",
            [">=", _v("credit", "base"), _v("spawn_cost")],
            ["<", _v("credit", "controller"), _v("spawn_cost")],
        ],
        effects=[
            [_v("credit", "base"), "-=", _v("spawn_cost")],
            [_v("credit", "controller"), "+=", _v("spawn_cost")],
        ],
    )
    charge = _rule(
        "Reserve one Creep's birth cost. The native Runtime creates the entity only after this succeeds.",
        scopes=["controller"],
        when=[
            "and",
            [">=", _v("credit", "controller"), _v("spawn_cost")],
            ["<", _v("creep_count", "controller"), _v("creep_limit")],
        ],
        effects=[
            [_v("credit", "controller"), "-=", _v("spawn_cost")],
            [_v("creep_count", "controller"), "+=", 1],
            [_v("burned"), "+=", _v("spawn_cost")],
            [_v("spawned_total"), "+=", 1],
        ],
    )
    assign = _rule(
        "Controller publishes a harvest task to an idle or blocked Creep it manages.",
        scopes=["creep"],
        params=["node", "target_x", "target_y"],
        when=[
            "or",
            ["==", _v("state", "creep"), 0],
            ["==", _v("state", "creep"), 5],
        ],
        effects=[
            [_v("state", "creep"), "=", 1],
            [_v("target_node", "creep"), "=", "node"],
            [_v("target_x", "creep"), "=", "target_x"],
            [_v("target_y", "creep"), "=", "target_y"],
        ],
    )
    begin_harvest = _rule(
        "A travelling Creep starts harvesting when it stands on a stocked Resource Node.",
        scopes=["node", "creep"],
        when=[
            "and",
            ["==", _v("state", "creep"), 1],
            ["==", _v("x", "creep"), _v("x", "node")],
            ["==", _v("y", "creep"), _v("y", "node")],
            [">=", _v("credit", "node"), _v("harvest_rate")],
        ],
        effects=[[_v("state", "creep"), "=", 2]],
    )
    harvest = _rule(
        "Sweep one harvest batch from the Node into the Creep, recording production.",
        scopes=["node", "creep"],
        when=[
            "and",
            ["==", _v("state", "creep"), 2],
            ["==", _v("x", "creep"), _v("x", "node")],
            ["==", _v("y", "creep"), _v("y", "node")],
            [">=", _v("credit", "node"), _v("harvest_rate")],
            ["<=", ["+", _v("inventory", "creep"), _v("harvest_rate")], _v("capacity", "creep")],
        ],
        effects=[
            [_v("credit", "node"), "-=", _v("harvest_rate")],
            [_v("inventory", "creep"), "+=", _v("harvest_rate")],
            [_v("harvested_total"), "+=", _v("harvest_rate")],
        ],
    )
    finish_harvest = _rule(
        "A full Creep, or one whose Node cannot supply another batch, returns to its Base.",
        scopes=["node", "base", "creep"],
        when=[
            "and",
            ["==", _v("state", "creep"), 2],
            [
                "or",
                [">", ["+", _v("inventory", "creep"), _v("harvest_rate")], _v("capacity", "creep")],
                ["<", _v("credit", "node"), _v("harvest_rate")],
            ],
        ],
        effects=[
            [_v("state", "creep"), "=", 3],
            [_v("target_node", "creep"), "=", 0],
            [_v("target_x", "creep"), "=", _v("x", "base")],
            [_v("target_y", "creep"), "=", _v("y", "base")],
        ],
    )
    resource_lost = _rule(
        "Mark a Creep blocked when its assigned Node has no harvestable batch on arrival.",
        scopes=["node", "creep"],
        when=[
            "and",
            ["==", _v("state", "creep"), 1],
            ["==", _v("x", "creep"), _v("x", "node")],
            ["==", _v("y", "creep"), _v("y", "node")],
            ["<", _v("credit", "node"), _v("harvest_rate")],
        ],
        effects=[[_v("state", "creep"), "=", 5], [_v("target_node", "creep"), "=", 0]],
    )
    mark_blocked = _rule(
        "A traveller that loses its route becomes blocked; the Controller may assign a new task.",
        scopes=["creep"],
        when=["or", ["==", _v("state", "creep"), 1], ["==", _v("state", "creep"), 3]],
        effects=[[_v("state", "creep"), "=", 5]],
    )
    begin_delivery = _rule(
        "A returning Creep enters its delivering state on reaching Base.",
        scopes=["base", "creep"],
        when=[
            "and",
            ["==", _v("state", "creep"), 3],
            ["==", _v("x", "creep"), _v("x", "base")],
            ["==", _v("y", "creep"), _v("y", "base")],
        ],
        effects=[[_v("state", "creep"), "=", 4]],
    )
    deposit = _rule(
        "Deposit the complete cargo into Base, record delivery and return Creep to idle.",
        scopes=["base", "creep"],
        when=["and", ["==", _v("state", "creep"), 4], [">", _v("inventory", "creep"), 0]],
        effects=[
            [_v("credit", "base"), "+=", _v("inventory", "creep")],
            [_v("delivered_total"), "+=", _v("inventory", "creep")],
            [_v("inventory", "creep"), "-=", _v("inventory", "creep")],
            [_v("state", "creep"), "=", 0],
            [_v("target_node", "creep"), "=", 0],
        ],
    )
    clear_empty = _rule(
        "An empty returning Creep completes delivery without inventing Credit.",
        scopes=["creep"],
        when=["and", ["==", _v("state", "creep"), 4], ["==", _v("inventory", "creep"), 0]],
        effects=[[_v("state", "creep"), "=", 0], [_v("target_node", "creep"), "=", 0]],
    )

    rules = [
        refill,
        charge,
        assign,
        begin_harvest,
        harvest,
        finish_harvest,
        resource_lost,
        mark_blocked,
        begin_delivery,
        deposit,
        clear_empty,
    ]
    rule_map = {name: rule for name, rule in zip(
        [
            "refill_treasury",
            "charge_spawn",
            "assign_harvest_task",
            "begin_harvest",
            "harvest_once",
            "finish_harvest",
            "resource_unavailable",
            "mark_blocked",
            "begin_delivery",
            "deposit_credit",
            "finish_empty_delivery",
        ],
        rules,
        strict=True,
    )}

    return {
        "format": "ordiva.world-template",
        "version": 1,
        "id": TEMPLATE_ID,
        "name": "Credit Colony",
        "description": (
            "A 16x16 Credit gathering loop. A Controller funds and births Creeps from its "
            "treasury; Creeps walk to Resource Nodes, harvest, return to Base and deposit."
        ),
        "defaults": {"ticks": 1},
        "entity_types": {
            "colony": {
                "tier": 100,
                "description": "Root and policy constants of one colony.",
                "vars": {
                    "map_width": _var("int", 16, "Map width", minimum=4, maximum=64),
                    "map_height": _var("int", 16, "Map height", minimum=4, maximum=64),
                    "spawn_cost": _var("int", 8, "Credit destroyed to birth one Creep", minimum=1, maximum=1000),
                    "harvest_rate": _var("int", 1, "Credit swept per harvest tick", minimum=1, maximum=100),
                    "creep_limit": _var("int", 4, "Maximum Creeps per Controller", minimum=1, maximum=32),
                    "burned": _var("int", 0, "Cumulative Credit consumed by births", minimum=0),
                    "spawned_total": _var("int", 0, "Creeps ever produced", minimum=0),
                    "harvested_total": _var("int", 0, "Credit harvested from Nodes", minimum=0),
                    "delivered_total": _var("int", 0, "Credit delivered to Base", minimum=0),
                },
                "rules": rule_map,
            },
            "controller": {
                "tier": 40,
                "description": "Persistent colony mind with a treasury and birth quota.",
                "vars": {
                    "credit": _var("int", 24, "Treasury available for births", minimum=0, maximum=1_000_000_000),
                    "creep_count": _var("int", 0, "Number of living managed Creeps", minimum=0, maximum=10_000),
                },
            },
            "base": {
                "tier": 10,
                "description": "Delivery sink and savings account managed by a Controller.",
                "vars": {
                    "x": _var("int", 0, "Column", minimum=0, maximum=63),
                    "y": _var("int", 0, "Row", minimum=0, maximum=63),
                    "credit": _var("int", 0, "Delivered Credit held at Base", minimum=0, maximum=1_000_000_000),
                },
            },
            "resource": {
                "tier": 10,
                "description": "Finite natural Credit deposit.",
                "vars": {
                    "ordinal": _var("int", 0, "Controller task slot", minimum=0, maximum=63),
                    "x": _var("int", 0, "Column", minimum=0, maximum=63),
                    "y": _var("int", 0, "Row", minimum=0, maximum=63),
                    "credit": _var("int", 0, "Unharvested Credit", minimum=0, maximum=1_000_000),
                },
            },
            "creep": {
                "tier": 20,
                "description": "Mobile worker with cargo and an explicit task state.",
                "vars": {
                    "x": _var("int", 0, "Column", minimum=0, maximum=63),
                    "y": _var("int", 0, "Row", minimum=0, maximum=63),
                    "state": _var("int", 0, "0 idle, 1 to_node, 2 harvesting, 3 returning, 4 delivering, 5 blocked", minimum=0, maximum=5),
                    "inventory": _var("int", 0, "Carried Credit", minimum=0, maximum=100),
                    "capacity": _var("int", 6, "Cargo capacity", minimum=1, maximum=100),
                    "target_node": _var("int", 0, "Assigned resource ordinal, 0 for none", minimum=0, maximum=63),
                    "target_x": _var("int", 0, "Next target column", minimum=0, maximum=63),
                    "target_y": _var("int", 0, "Next target row", minimum=0, maximum=63),
                    "creation_tick": _var("int", 0, "Birth Tick", minimum=0),
                },
            },
        },
        "root": {
            "type": "colony",
            "controller": "controller",
            "children": [
                {"type": "base", "name": "base", "controller": "controller"},
                {"type": "resource", "name": "node-1", "controller": "controller"},
                {"type": "resource", "name": "node-2", "controller": "controller"},
                {"type": "resource", "name": "node-3", "controller": "controller"},
                {"type": "resource", "name": "node-4", "controller": "controller"},
            ],
        },
    }


def colony_template() -> Template:
    return template_from_dict(deepcopy(colony_template_dict()))


__all__ = ["TEMPLATE_ID", "colony_template", "colony_template_dict"]
