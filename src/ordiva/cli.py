"""Command-line entry points for the Credit Colony simulation and GUI."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from . import __version__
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
    parser = argparse.ArgumentParser(prog="ordiva", description="Ordiva · 炉心与回响（Credit Colony 与 v1.2 世界主机）")
    parser.add_argument("--version", action="version", version=f"Ordiva {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    colony = commands.add_parser("colony", help="run or inspect the Credit Colony world")
    colony.add_argument("--ticks", type=_positive_ticks, help="atomic Ticks to execute (new world default: 30)")
    colony.add_argument("--load", type=Path, metavar="FILE", help="resume a saved world; default: inspect without advancing")
    colony.add_argument("--save", type=Path, metavar="FILE", help="atomically save the world after this run")
    colony.add_argument("--trace", action="store_true", help="print this run's events, newest first")
    colony.add_argument("--json", action="store_true", help="emit the snapshot and events as JSON")
    colony.set_defaults(handler=_run_colony)

    gui = commands.add_parser("gui", help="打开 Ordiva v0.2.0-alpha.2 图形主机（教程、正式局、模型、联机与验收）")
    gui.add_argument("--host", default="0.0.0.0", help="监听地址（默认 0.0.0.0，同局域网可加入；仅本机可用 127.0.0.1）")
    gui.add_argument("--port", type=_port, default=8787, help="监听端口（默认 8787）")
    gui.add_argument("--no-open", action="store_true", help="启动后不自动打开浏览器（由图形桌面双击入口时会自动打开）")
    gui.add_argument("--reload", action="store_true", help="源码变化时重载（开发用）")
    gui.add_argument("--data-dir", type=Path, default=None, help="另选存档目录（可选；默认项目 data/worlds）")
    gui.add_argument("--assets-dir", type=Path, default=None, help="另选界面资源目录（可选）")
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
    # Imported lazily so the legacy colony command stays lightweight.  The
    # ``gui`` name is kept for compatibility, but now starts the complete v1.2
    # GUI host (the original NiceGUI colony screen remains in ``sim.gui``).
    from .game.server import launch

    launch(host=args.host, port=args.port, show=not args.no_open, reload=args.reload,
           data_dir=str(args.data_dir) if args.data_dir else None,
           assets_dir=str(args.assets_dir) if args.assets_dir else None)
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
