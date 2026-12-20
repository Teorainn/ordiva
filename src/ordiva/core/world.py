"""Template-driven world state, persistence, and on-demand rule calls.

The JSON template owns *prototypes*: entity types, initial variable values,
rule programs and the layout blueprint.  ``WorldData`` owns *this game's*
state: concrete entity ids, controller bindings, the materialized layout and
current variable values.  ``WorldRuntime`` never writes a template file.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from copy import deepcopy
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import tempfile
from typing import Any
import uuid

from .errors import RuleCallError, TemplateError, WorldDataError
from .template import (
    Arithmetic,
    Boolean,
    Comparison,
    Effect,
    EntityType,
    Expr,
    LayoutNode,
    Literal,
    ParamRef,
    RuleSpec,
    Template,
    VarRef,
    VariableSpec,
    load_template_file,
    template_from_dict,
)


DATA_FORMAT = "ordiva.world-data"
DATA_VERSION = 1
MAX_CALL_DEPTH = 64


@dataclass
class EntityData:
    id: str
    name: str
    type: str
    vars: dict[str, int | bool]
    parent_id: str | None = None
    controller_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "type": self.type,
            "parent_id": self.parent_id,
            "controller_id": self.controller_id,
            "vars": dict(self.vars),
        }


@dataclass
class WorldData:
    template_id: str
    template_digest: str
    name: str
    tick: int
    root_id: str
    entities: dict[str, EntityData] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "format": DATA_FORMAT,
            "version": DATA_VERSION,
            "template_id": self.template_id,
            "template_digest": self.template_digest,
            "name": self.name,
            "tick": self.tick,
            "root_id": self.root_id,
            "entities": [entity.to_dict() for entity in self.entities.values()],
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2) + "\n"

    def copy(self) -> WorldData:
        return WorldData.from_dict(deepcopy(self.to_dict()))

    @classmethod
    def from_dict(cls, raw: Any) -> WorldData:
        if not isinstance(raw, dict):
            raise WorldDataError("world data must be a JSON object")
        allowed_top = {
            "format",
            "version",
            "template_id",
            "template_digest",
            "name",
            "tick",
            "root_id",
            "entities",
        }
        missing = sorted(allowed_top - raw.keys())
        if missing:
            raise WorldDataError(f"world data is missing field(s): {', '.join(missing)}")
        extra = sorted(raw.keys() - allowed_top)
        if extra:
            raise WorldDataError(f"world data has unknown field(s): {', '.join(extra)}")
        if raw["format"] != DATA_FORMAT:
            raise WorldDataError(f"world data format must be {DATA_FORMAT!r}")
        if type(raw["version"]) is not int or raw["version"] != DATA_VERSION:
            raise WorldDataError(f"world data version must be {DATA_VERSION}")
        for key in ("template_id", "template_digest", "name", "root_id"):
            if not isinstance(raw[key], str) or not raw[key]:
                raise WorldDataError(f"world data {key} must be a non-empty string")
        if type(raw["tick"]) is not int or raw["tick"] < 0:
            raise WorldDataError("world data tick must be a non-negative integer")
        raw_entities = raw["entities"]
        if not isinstance(raw_entities, list) or not raw_entities:
            raise WorldDataError("world data entities must be a non-empty array")
        entities: dict[str, EntityData] = {}
        allowed_entity = {"id", "name", "type", "parent_id", "controller_id", "vars"}
        for index, row in enumerate(raw_entities):
            where = f"world data entities[{index}]"
            if not isinstance(row, dict):
                raise WorldDataError(f"{where} must be an object")
            missing = sorted(allowed_entity - row.keys())
            if missing:
                raise WorldDataError(f"{where} is missing field(s): {', '.join(missing)}")
            extra = sorted(row.keys() - allowed_entity)
            if extra:
                raise WorldDataError(f"{where} has unknown field(s): {', '.join(extra)}")
            for key in ("id", "name", "type"):
                if not isinstance(row[key], str) or not row[key]:
                    raise WorldDataError(f"{where}.{key} must be a non-empty string")
            for key in ("parent_id", "controller_id"):
                if row[key] is not None and (not isinstance(row[key], str) or not row[key]):
                    raise WorldDataError(f"{where}.{key} must be a non-empty string or null")
            variables = row["vars"]
            if not isinstance(variables, dict):
                raise WorldDataError(f"{where}.vars must be an object")
            for var_name, value in variables.items():
                if type(value) not in {int, bool}:
                    raise WorldDataError(f"{where}.vars.{var_name} must be an int or bool")
            entity_id = row["id"]
            if entity_id in entities:
                raise WorldDataError(f"duplicate entity id {entity_id!r}")
            entities[entity_id] = EntityData(
                id=entity_id,
                name=row["name"],
                type=row["type"],
                vars=dict(variables),
                parent_id=row["parent_id"],
                controller_id=row["controller_id"],
            )
        return cls(
            template_id=raw["template_id"],
            template_digest=raw["template_digest"],
            name=raw["name"],
            tick=raw["tick"],
            root_id=raw["root_id"],
            entities=entities,
        )


def load_world_data(path: str | Path) -> WorldData:
    data_path = Path(path)
    try:
        raw = json.loads(data_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise WorldDataError(f"{data_path}: invalid JSON: {exc}") from exc
    try:
        return WorldData.from_dict(raw)
    except WorldDataError as exc:
        raise WorldDataError(f"{data_path}: {exc}") from exc


def save_world_data(path: str | Path, data: WorldData) -> None:
    """Write atomically: a crash never leaves a half-written save in place."""

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = data.to_json()
    handle, temporary = tempfile.mkstemp(
        dir=str(target.parent), prefix=f".{target.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def initialize_world(
    template: Template,
    *,
    name: str,
    id_factory: Callable[[], str] | None = None,
) -> WorldData:
    """Materialize a template once, assigning a real persistent id to every node.

    The id factory is injectable so tests can use readable ids; normal code
    uses :func:`uuid.uuid4`.  Controller *type references* in the template
    become controller *entity ids* here.
    """

    if not isinstance(name, str) or not name.strip():
        raise WorldDataError("world name must be a non-empty string")
    next_id = id_factory or (lambda: str(uuid.uuid4()))
    entities: dict[str, EntityData] = {}
    controller_ids: dict[str, str] = {}

    def allocate(type_name: str, display_name: str, parent_id: str | None) -> EntityData:
        entity_id = next_id()
        if not isinstance(entity_id, str) or not entity_id:
            raise WorldDataError("id factory must return a non-empty string")
        if entity_id in entities:
            raise WorldDataError(f"id factory returned duplicate id {entity_id!r}")
        definition = template.entity_types[type_name]
        variables = {var_name: var.initial for var_name, var in definition.vars.items()}
        entity = EntityData(
            id=entity_id,
            name=display_name,
            type=type_name,
            vars=variables,
            parent_id=parent_id,
        )
        entities[entity_id] = entity
        return entity

    def ensure_controller(type_name: str) -> str:
        if type_name not in controller_ids:
            controller = allocate(type_name, f"controller:{type_name}", None)
            controller_ids[type_name] = controller.id
        return controller_ids[type_name]

    def visit(node: LayoutNode, path: str, parent_id: str | None, index: int) -> EntityData:
        display = node.name if node.name is not None else f"{node.type}_{index}"
        entity = allocate(node.type, f"{path}/{display}" if path else display, parent_id)
        if node.controller is not None:
            entity.controller_id = ensure_controller(node.controller)
        if node.lattice is not None:
            rows, columns = node.lattice
            for row in range(rows):
                for column in range(columns):
                    cell = LayoutNode(
                        type=node.type,
                        meta={"row": row, "column": column},
                    )
                    visit(cell, entity.name, entity.id, row * columns + column)
        for child_index, child in enumerate(node.children):
            visit(child, entity.name, entity.id, child_index)
        return entity

    root = visit(template.root, "", None, 0)
    return WorldData(
        template_id=template.id,
        template_digest=template.digest,
        name=name,
        tick=0,
        root_id=root.id,
        entities=entities,
    )


class _Rollback(Exception):
    """A normal rule rejection (not an invalid invocation)."""


class WorldRuntime:
    """A materialized world plus an atomic, on-demand interpreter for its rules."""

    def __init__(
        self,
        template: Template,
        data: WorldData,
        *,
        extension_types: Collection[str] = (),
    ) -> None:
        self.template = template
        self.data = data
        self.last_error: str | None = None
        self.trace: list[dict[str, Any]] = []
        # Ordinary worlds contain exactly the layout materialized from their
        # template.  A simulation may declare a small, explicit set of native
        # entity types that its own scheduler creates later (for example a
        # Creep).  Those are the only records allowed outside the blueprint.
        if isinstance(extension_types, (str, bytes)):
            raise WorldDataError("extension_types must be a collection of type names")
        self.extension_types = frozenset(extension_types)
        for type_name in sorted(self.extension_types):
            if not isinstance(type_name, str) or type_name not in template.entity_types:
                raise WorldDataError(f"unknown extension entity type {type_name!r}")
        self._validate_bindings()

    # --------------------------------------------------------------- bindings

    def _static_blueprint(self) -> dict[str, tuple[str, str | None, str | None]]:
        """Describe every entity ``initialize_world`` creates, without ids.

        Keys are display names (unique in a valid world).  Values are
        ``(type, parent display name, controller type or None)``.  Controller
        entities are roots too; their entry has no controller.
        """

        expected: dict[str, tuple[str, str | None, str | None]] = {}

        def visit(node: LayoutNode, path: str, parent: str | None, index: int) -> None:
            display = node.name if node.name is not None else f"{node.type}_{index}"
            name = f"{path}/{display}" if path else display
            if node.controller is not None:
                expected[f"controller:{node.controller}"] = (
                    node.controller,
                    None,
                    None,
                )
            expected[name] = (node.type, parent, node.controller)
            if node.lattice is not None:
                rows, columns = node.lattice
                for row in range(rows):
                    for column in range(columns):
                        cell = LayoutNode(type=node.type)
                        visit(cell, name, name, row * columns + column)
            for child_index, child in enumerate(node.children):
                visit(child, name, name, child_index)

        visit(self.template.root, "", None, 0)
        return expected

    def _validate_bindings(self) -> None:
        data = self.data
        if data.template_id != self.template.id:
            raise WorldDataError(
                f"data belongs to template {data.template_id!r}, not {self.template.id!r}"
            )
        if data.template_digest != self.template.digest:
            raise WorldDataError(
                "data was initialized from a different revision of this template; "
                "start a new world with `world init` or restore the matching template"
            )
        if data.root_id not in data.entities:
            raise WorldDataError(f"root entity {data.root_id!r} does not exist")
        root = data.entities[data.root_id]
        blueprint = self._static_blueprint()
        static_types = {item[0] for item in blueprint.values()}
        controller_types = {
            controller_type
            for _, _, controller_type in blueprint.values()
            if controller_type is not None
        }
        if self.extension_types & static_types:
            raise WorldDataError(
                "extension types cannot also be materialized by the template layout"
            )
        root_node = self.template.root
        expected_root_name = (
            root_node.name if root_node.name is not None else f"{root_node.type}_0"
        )
        if (
            root.type != self.template.root.type
            or root.parent_id is not None
            or root.name != expected_root_name
        ):
            raise WorldDataError("root entity does not match the template root")
        names: set[str] = set()
        for entity in data.entities.values():
            if entity.type not in self.template.entity_types:
                raise WorldDataError(
                    f"entity {entity.id!r} has unknown type {entity.type!r}"
                )
            if entity.name in names:
                raise WorldDataError(f"duplicate entity name {entity.name!r}")
            names.add(entity.name)
            if entity.parent_id is not None:
                if entity.parent_id not in data.entities:
                    raise WorldDataError(
                        f"entity {entity.id!r} refers to missing parent {entity.parent_id!r}"
                    )
            if entity.controller_id is not None:
                if entity.controller_id not in data.entities:
                    raise WorldDataError(
                        f"entity {entity.id!r} refers to missing controller "
                        f"{entity.controller_id!r}"
                    )
                if entity.controller_id == entity.id:
                    raise WorldDataError(f"entity {entity.id!r} cannot control itself")
            self._validate_vars(entity)

        # The serialized parent/controller ids must still describe the same
        # forest the template would materialize.  Missing or extra blueprint
        # entities are corruption, not harmless spare rows.
        by_name = {entity.name: entity for entity in data.entities.values()}
        for name, (type_name, parent_name, controller_type) in blueprint.items():
            entity = by_name.get(name)
            if entity is None:
                raise WorldDataError(
                    f"template layout entity {name!r} ({type_name}) is missing"
                )
            if entity.type != type_name:
                raise WorldDataError(
                    f"template layout entity {name!r} must have type {type_name!r}"
                )
            actual_parent = (
                None if entity.parent_id is None else data.entities[entity.parent_id].name
            )
            if actual_parent != parent_name:
                raise WorldDataError(
                    f"template layout entity {name!r} has the wrong parent"
                )
            expected_controller_name = (
                None if controller_type is None else f"controller:{controller_type}"
            )
            actual_controller = (
                None
                if entity.controller_id is None
                else data.entities[entity.controller_id].name
            )
            if actual_controller != expected_controller_name:
                raise WorldDataError(
                    f"template layout entity {name!r} has the wrong controller"
                )

        for entity in data.entities.values():
            if entity.name in blueprint:
                continue
            if entity.type not in self.extension_types:
                raise WorldDataError(
                    f"entity {entity.id!r} ({entity.name!r}) is not present in the "
                    "template layout and its type is not a declared extension"
                )
            if entity.controller_id is not None:
                controller = data.entities[entity.controller_id]
                if (
                    controller.name not in blueprint
                    or controller.name not in {
                        f"controller:{name}" for name in controller_types
                    }
                    or controller.type != controller.name.removeprefix("controller:")
                ):
                    raise WorldDataError(
                        f"entity {entity.id!r} is not controlled by a controller entity"
                    )

        # A parent cycle passes the "parent exists" check above but leaves no
        # path to the root.  Follow every chain once so deep corruption cannot
        # become unbounded recursion later.
        for start in data.entities.values():
            seen: set[str] = set()
            current: EntityData | None = start
            while current is not None:
                if current.id in seen:
                    raise WorldDataError(
                        f"entity parent cycle involves {current.id!r}"
                    )
                seen.add(current.id)
                current = (
                    None if current.parent_id is None else data.entities[current.parent_id]
                )

    def _validate_vars(self, entity: EntityData) -> None:
        definition = self.template.entity_types[entity.type]
        expected = set(definition.vars)
        actual = set(entity.vars)
        if actual != expected:
            missing = sorted(expected - actual)
            extra = sorted(actual - expected)
            details: list[str] = []
            if missing:
                details.append("missing " + ", ".join(missing))
            if extra:
                details.append("unknown " + ", ".join(extra))
            raise WorldDataError(
                f"entity {entity.id!r} variables do not match type {entity.type!r}: "
                + "; ".join(details)
            )
        for var_name, spec in definition.vars.items():
            self._check_value(spec, entity.vars[var_name], f"entity {entity.id!r}.{var_name}")

    @staticmethod
    def _check_value(spec: VariableSpec, value: Any, where: str) -> None:
        if spec.type == "bool":
            if type(value) is not bool:
                raise WorldDataError(f"{where} must be bool, got {value!r}")
            return
        if type(value) is not int:
            raise WorldDataError(f"{where} must be int, got {value!r}")
        if spec.minimum is not None and value < spec.minimum:
            raise WorldDataError(f"{where}={value} is below min {spec.minimum}")
        if spec.maximum is not None and value > spec.maximum:
            raise WorldDataError(f"{where}={value} is above max {spec.maximum}")

    @property
    def root(self) -> EntityData:
        return self.data.entities[self.data.root_id]

    def entity(self, entity_id: str) -> EntityData:
        try:
            return self.data.entities[entity_id]
        except KeyError:
            raise RuleCallError(f"unknown entity id {entity_id!r}") from None

    def entity_type(self, entity: EntityData) -> EntityType:
        return self.template.entity_types[entity.type]

    # ------------------------------------------------------------------ invoke

    def invoke(
        self,
        rule_name: str,
        *,
        params: Mapping[str, int | bool] | None = None,
        scopes: Mapping[str, str] | None = None,
        actor_id: str | None = None,
        caller_tier: int | None = None,
        target_id: str | None = None,
    ) -> bool:
        """Call a rule; return its boolean outcome and commit all effects together.

        ``caller_tier`` is an explicit external authority for tests and tools.
        Without it, the actor entity type's tier is used.  This is a trust
        boundary for the caller, not a capability obtainable through the DSL.
        """

        self.last_error = None
        try:
            if not isinstance(rule_name, str) or rule_name not in self.template.rules:
                raise RuleCallError(f"unknown rule {rule_name!r}")
            rule = self.template.rules[rule_name]
            actor = self.entity(actor_id if actor_id is not None else self.data.root_id)
            target = self.entity(target_id if target_id is not None else self.data.root_id)
            if caller_tier is None:
                caller_tier = self.entity_type(actor).tier
            if type(caller_tier) is not int or caller_tier <= 0:
                raise RuleCallError("caller tier must be a positive integer")
            if caller_tier < rule.tier:
                raise RuleCallError(
                    f"authorization denied: rule {rule.name!r} requires tier {rule.tier}, "
                    f"caller has tier {caller_tier}"
                )
            bound_params = self._bind_params(rule, params)
            bound_scopes = self._bind_scopes(rule, scopes)
        except RuleCallError as exc:
            self.last_error = str(exc)
            raise

        # Atomic at the public transaction boundary.  Every entity variable is
        # tiny, so a complete snapshot is simpler and safer than an undo log.
        snapshot = {entity.id: dict(entity.vars) for entity in self.data.entities.values()}
        events: list[dict[str, Any]] = []
        try:
            ok = self._execute(
                rule,
                self_id=target.id,
                params=bound_params,
                scopes=bound_scopes,
                depth=0,
                events=events,
            )
            if not ok:
                raise _Rollback("condition was false")
        except _Rollback as exc:
            self._restore(snapshot)
            self.last_error = str(exc)
            return False
        except RuleCallError as exc:
            self._restore(snapshot)
            self.last_error = str(exc)
            raise
        except BaseException:
            self._restore(snapshot)
            raise
        self.trace.extend(events)
        self.trace.append(
            {
                "event": "applied",
                "tick": self.data.tick,
                "rule": rule.name,
                "actor": actor.id,
                "target": target.id,
                "params": dict(bound_params),
                "scopes": dict(bound_scopes),
            }
        )
        return True

    def _restore(self, snapshot: Mapping[str, dict[str, int | bool]]) -> None:
        for entity_id, variables in snapshot.items():
            self.data.entities[entity_id].vars = dict(variables)

    @staticmethod
    def _bind_params(rule: RuleSpec, raw: Mapping[str, int | bool] | None) -> dict[str, Any]:
        bound: dict[str, Any] = {}
        if raw is None:
            raw = {}
        if not isinstance(raw, Mapping):
            raise RuleCallError("params must be an object mapping parameter names to values")
        expected = set(rule.params)
        extra = sorted(set(raw) - expected)
        missing = sorted(expected - set(raw))
        if extra:
            raise RuleCallError(
                f"rule {rule.name!r} received unknown parameter(s): {', '.join(extra)}"
            )
        if missing:
            raise RuleCallError(
                f"rule {rule.name!r} is missing parameter(s): {', '.join(missing)}"
            )
        for name in rule.params:
            value = raw[name]
            if type(value) not in {int, bool}:
                raise RuleCallError(
                    f"parameter {name!r} of rule {rule.name!r} must be int or bool"
                )
            bound[name] = value
        return bound

    @staticmethod
    def _bind_scopes(rule: RuleSpec, raw: Mapping[str, str] | None) -> dict[str, str]:
        if raw is None:
            raw = {}
        if not isinstance(raw, Mapping):
            raise RuleCallError("scopes must be an object mapping scope names to entity ids")
        expected = set(rule.scopes)
        extra = sorted(set(raw) - expected)
        missing = sorted(expected - set(raw))
        if extra:
            raise RuleCallError(
                f"rule {rule.name!r} received unknown scope(s): {', '.join(extra)}"
            )
        if missing:
            raise RuleCallError(
                f"rule {rule.name!r} is missing scope(s): {', '.join(missing)}"
            )
        for name in rule.scopes:
            entity_id = raw[name]
            if not isinstance(entity_id, str) or not entity_id:
                raise RuleCallError(f"scope {name!r} must be an entity id string")
        return dict(raw)

    # ------------------------------------------------------------- interpreter

    def _execute(
        self,
        rule: RuleSpec,
        *,
        self_id: str,
        params: Mapping[str, int | bool],
        scopes: Mapping[str, str],
        depth: int,
        events: list[dict[str, Any]],
    ) -> bool:
        if depth > MAX_CALL_DEPTH:
            raise RuleCallError(
                f"rule call depth exceeded {MAX_CALL_DEPTH} while calling {rule.name!r}"
            )
        for scope_name, entity_id in scopes.items():
            if entity_id not in self.data.entities:
                raise RuleCallError(
                    f"rule {rule.name!r}: scope {scope_name!r} refers to unknown entity "
                    f"{entity_id!r}"
                )
        frame = (self_id, params, scopes)
        if rule.when is not None and not self._bool(
            self._eval(rule.when, frame, rule),
            f"condition of rule {rule.name!r}",
        ):
            return False
        for effect in rule.effects:
            if effect.is_call:
                self._call_effect(
                    effect,
                    caller=rule,
                    frame=frame,
                    depth=depth,
                    events=events,
                )
            else:
                self._direct_effect(effect, rule=rule, self_id=self_id, frame=frame, events=events)
        return True

    def _call_effect(
        self,
        effect: Effect,
        *,
        caller: RuleSpec,
        frame: tuple[str, Mapping[str, int | bool], Mapping[str, str]],
        depth: int,
        events: list[dict[str, Any]],
    ) -> None:
        self_id, params, scopes = frame
        callee = self.template.rules[effect.op]
        if len(callee.params) != 1:
            raise RuleCallError(
                f"rule {caller.name!r}: internal calls require a one-parameter callee"
            )
        argument = self._eval(effect.value, frame, caller)
        if type(argument) not in {int, bool}:
            raise RuleCallError(
                f"rule {caller.name!r}: argument to {callee.name!r} must be int or bool"
            )
        if effect.target_scope is not None:
            try:
                callee_self = scopes[effect.target_scope]
            except KeyError:
                raise RuleCallError(
                    f"rule {caller.name!r}: unknown scope {effect.target_scope!r}"
                ) from None
        else:
            callee_self = self_id
        events.append(
            {
                "event": "call",
                "tick": self.data.tick,
                "caller": caller.name,
                "callee": callee.name,
                "self": callee_self,
            }
        )
        ok = self._execute(
            callee,
            self_id=callee_self,
            params={callee.params[0]: argument},
            scopes={},
            depth=depth + 1,
            events=events,
        )
        if not ok:
            # Returning False from a callee means the complete effect list
            # cannot commit.  _Rollback makes the caller stop and roll back.
            raise _Rollback(f"called rule {callee.name!r} returned false")

    def _direct_effect(
        self,
        effect: Effect,
        *,
        rule: RuleSpec,
        self_id: str,
        frame: tuple[str, Mapping[str, int | bool], Mapping[str, str]],
        events: list[dict[str, Any]],
    ) -> None:
        _, params, scopes = frame
        if effect.target_scope is not None:
            try:
                target_id = scopes[effect.target_scope]
            except KeyError:
                raise RuleCallError(
                    f"rule {rule.name!r}: unknown scope {effect.target_scope!r}"
                ) from None
        else:
            target_id = self_id
        target = self.data.entities.get(target_id)
        if target is None:
            raise RuleCallError(f"rule {rule.name!r}: unknown target entity {target_id!r}")
        target_type = self.entity_type(target)
        spec = target_type.vars.get(effect.target_var)
        if spec is None and effect.target_scope is None and effect.target_var in self.root.vars:
            # An unqualified name falls back to the root, matching reads.
            target = self.root
            target_type = self.entity_type(target)
            spec = target_type.vars.get(effect.target_var)
        if spec is None:
            raise RuleCallError(
                f"rule {rule.name!r}: entity type {target.type!r} has no variable "
                f"{effect.target_var!r}"
            )
        if spec.tier > rule.tier:
            raise RuleCallError(
                f"write denied: rule {rule.name!r} (tier {rule.tier}) cannot mutate "
                f"{target.type}.{spec.name} (tier {spec.tier})"
            )
        rhs = self._eval(effect.value, frame, rule)
        current = target.vars[spec.name]
        if effect.op == "=":
            value = rhs
        else:
            if spec.type != "int" or type(rhs) is not int or type(current) is not int:
                raise RuleCallError(
                    f"rule {rule.name!r}: {effect.op} on {target.type}.{spec.name} needs integers"
                )
            value = current + rhs if effect.op == "+=" else current - rhs
        if spec.type == "bool":
            if type(value) is not bool:
                raise RuleCallError(
                    f"rule {rule.name!r}: {target.type}.{spec.name} requires a bool"
                )
        elif type(value) is not int:
            raise RuleCallError(
                f"rule {rule.name!r}: {target.type}.{spec.name} requires an int"
            )
        try:
            self._check_value(spec, value, f"{target.type}.{spec.name}")
        except WorldDataError as exc:
            raise _Rollback(str(exc)) from None
        target.vars[spec.name] = value
        events.append(
            {
                "event": "write",
                "tick": self.data.tick,
                "rule": rule.name,
                "entity": target.id,
                "var": spec.name,
                "op": effect.op,
                "value": value,
            }
        )

    @staticmethod
    def _bool(value: Any, where: str) -> bool:
        if type(value) is not bool:
            raise RuleCallError(f"{where} must evaluate to bool")
        return value

    @staticmethod
    def _int(value: Any, where: str) -> int:
        if type(value) is not int:
            raise RuleCallError(f"{where} must evaluate to int")
        return value

    def _read(self, ref: VarRef, frame: tuple[str, Mapping[str, Any], Mapping[str, str]], rule: RuleSpec) -> Any:
        self_id, _, scopes = frame
        if ref.scope is not None:
            entity_id = scopes.get(ref.scope)
            if entity_id is None:
                raise RuleCallError(f"rule {rule.name!r}: unbound scope {ref.scope!r}")
            entity = self.entity(entity_id)
            spec = self.entity_type(entity).vars.get(ref.name)
            if spec is None:
                raise RuleCallError(
                    f"rule {rule.name!r}: scope {ref.scope!r} ({entity.type}) has no "
                    f"variable {ref.name!r}"
                )
            return entity.vars[ref.name]
        self_entity = self.data.entities.get(self_id)
        if self_entity is None:
            raise RuleCallError(f"rule {rule.name!r}: unknown receiver entity {self_id!r}")
        if ref.name in self_entity.vars:
            return self_entity.vars[ref.name]
        if ref.name in self.root.vars:
            return self.root.vars[ref.name]
        raise RuleCallError(
            f"rule {rule.name!r}: variable {ref.name!r} is not readable by {self_entity.type}"
        )

    def _eval(
        self,
        expr: Expr,
        frame: tuple[str, Mapping[str, Any], Mapping[str, str]],
        rule: RuleSpec,
    ) -> Any:
        if isinstance(expr, Literal):
            return expr.value
        if isinstance(expr, ParamRef):
            return frame[1][expr.name]
        if isinstance(expr, VarRef):
            return self._read(expr, frame, rule)
        if isinstance(expr, Arithmetic):
            values = [self._int(self._eval(arg, frame, rule), f"{expr.op} operand") for arg in expr.args]
            if expr.op == "+":
                return values[0] + values[1]
            if expr.op == "-":
                return -values[0] if len(values) == 1 else values[0] - values[1]
            return values[0] * values[1]
        if isinstance(expr, Comparison):
            left = self._eval(expr.left, frame, rule)
            right = self._eval(expr.right, frame, rule)
            if type(left) is not type(right):
                # Permit the usual integer comparisons only; bool is not an int here.
                raise RuleCallError(
                    f"rule {rule.name!r}: cannot compare {type(left).__name__} "
                    f"with {type(right).__name__}"
                )
            if expr.op == "==":
                return left == right
            if expr.op == "!=":
                return left != right
            if type(left) is not int:
                raise RuleCallError(
                    f"rule {rule.name!r}: ordering comparison requires integers"
                )
            if expr.op == "<":
                return left < right
            if expr.op == "<=":
                return left <= right
            if expr.op == ">":
                return left > right
            return left >= right
        if isinstance(expr, Boolean):
            if expr.op == "not":
                return not self._bool(self._eval(expr.args[0], frame, rule), "not operand")
            if expr.op == "and":
                for arg in expr.args:
                    if not self._bool(self._eval(arg, frame, rule), "and operand"):
                        return False
                return True
            if expr.op == "or":
                for arg in expr.args:
                    if self._bool(self._eval(arg, frame, rule), "or operand"):
                        return True
                return False
        raise RuleCallError(f"rule {rule.name!r}: unsupported expression {expr!r}")

    # ------------------------------------------------------------------ ticks

    def advance(self, ticks: int = 1) -> int:
        """Advance the world clock.

        Rules in the template-backed engine are explicit calls, not automatic
        tick callbacks.  Advancing time is therefore deliberately separate
        from invoking any rule.
        """

        if type(ticks) is not int or ticks < 1:
            raise RuleCallError("ticks must be a positive integer")
        self.data.tick += ticks
        return self.data.tick

    def save(self, path: str | Path) -> None:
        save_world_data(path, self.data)

    def describe(self, entity: EntityData) -> dict[str, Any]:
        """Read-only view for CLI display."""

        definition = self.entity_type(entity)
        return {
            "id": entity.id,
            "name": entity.name,
            "type": entity.type,
            "tier": definition.tier,
            "parent_id": entity.parent_id,
            "controller_id": entity.controller_id,
            "vars": dict(entity.vars),
        }


def load_runtime(template_path: str | Path, data_path: str | Path) -> WorldRuntime:
    return WorldRuntime(load_template_file(template_path), load_world_data(data_path))


def runtime_from_dicts(template: Mapping[str, Any], data: Mapping[str, Any]) -> WorldRuntime:
    return WorldRuntime(template_from_dict(deepcopy(template)), WorldData.from_dict(deepcopy(data)))


__all__ = [
    "DATA_FORMAT",
    "DATA_VERSION",
    "EntityData",
    "MAX_CALL_DEPTH",
    "WorldData",
    "WorldRuntime",
    "initialize_world",
    "load_runtime",
    "load_world_data",
    "runtime_from_dicts",
    "save_world_data",
]
