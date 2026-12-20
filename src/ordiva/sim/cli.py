"""``ordiva colony``: drive, inspect, save and resume the Credit Colony."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .runtime import ColonyRuntime, create_colony, load_colony


def _positive_ticks(text: str) -> int:
    try:
        value = int(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if value <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return value


def register_colony_commands(commands: Any) -> None:
    colony = commands.add_parser(
        "colony",
        help="run the interactive Credit Colony simulation (new world or a saved world)",
        description=(
            "Advance a real 16x16 Credit Colony. New worlds run 30 Ticks by default; "
            "a loaded world continues from its saved Tick unless --ticks is given."
        ),
    )
    colony.add_argument("--ticks", type=_positive_ticks, help="atomic Ticks to execute")
    colony.add_argument("--load", type=Path, metavar="FILE", help="resume a saved world instead of making a new one")
    colony.add_argument("--save", type=Path, metavar="FILE", help="atomically save the world after this run")
    colony.add_argument("--trace", action="store_true", help="print the events produced by this run, newest first")
    colony.add_argument("--json", action="store_true", help="emit the detached snapshot and events as JSON")
    colony.set_defaults(handler=_run_colony)


def _emit(text: str) -> None:
    """Print on legacy Windows code pages without losing the whole report to one glyph."""

    encoding = getattr(sys.stdout, "encoding", None)
    if encoding:
        text = text.replace("−", "-").encode(encoding, errors="replace").decode(encoding)
    sys.stdout.write(text + "\n")


def _format_colony(snapshot: dict[str, Any], events: list[dict[str, Any]], *, include_events: bool) -> str:
    controller, base, economy = snapshot["controller"], snapshot["base"], snapshot["economy"]
    lines = [
        f"Credit Colony: {snapshot['name']} | Tick {snapshot['tick']} | {snapshot['map_width']}×{snapshot['map_height']}",
        (
            "Credit  "
            f"issued {economy['issued_credit']} = global {economy['global_credit']} + burned {economy['burned']}  "
            f"| harvested {economy['harvested_total']} delivered {economy['delivered_total']}"
        ),
        f"Controller  credit {controller['credit']} | creeps {controller['creep_count']}/{controller['creep_limit']}"
        f" | spawn cost {controller['spawn_cost']} | harvest batch {controller['harvest_rate']}",
        f"Base ({base['x']}, {base['y']})  credit {base['credit']}",
        "Resource Nodes  " + "  ".join(
            f"{node['name']} ({node['x']},{node['y']})={node['credit']}" for node in snapshot["resources"]
        ),
        "Creeps:",
    ]
    if not snapshot["creeps"]:
        lines.append("  (none yet)")
    for creep in snapshot["creeps"]:
        task = creep["current_task"]
        task_text = "none"
        if task is not None:
            task_text = f"{task['kind']} at ({task['x']},{task['y']})"
        lines.append(
            f"  {creep['name']}  {creep['id']}  ({creep['x']},{creep['y']})  "
            f"state={creep['state_label']}  cargo={creep['inventory']}/{creep['capacity']}  "
            f"born=tick {creep['creation_tick']}  task={task_text}  controller={creep['controller_id']}"
        )
    if include_events:
        lines.append("")
        lines.append(f"Events from this run ({len(events)}, newest first):")
        if not events:
            lines.append("  (none)")
        for event in events:
            lines.append(f"  tick {event['tick']:>4}  {event['kind']:<12}  {event['text']}")
    return "\n".join(lines)


def _run_colony(args: argparse.Namespace) -> int:
    colony: ColonyRuntime = load_colony(args.load) if args.load is not None else create_colony()
    ticks = args.ticks if args.ticks is not None else (0 if args.load is not None else 30)
    if ticks:
        colony.advance(ticks)
    if args.save is not None:
        colony.save(args.save)
    snapshot, events = colony.snapshot(), colony.events(1000)
    if args.json:
        _emit(json.dumps({"snapshot": snapshot, "events": events}, ensure_ascii=False, indent=2))
    else:
        _emit(_format_colony(snapshot, events, include_events=args.trace))
        if args.save is not None:
            _emit(f"Saved world data: {args.save}")
    return 0


__all__ = ["register_colony_commands"]
