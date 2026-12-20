"""Command-line entry points for the Credit Colony simulation and GUI."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .core.errors import OrdError
from .sim.runtime import ColonyRuntime, create_colony, load_colony


def _positive_ticks(text: str) -> int:
    try:
        value = int(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if value <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return value


def _port(text: str) -> int:
    try:
        value = int(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if not 1 <= value <= 65535:
        raise argparse.ArgumentTypeError("must be between 1 and 65535")
    return value


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ordiva", description="Ordiva Credit Colony simulation.")
    commands = parser.add_subparsers(dest="command", required=True)

    colony = commands.add_parser("colony", help="run or inspect the Credit Colony world")
    colony.add_argument("--ticks", type=_positive_ticks, help="atomic Ticks to execute (new world default: 30)")
    colony.add_argument("--load", type=Path, metavar="FILE", help="resume a saved world; default: inspect without advancing")
    colony.add_argument("--save", type=Path, metavar="FILE", help="atomically save the world after this run")
    colony.add_argument("--trace", action="store_true", help="print this run's events, newest first")
    colony.add_argument("--json", action="store_true", help="emit the snapshot and events as JSON")
    colony.set_defaults(handler=_run_colony)

    gui = commands.add_parser("gui", help="open the interactive Credit Colony GUI")
    gui.add_argument("--host", default="127.0.0.1", help="interface to bind (default: 127.0.0.1)")
    gui.add_argument("--port", type=_port, default=8080, help="port to bind (default: 8080)")
    gui.add_argument("--no-open", action="store_true", help="do not open a browser window")
    gui.add_argument("--reload", action="store_true", help="reload the server when source files change")
    gui.set_defaults(handler=_run_gui)
    return parser


def _emit(text: str) -> None:
    """Print on legacy Windows code pages without losing the report to one glyph."""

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
        task_text = "none" if task is None else f"{task['kind']} at ({task['x']},{task['y']})"
        lines.append(
            f"  {creep['name']}  {creep['id']}  ({creep['x']},{creep['y']})  "
            f"state={creep['state_label']}  cargo={creep['inventory']}/{creep['capacity']}  "
            f"born=tick {creep['creation_tick']}  task={task_text}  controller={creep['controller_id']}"
        )
    if include_events:
        lines.extend(["", f"Events from this run ({len(events)}, newest first):"])
        if not events:
            lines.append("  (none)")
        lines.extend(f"  tick {event['tick']:>4}  {event['kind']:<12}  {event['text']}" for event in events)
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


def _run_gui(args: argparse.Namespace) -> int:
    # Imported lazily so the command-line simulation does not load NiceGUI.
    from .sim.gui import launch

    launch(host=args.host, port=args.port, show=not args.no_open, reload=args.reload)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return int(args.handler(args))
    except (OrdError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
