"""Tick driver and trusted host boundary for the Credit Colony world.

The template interpreter already knows how to evaluate and commit one rule.
This module supplies only what that interpreter deliberately does not:
entities/positions, a fixed scheduler, movement, and authenticated Controller
commands.  Economic decisions and every balance-changing write live in
``sim/template.py`` and are executed by ``WorldRuntime.invoke``.
"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any
import re
import uuid

from ..core.errors import OrdError, WorldDataError
from ..core.world import (
    EntityData,
    WorldData,
    WorldRuntime,
    initialize_world,
    load_world_data,
    save_world_data,
)
from .template import TEMPLATE_ID, colony_template

COLONY_TEMPLATE_ID = TEMPLATE_ID
BASE_COORD = (8, 8)
RESOURCE_POSITIONS = ((3, 3), (12, 3), (12, 12), (3, 12))
RESOURCE_STOCKS = (30, 24, 18, 30)
STATE_LABELS = {
    0: "idle",
    1: "moving_to_resource",
    2: "harvesting",
    3: "returning",
    4: "delivering",
    5: "blocked",
}
_ID_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "https://ordiva.local/worlds/credit-colony")
_CREEP_NAME = re.compile(r"^creep-(\d+)$")
_MAX_EVENT_HISTORY = 1000


class SimulationError(OrdError):
    """Invalid host operation, inconsistent data, or failed transaction."""


def _creep_id(world_name: str, ordinal: int) -> str:
    return str(uuid.uuid5(_ID_NAMESPACE, f"{world_name}/creep/{ordinal}"))


def create_colony(name: str = "Credit Colony") -> "ColonyRuntime":
    """Materialize a fresh 16x16 world with one Controller and four Nodes."""

    template = colony_template()
    counter = 0

    def layout_id() -> str:
        nonlocal counter
        counter += 1
        return str(uuid.uuid5(_ID_NAMESPACE, f"{name}/layout/{counter}"))

    try:
        data = initialize_world(template, name=name, id_factory=layout_id)
        entities = data.entities.values()
        controller = next(e for e in entities if e.type == "controller")
        base = next(e for e in entities if e.type == "base")
        resources = sorted((e for e in entities if e.type == "resource"), key=lambda e: e.name)
        if len(resources) != len(RESOURCE_POSITIONS):
            raise SimulationError("the colony template must materialize four Resource Nodes")
        base.vars.update(x=BASE_COORD[0], y=BASE_COORD[1])
        for index, (node, position, stock) in enumerate(
            zip(resources, RESOURCE_POSITIONS, RESOURCE_STOCKS, strict=True), start=1
        ):
            node.vars.update(ordinal=index, x=position[0], y=position[1], credit=stock)
        return ColonyRuntime(WorldRuntime(template, data, extension_types=("creep",)))
    except SimulationError:
        raise
    except OrdError as exc:
        raise SimulationError(f"could not initialize colony: {exc}") from exc


def load_colony(path: str | Path) -> "ColonyRuntime":
    """Restore a saved world from World Data alone and resume its clock."""

    template = colony_template()
    try:
        data = load_world_data(path)
        return ColonyRuntime(WorldRuntime(template, data, extension_types=("creep",)))
    except SimulationError:
        raise
    except (OrdError, OSError) as exc:
        raise SimulationError(f"could not load colony from {path}: {exc}") from exc


class ColonyRuntime:
    """One live colony; all public time advancement goes through ``advance``.

    The wrapped :class:`WorldRuntime` is deliberately private.  Callers do not
    pass a tier or an arbitrary rule name.  Controller commands are checked
    against the live entity's type and ownership before the interpreter runs.
    """

    def __init__(self, engine: WorldRuntime) -> None:
        if not isinstance(engine, WorldRuntime):
            raise SimulationError("ColonyRuntime needs a WorldRuntime")
        self._engine = engine
        self._events: list[dict[str, Any]] = []
        self._validate_state()

    # ----------------------------------------------------------- read boundary

    @property
    def data(self) -> WorldData:
        return self._engine.data

    @property
    def tick(self) -> int:
        return self.data.tick

    @property
    def name(self) -> str:
        return self.data.name

    @property
    def last_error(self) -> str | None:
        return self._engine.last_error

    @property
    def trace(self) -> list[dict[str, Any]]:
        """The interpreter's audit trail; kept in memory and not saved with the world."""

        return self._engine.trace

    def events(self, limit: int = 100) -> list[dict[str, Any]]:
        """Most recent first; always a copy the GUI cannot mutate."""

        if type(limit) is not int or limit < 0:
            raise ValueError("limit must be a non-negative integer")
        return deepcopy(list(reversed(self._events[-limit:]))) if limit else []

    def _entities(self, type_name: str) -> list[EntityData]:
        return sorted(
            (e for e in self.data.entities.values() if e.type == type_name),
            key=lambda e: e.name,
        )

    @property
    def controller(self) -> EntityData:
        return self._entities("controller")[0]

    @property
    def base(self) -> EntityData:
        return self._entities("base")[0]

    @property
    def creeps(self) -> list[EntityData]:
        return self._entities("creep")

    @property
    def resources(self) -> list[EntityData]:
        return sorted(self._entities("resource"), key=lambda e: e.vars["ordinal"])

    def _node(self, ordinal: int) -> EntityData | None:
        return next((node for node in self.resources if node.vars["ordinal"] == ordinal), None)

    def _validate_state(self) -> None:
        """Reject save files that break the controller/ownership invariants."""

        try:
            controllers = self._entities("controller")
            bases = self._entities("base")
            resources = self._entities("resource")
            creeps = self._entities("creep")
            if len(controllers) != 1 or len(bases) != 1:
                raise SimulationError("a colony needs exactly one Controller and one Base")
            controller, base = controllers[0], bases[0]
            managed = [base, *resources, *creeps]
            if any(entity.controller_id != controller.id for entity in managed):
                raise SimulationError("every Base, Resource Node and Creep must belong to the Controller")
            if base.vars["x"] != BASE_COORD[0] or base.vars["y"] != BASE_COORD[1]:
                raise SimulationError("Base position does not match the built-in map")
            if len(resources) != len(RESOURCE_POSITIONS):
                raise SimulationError("the colony must have exactly four Resource Nodes")
            if sorted(node.vars["ordinal"] for node in resources) != [1, 2, 3, 4]:
                raise SimulationError("Resource Node ordinals must be exactly 1, 2, 3, 4")
            for node, position in zip(self.resources, RESOURCE_POSITIONS, strict=True):
                if (node.vars["x"], node.vars["y"]) != position:
                    raise SimulationError(f"{node.name} has an invalid map position")
            if controller.vars["creep_count"] != len(creeps):
                raise SimulationError("Controller.creep_count does not match living Creeps")
            limit = self._root.vars["creep_limit"]
            if len(creeps) > limit:
                raise SimulationError("living Creeps exceed creep_limit")
            capacity_default = self._engine.template.entity_types["creep"].vars["capacity"].initial
            seen_ordinals: set[int] = set()
            for creep in creeps:
                match = _CREEP_NAME.fullmatch(creep.name)
                if match is None:
                    raise SimulationError(f"unexpected Creep name {creep.name!r}")
                ordinal = int(match.group(1))
                if ordinal < 1 or ordinal in seen_ordinals:
                    raise SimulationError(f"invalid or duplicate Creep ordinal {ordinal}")
                seen_ordinals.add(ordinal)
                if creep.id != _creep_id(self.name, ordinal):
                    raise SimulationError(f"{creep.name} does not have its deterministic UUID")
                v = creep.vars
                if v["inventory"] > v["capacity"] or v["capacity"] != capacity_default:
                    raise SimulationError(f"{creep.name} has an invalid inventory/capacity")
                state = v["state"]
                if state not in STATE_LABELS:
                    raise SimulationError(f"{creep.name} has an unknown state")
                if not (0 <= v["x"] < self._root.vars["map_width"] and 0 <= v["y"] < self._root.vars["map_height"]):
                    raise SimulationError(f"{creep.name} is outside the map")
                node = self._node(v["target_node"]) if v["target_node"] else None
                if v["target_node"] and node is None:
                    raise SimulationError(f"{creep.name} refers to a missing Resource Node")
                if state in (1, 2):
                    if node is None or (v["target_x"], v["target_y"]) != (node.vars["x"], node.vars["y"]):
                        raise SimulationError(f"{creep.name} has an inconsistent resource target")
                if state in (3, 4):
                    if (v["target_x"], v["target_y"]) != (base.vars["x"], base.vars["y"]):
                        raise SimulationError(f"{creep.name} has an inconsistent Base target")
                if state == 4 and (v["x"], v["y"]) != (base.vars["x"], base.vars["y"]):
                    raise SimulationError(f"{creep.name} must stand on Base while delivering")
                if v["creation_tick"] > self.tick:
                    raise SimulationError(f"{creep.name} was created after the current Tick")
        except SimulationError:
            raise
        except Exception as exc:
            raise SimulationError(f"inconsistent world data: {exc}") from exc

    # --------------------------------------------------------- trusted commands

    @property
    def _root(self) -> EntityData:
        return self.data.entities[self.data.root_id]

    def _managed_base(self, controller: EntityData) -> EntityData:
        if controller.type != "controller":
            raise SimulationError(
                f"authorization denied: {controller.type} {controller.name} cannot act as a Controller"
            )
        base = self.base
        if base.controller_id != controller.id:
            raise SimulationError("Controller does not manage this Base")
        return base

    def _managed_creep(self, controller: EntityData, creep_id: str) -> EntityData:
        creep = self.data.entities.get(creep_id)
        if (
            controller.type != "controller"
            or creep is None
            or creep.type != "creep"
            or creep.controller_id != controller.id
        ):
            raise SimulationError("authorization denied: Controller may only command its own Creeps")
        return creep

    def _event(self, events: list[dict[str, Any]], kind: str, text: str, **fields: Any) -> None:
        events.append({"tick": self.tick, "kind": kind, "text": text, **fields})

    def _free_birth_position(self) -> tuple[int, int] | None:
        """Deterministic spiral around Base, excluding tiles occupied by a Creep."""

        width, height = self._root.vars["map_width"], self._root.vars["map_height"]
        occupied = {(c.vars["x"], c.vars["y"]) for c in self.creeps}
        bx, by = self.base.vars["x"], self.base.vars["y"]
        for radius in range(1, max(width, height) + 1):
            ring: list[tuple[int, int]] = []
            for dx in range(-radius, radius + 1):
                for dy in range(-radius, radius + 1):
                    if max(abs(dx), abs(dy)) == radius:
                        ring.append((dx, dy))
            # Top, right, bottom, left; clockwise within each side.
            ring.sort(key=lambda d: (max(abs(d[0]), abs(d[1])) - 1, _ring_key(d[0], d[1])))
            for dx, dy in ring:
                candidate = (bx + dx, by + dy)
                if 0 <= candidate[0] < width and 0 <= candidate[1] < height and candidate not in occupied:
                    return candidate
        return None

    def request_spawn(self, actor_id: str) -> bool:
        """Ask a Controller entity to save up and pay for a birth (host API).

        This is the only public command that takes an actor id.  It does not
        accept a tier.  A Creep or a random id is rejected before any rule is
        offered the command.  During normal play the scheduler calls the same
        guarded operation with the Controller bound to this world.
        """

        actor = self.data.entities.get(actor_id)
        if actor is None:
            raise SimulationError(f"authorization denied: unknown actor {actor_id!r}")
        self._managed_base(actor)
        snapshot = self.data.copy()
        trace_length = len(self.trace)
        events: list[dict[str, Any]] = []
        try:
            outcome = self._try_spawn(actor, events)
        except Exception as exc:
            self._rollback(snapshot, trace_length)
            raise SimulationError(f"spawn command failed and was rolled back: {exc}") from exc
        if outcome:
            self._remember(events)
        return outcome

    def _try_spawn(self, controller: EntityData, events: list[dict[str, Any]]) -> bool:
        base = self._managed_base(controller)
        cost = self._root.vars["spawn_cost"]
        snapshot = self.data.copy()
        trace_length = len(self.trace)
        # Keep command events private until the whole birth commits.  A refused
        # command may have refilled the treasury first; that funding must not
        # leak into the caller's Tick feed after the rollback.
        pending_events: list[dict[str, Any]] = []

        def reject(reason: str) -> bool:
            # Refilling is part of the birth command.  If the command cannot
            # complete, the treasury transfer must not survive on its own.
            self._rollback(snapshot, trace_length)
            self._engine.last_error = reason
            return False

        try:
            if controller.vars["creep_count"] >= self._root.vars["creep_limit"]:
                return reject("creep limit reached")
            if self._engine.invoke(
                "refill_treasury",
                actor_id=controller.id,
                target_id=controller.id,
                scopes={"base": base.id, "controller": controller.id},
            ):
                self._event(
                    pending_events,
                    "funding",
                    f"Base funded Controller treasury  +{cost}",
                    controller_id=controller.id,
                    base_id=base.id,
                    amount=cost,
                )
            # A full ring is not an economic failure: refuse before charging.
            destination = self._free_birth_position()
            if destination is None:
                return reject("no free birth tile")
            charged = self._engine.invoke(
                "charge_spawn",
                actor_id=controller.id,
                target_id=controller.id,
                scopes={"controller": controller.id},
            )
            if not charged:
                return reject(self._engine.last_error or "spawn charge was not paid")
            creep = self._create_creep(controller, destination)
        except Exception:
            # The charge and the native insertion form one transaction too.
            self._rollback(snapshot, trace_length)
            raise
        self._event(
            pending_events,
            "spawn",
            f"{creep.name} produced at ({destination[0]}, {destination[1]})  −{cost} Credit",
            entity_id=creep.id,
            x=destination[0],
            y=destination[1],
            cost=cost,
        )
        events.extend(pending_events)
        return True

    def _create_creep(self, controller: EntityData, position: tuple[int, int]) -> EntityData:
        ordinal = max(
            (int(_CREEP_NAME.fullmatch(c.name).group(1)) for c in self.creeps), default=0
        ) + 1
        creep_id = _creep_id(self.name, ordinal)
        if creep_id in self.data.entities:
            raise SimulationError("deterministic Creep UUID collision")
        template_vars = self._engine.template.entity_types["creep"].vars
        variables = {key: spec.initial for key, spec in template_vars.items()}
        variables.update(x=position[0], y=position[1], creation_tick=self.tick)
        creep = EntityData(
            id=creep_id,
            name=f"creep-{ordinal:03d}",
            type="creep",
            vars=variables,
            parent_id=self.data.root_id,
            controller_id=controller.id,
        )
        self.data.entities[creep.id] = creep
        return creep

    def _advance_task(self, controller: EntityData, creep: EntityData, nodes: list[EntityData], events: list[dict[str, Any]]) -> None:
        self._managed_creep(controller, creep.id)
        # Host strategy: most-stocked managed Node, lower ordinal on ties.
        # The DSL rule decides eligibility and all state/task writes.
        node = min(nodes, key=lambda n: (-n.vars["credit"], n.vars["ordinal"]))
        ok = self._engine.invoke(
            "assign_harvest_task",
            actor_id=controller.id,
            target_id=creep.id,
            params={
                "node": node.vars["ordinal"],
                "target_x": node.vars["x"],
                "target_y": node.vars["y"],
            },
            scopes={"creep": creep.id},
        )
        if ok:
            self._event(
                events,
                "assign",
                f"Controller assigned {creep.name}  → {node.name} ({node.vars['x']}, {node.vars['y']})",
                entity_id=creep.id,
                controller_id=controller.id,
                node_id=node.id,
            )

    # ------------------------------------------------------------- fixed clock

    def _phase_controller(self, events: list[dict[str, Any]]) -> None:
        for controller in self._entities("controller"):
            self._try_spawn(controller, events)

    def _phase_assign(self, events: list[dict[str, Any]]) -> None:
        for controller in self._entities("controller"):
            nodes = [
                node
                for node in self.resources
                if node.controller_id == controller.id
                and node.vars["credit"] >= self._root.vars["harvest_rate"]
            ]
            if not nodes:
                continue
            for creep in self.creeps:
                if creep.controller_id == controller.id and creep.vars["state"] in (0, 5):
                    self._advance_task(controller, creep, nodes, events)

    def _phase_move(self, events: list[dict[str, Any]]) -> None:
        width, height = self._root.vars["map_width"], self._root.vars["map_height"]
        for creep in self.creeps:
            v = creep.vars
            if v["state"] not in (1, 3):
                continue
            tx, ty = v["target_x"], v["target_y"]
            x, y = v["x"], v["y"]
            actor_target = {"actor_id": creep.id, "target_id": creep.id}
            if not (0 <= tx < width and 0 <= ty < height):
                if self._engine.invoke("mark_blocked", **actor_target, scopes={"creep": creep.id}):
                    self._event(events, "blocked", f"{creep.name} lost its route: target is outside the map", entity_id=creep.id)
                continue
            dx, dy = tx - x, ty - y
            if dx == 0 and dy == 0:
                continue
            if dx != 0 and (dy == 0 or abs(dx) >= abs(dy)):
                nx, ny = x + (1 if dx > 0 else -1), y
            else:
                nx, ny = x, y + (1 if dy > 0 else -1)
            if not (0 <= nx < width and 0 <= ny < height):
                if self._engine.invoke("mark_blocked", **actor_target, scopes={"creep": creep.id}):
                    self._event(events, "blocked", f"{creep.name} lost its route at the map edge", entity_id=creep.id)
                continue
            v["x"], v["y"] = nx, ny
            self._event(
                events,
                "move",
                f"{creep.name} moved ({x}, {y}) → ({nx}, {ny})",
                entity_id=creep.id,
                from_xy=[x, y],
                to_xy=[nx, ny],
                state=STATE_LABELS[v["state"]],
            )

    def _phase_work(self, events: list[dict[str, Any]]) -> None:
        base = self.base
        rate = self._root.vars["harvest_rate"]
        for creep in self.creeps:
            v = creep.vars
            actor_target = {"actor_id": creep.id, "target_id": creep.id}
            state = v["state"]
            node = self._node(v["target_node"]) if v["target_node"] else None
            if state == 1 and node is not None:
                if (v["x"], v["y"]) == (node.vars["x"], node.vars["y"]):
                    if self._engine.invoke("begin_harvest", **actor_target, scopes={"node": node.id, "creep": creep.id}):
                        self._event(events, "harvest_begin", f"{creep.name} reached {node.name} and began harvesting", entity_id=creep.id, node_id=node.id)
                    elif self._engine.invoke("resource_unavailable", **actor_target, scopes={"node": node.id, "creep": creep.id}):
                        self._event(events, "blocked", f"{creep.name} reached {node.name}, but it is exhausted", entity_id=creep.id, node_id=node.id)
            state = v["state"]
            if state == 2 and node is not None and (v["x"], v["y"]) == (node.vars["x"], node.vars["y"]):
                before_inv, before_node = v["inventory"], node.vars["credit"]
                if self._engine.invoke("harvest_once", **actor_target, scopes={"node": node.id, "creep": creep.id}):
                    self._event(
                        events,
                        "harvest",
                        f"{creep.name} harvested {rate} from {node.name}  (Node {before_node} → {node.vars['credit']}, cargo {before_inv} → {v['inventory']})",
                        entity_id=creep.id,
                        node_id=node.id,
                        amount=rate,
                        inventory=v["inventory"],
                        node_credit=node.vars["credit"],
                    )
                if self._engine.invoke("finish_harvest", **actor_target, scopes={"node": node.id, "base": base.id, "creep": creep.id}):
                    reason = "cargo full" if v["inventory"] >= v["capacity"] else "Node depleted"
                    self._event(events, "return", f"{creep.name} finished harvesting ({reason}), returning to Base with {v['inventory']} Credit", entity_id=creep.id, amount=v["inventory"])
            state = v["state"]
            if state == 3 and (v["x"], v["y"]) == (base.vars["x"], base.vars["y"]):
                if self._engine.invoke("begin_delivery", **actor_target, scopes={"base": base.id, "creep": creep.id}):
                    self._event(events, "arrive", f"{creep.name} arrived at Base with {v['inventory']} Credit", entity_id=creep.id, amount=v["inventory"])
            state = v["state"]
            if state == 4:
                cargo = v["inventory"]
                before = base.vars["credit"]
                if self._engine.invoke("deposit_credit", **actor_target, scopes={"base": base.id, "creep": creep.id}):
                    self._event(
                        events,
                        "deliver",
                        f"{creep.name} delivered {cargo} Credit  (Base {before} → {base.vars['credit']}, cargo {cargo} → 0)",
                        entity_id=creep.id,
                        base_id=base.id,
                        amount=cargo,
                        base_credit=base.vars["credit"],
                    )
                elif self._engine.invoke("finish_empty_delivery", **actor_target, scopes={"creep": creep.id}):
                    self._event(events, "idle", f"{creep.name} returned empty to Base", entity_id=creep.id)

    def _step_once(self) -> None:
        snapshot = self.data.copy()
        trace_length = len(self.trace)
        events: list[dict[str, Any]] = []
        try:
            self._engine.last_error = None
            self._phase_controller(events)
            self._phase_assign(events)
            self._phase_move(events)
            self._phase_work(events)
            self.data.tick += 1
        except Exception as exc:
            self._rollback(snapshot, trace_length)
            raise SimulationError(f"Tick {snapshot.tick} failed and was rolled back: {exc}") from exc
        self._remember(events)

    def _remember(self, events: list[dict[str, Any]]) -> None:
        self._events.extend(events)
        if len(self._events) > _MAX_EVENT_HISTORY:
            del self._events[:-_MAX_EVENT_HISTORY]

    def _rollback(self, snapshot: WorldData, trace_length: int) -> None:
        # Mutate the existing objects so someone holding ``colony.data`` sees
        # the restored state as well.  Entity ids themselves are immutable.
        self.data.tick = snapshot.tick
        self.data.name = snapshot.name
        self.data.entities = snapshot.entities
        del self.trace[trace_length:]
        self._engine.last_error = None

    def advance(self, ticks: int = 1) -> int:
        """Execute ``ticks`` atomic simulation Steps and return the new Tick."""

        if type(ticks) is not int or ticks < 1:
            raise SimulationError("ticks must be a positive integer")
        for _ in range(ticks):
            self._step_once()
        return self.tick

    step = advance

    def save(self, path: str | Path) -> None:
        save_world_data(path, self.data)

    def snapshot(self) -> dict[str, Any]:
        """A detached read model for dashboards and tests."""

        controller, base, root = self.controller.vars, self.base.vars, self._root.vars
        resources = [
            {"id": n.id, "name": n.name, "x": n.vars["x"], "y": n.vars["y"], "credit": n.vars["credit"], "ordinal": n.vars["ordinal"]}
            for n in self.resources
        ]
        creeps = []
        for c in self.creeps:
            v = c.vars
            target = None
            if v["state"] in (1, 2) and v["target_node"]:
                target = {"kind": "resource", "node": v["target_node"], "x": v["target_x"], "y": v["target_y"]}
            elif v["state"] in (3, 4):
                target = {"kind": "base", "x": v["target_x"], "y": v["target_y"]}
            creeps.append(
                {
                    "id": c.id,
                    "name": c.name,
                    "type": "creep",
                    "controller_id": c.controller_id,
                    "x": v["x"],
                    "y": v["y"],
                    "state": v["state"],
                    "state_label": STATE_LABELS[v["state"]],
                    "inventory": v["inventory"],
                    "capacity": v["capacity"],
                    "creation_tick": v["creation_tick"],
                    "current_task": target,
                }
            )
        global_credit = sum(n["credit"] for n in resources) + sum(c["inventory"] for c in creeps)
        global_credit += base["credit"] + controller["credit"]
        return {
            "name": self.name,
            "tick": self.tick,
            "map_width": root["map_width"],
            "map_height": root["map_height"],
            "controller": {
                "id": self.controller.id,
                "name": "Controller",
                "type": "controller",
                "controller_id": self.controller.controller_id,
                "credit": controller["credit"],
                "creep_count": controller["creep_count"],
                "creep_limit": root["creep_limit"],
                "spawn_cost": root["spawn_cost"],
                "harvest_rate": root["harvest_rate"],
            },
            "base": {
                "id": self.base.id,
                "name": "Base",
                "type": "base",
                "controller_id": self.base.controller_id,
                "x": base["x"],
                "y": base["y"],
                "credit": base["credit"],
            },
            "resources": resources,
            "creeps": creeps,
            "economy": {
                "global_credit": global_credit,
                "issued_credit": global_credit + root["burned"],
                "burned": root["burned"],
                "spawned_total": root["spawned_total"],
                "harvested_total": root["harvested_total"],
                "delivered_total": root["delivered_total"],
            },
        }


def _ring_key(dx: int, dy: int) -> tuple[int, int]:
    """Clockwise from top-centre: top row, right column, bottom, left."""

    r = max(abs(dx), abs(dy))
    if dy == -r:
        return (0, dx)
    if dx == r:
        return (1, dy)
    if dy == r:
        return (2, -dx)
    return (3, -dy)


__all__ = [
    "BASE_COORD",
    "COLONY_TEMPLATE_ID",
    "ColonyRuntime",
    "RESOURCE_POSITIONS",
    "RESOURCE_STOCKS",
    "STATE_LABELS",
    "SimulationError",
    "create_colony",
    "load_colony",
]
