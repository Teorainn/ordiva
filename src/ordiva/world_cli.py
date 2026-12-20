"""``ordiva world`` commands: initialize, inspect, call rules, and advance."""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
from typing import Any

from .core.errors import RuleCallError, WorldDataError
from .core.template import Template, load_template_file
from .core.world import WorldRuntime, initialize_world, load_runtime, save_world_data


def _bindings(text: str) -> tuple[str, Any]:
    name, separator, raw = text.partition("=")
    if not separator or not name:
        raise argparse.ArgumentTypeError("expected NAME=VALUE")
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise argparse.ArgumentTypeError(
            f"value for {name!r} must be valid JSON (int or bool), got {raw!r}"
        ) from exc
    return name, value


def _scopes(text: str) -> tuple[str, str]:
    name, separator, value = text.partition("=")
    if not separator or not name or not value:
        raise argparse.ArgumentTypeError("expected SCOPE=ENTITY_ID")
    return name, value


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if value <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return value


def register_world_commands(commands: Any) -> None:
    world = commands.add_parser(
        "world",
        help="template-backed worlds: static template + initialized persistent data",
        description=(
            "Template-backed worlds. The template holds type/rule prototypes and the "
            "startup blueprint; world init writes concrete UUIDs and values to data. "
            "Rules run only when called. These commands do not touch the frozen-growth GUI data."
        ),
    )
    actions = world.add_subparsers(dest="world_command", required=True)

    validate = actions.add_parser("validate", help="validate a template without creating a world")
    validate.add_argument("template", type=Path)
    validate.add_argument("--json", action="store_true")
    validate.set_defaults(handler=_validate)

    initialize = actions.add_parser("init", help="materialize a template into a new game data file")
    initialize.add_argument("template", type=Path)
    initialize.add_argument("data", type=Path)
    initialize.add_argument("--name", help="world name (default: the template name)")
    initialize.add_argument("--force", action="store_true", help="replace an existing data file")
    initialize.add_argument("--json", action="store_true")
    initialize.set_defaults(handler=_init)

    show = actions.add_parser("show", help="inspect persisted world data against its template")
    show.add_argument("template", type=Path)
    show.add_argument("data", type=Path)
    show.add_argument("--entity", metavar="ID", help="show one entity in detail")
    show.add_argument("--json", action="store_true")
    show.set_defaults(handler=_show)

    call = actions.add_parser("call", help="invoke one rule; save data atomically on success")
    call.add_argument("template", type=Path)
    call.add_argument("data", type=Path)
    call.add_argument("rule")
    call.add_argument("--param", type=_bindings, action="append", default=[], metavar="NAME=VALUE")
    call.add_argument("--scope", type=_scopes, action="append", default=[], metavar="NAME=ENTITY_ID")
    call.add_argument("--actor", metavar="ENTITY_ID", help="calling entity (default: world root)")
    call.add_argument(
        "--caller-tier",
        type=_positive_int,
        help="explicit external authority tier (default: the actor type's tier)",
    )
    call.add_argument("--target", metavar="ENTITY_ID", help="receiving entity (default: world root)")
    call.add_argument("--trace", action="store_true", help="print committed interpreter events")
    call.add_argument("--json", action="store_true")
    call.set_defaults(handler=_call)

    advance = actions.add_parser("advance", help="advance the persisted clock without calling rules")
    advance.add_argument("template", type=Path)
    advance.add_argument("data", type=Path)
    advance.add_argument("ticks", type=_positive_int, nargs="?", default=1)
    advance.set_defaults(handler=_advance)


def _template_summary(template: Template) -> dict[str, Any]:
    return {
        "id": template.id,
        "name": template.name,
        "version": 1,
        "digest": template.digest,
        "entity_types": {
            name: {
                "tier": definition.tier,
                "vars": list(definition.vars),
                "rules": list(definition.rules),
            }
            for name, definition in template.entity_types.items()
        },
    }


def _validate(args: argparse.Namespace) -> int:
    template = load_template_file(args.template)
    if args.json:
        print(json.dumps(_template_summary(template), ensure_ascii=False, indent=2))
    else:
        summary = _template_summary(template)
        print(f"Template OK: {template.name} ({template.id})")
        print(f"Digest: sha256:{template.digest}")
        print(f"Entity types: {', '.join(summary['entity_types'])}")
        print(f"Rules: {', '.join(template.rules)}")
        print("No world was initialized; use `ordiva world init TEMPLATE DATA`.")
    return 0


def _init(args: argparse.Namespace) -> int:
    if args.data.resolve() == args.template.resolve():
        raise WorldDataError("refusing to overwrite the template with world data")
    if args.data.exists() and not args.force:
        raise WorldDataError(
            f"{args.data} already exists; refusing to replace a world (pass --force to replace it)"
        )
    template = load_template_file(args.template)
    data = initialize_world(template, name=args.name or template.name)
    WorldRuntime(template, data)  # validate the freshly materialized bindings too
    if args.data.exists() and not args.force:
        raise WorldDataError(f"{args.data} already exists")
    save_world_data(args.data, data)
    counts = Counter(entity.type for entity in data.entities.values())
    if args.json:
        print(
            json.dumps(
                {
                    "data": str(args.data),
                    "template_id": template.id,
                    "template_digest": template.digest,
                    "entities": len(data.entities),
                    "by_type": dict(counts),
                    "root_id": data.root_id,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(f"Initialized world: {data.name}")
        print(f"Data: {args.data}")
        print(f"Template: {template.id} | sha256:{template.digest}")
        print(f"Root: {data.root_id} | Entities: {len(data.entities)}")
        print("By type: " + ", ".join(f"{name}={count}" for name, count in counts.items()))
        print("The template is unchanged. This data file is the persistent world.")
    return 0


def _show(args: argparse.Namespace) -> int:
    runtime = load_runtime(args.template, args.data)
    data = runtime.data
    if args.entity is not None:
        detail = runtime.describe(runtime.entity(args.entity))
        if args.json:
            print(json.dumps(detail, ensure_ascii=False, indent=2))
        else:
            print(f"Entity: {detail['name']}")
            print(f"  id: {detail['id']}")
            print(f"  type: {detail['type']} (tier {detail['tier']})")
            print(f"  parent_id: {detail['parent_id'] or '(none)'}")
            print(f"  controller_id: {detail['controller_id'] or '(none)'}")
            print("  vars: " + json.dumps(detail["vars"], ensure_ascii=False))
        return 0
    if args.json:
        print(
            json.dumps(
                {
                    "template": _template_summary(runtime.template),
                    "data": data.to_dict(),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    counts = Counter(entity.type for entity in data.entities.values())
    print(f"World: {data.name} | Tick: {data.tick}")
    print(f"Template: {runtime.template.name} ({runtime.template.id}) | sha256:{data.template_digest}")
    print(f"Root: {runtime.root.id} {runtime.root.name} ({runtime.root.type})")
    print("Root vars: " + json.dumps(runtime.root.vars, ensure_ascii=False))
    print(f"Entities: {len(data.entities)} | " + ", ".join(f"{k}={v}" for k, v in counts.items()))
    print("Controllers:")
    for entity in data.entities.values():
        if entity.name.startswith("controller:"):
            bound = [child.name for child in data.entities.values() if child.controller_id == entity.id]
            print(
                f"  {entity.type} {entity.id} ({entity.name}) -> "
                + (", ".join(bound) if bound else "(not bound)")
            )
    print("Top-level entities:")
    for entity in data.entities.values():
        if entity.parent_id == data.root_id:
            print(f"  {entity.id}  {entity.type:<5} {entity.name}  {json.dumps(entity.vars)}")
    print("Use --entity ID for one entity, or --json for the complete persisted state.")
    return 0


def _call(args: argparse.Namespace) -> int:
    runtime = load_runtime(args.template, args.data)
    params = dict(args.param)
    if len(params) != len(args.param):
        raise RuleCallError("the same --param name was supplied more than once")
    scopes = dict(args.scope)
    if len(scopes) != len(args.scope):
        raise RuleCallError("the same --scope name was supplied more than once")
    applied = runtime.invoke(
        args.rule,
        params=params,
        scopes=scopes,
        actor_id=args.actor,
        caller_tier=args.caller_tier,
        target_id=args.target,
    )
    if applied:
        runtime.save(args.data)
    if args.json:
        print(
            json.dumps(
                {
                    "applied": applied,
                    "rule": args.rule,
                    "tick": runtime.data.tick,
                    "error": runtime.last_error,
                    "root": runtime.describe(runtime.root),
                    "trace": runtime.trace if applied else [],
                    "data": runtime.data.to_dict(),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        if applied:
            print(f"APPLIED {args.rule} | tick {runtime.data.tick}")
            print("Root vars: " + json.dumps(runtime.root.vars, ensure_ascii=False))
            if args.trace:
                for event in runtime.trace:
                    print("  " + json.dumps(event, ensure_ascii=False, separators=(",", ":")))
            print(f"Saved: {args.data}")
        else:
            print(f"REJECTED {args.rule}: {runtime.last_error}")
            print("No changes were committed; the data file was not modified.")
    return 0 if applied else 1


def _advance(args: argparse.Namespace) -> int:
    runtime = load_runtime(args.template, args.data)
    before = runtime.data.tick
    runtime.advance(args.ticks)
    runtime.save(args.data)
    print(f"Tick: {before} -> {runtime.data.tick} | saved: {args.data}")
    print("Advancing the clock does not invoke rules; use `world call` to invoke one.")
    return 0


__all__ = ["register_world_commands"]
