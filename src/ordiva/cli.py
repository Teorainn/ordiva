"""Command-line entry point for running scenarios and the two built-in labs."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .core.errors import OrdError
from .core.experiments import defense_uniformity, lazy_equivalence
from .core.kernel import Runtime
from .core.scenario import ConflictPolicy, Scenario, load_scenario_file
from .world_cli import register_world_commands


def _positive_int(text: str) -> int:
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
    parser = argparse.ArgumentParser(
        prog="ordiva",
        description="Ordiva rule laboratory: deterministic DSL and Runtime experiments.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("run", help="run one JSON scenario")
    run.add_argument("scenario", type=Path, help="path to a scenario JSON file")
    run.add_argument("--ticks", type=_positive_int, help="override the scenario's Tick count")
    run.add_argument(
        "--policy",
        choices=ConflictPolicy.ALL,
        help="override the scenario's T4-appointee/T3-constraint policy",
    )
    mode = run.add_mutually_exclusive_group()
    mode.add_argument("--lazy", action="store_true", help="force lazy local evaluation")
    mode.add_argument("--eager", action="store_true", help="force eager local evaluation")
    run.add_argument("--trace", action="store_true", help="print trace events in text mode")
    run.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    run.set_defaults(handler=_command_run)

    demo = commands.add_parser("demo", help="run a built-in policy experiment")
    demo.add_argument("kind", choices=["defense", "lazy"])
    demo.add_argument("--ticks", type=_positive_int)
    demo.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    demo.set_defaults(handler=_command_demo)

    gui = commands.add_parser("gui", help="launch the interactive NiceGUI world console")
    gui.add_argument("--host", default="127.0.0.1", help="interface to bind (default: 127.0.0.1)")
    gui.add_argument("--port", type=_port, default=8080, help="port to bind (default: 8080)")
    gui.add_argument("--no-open", action="store_true", help="do not open a browser window")
    gui.add_argument("--reload", action="store_true", help="reload the server when source files change")
    gui.add_argument(
        "--colony",
        action="store_true",
        help="open the Credit Colony simulation directly instead of the nine-cell laboratory",
    )
    gui.set_defaults(handler=_command_gui)
    register_world_commands(commands)
    from .sim.cli import register_colony_commands

    register_colony_commands(commands)
    return parser


def _json_dump(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _run_payload(runtime: Runtime, scenario: Scenario) -> dict[str, Any]:
    # state_dict intentionally comes first: observing a lazy world materializes
    # pending local environments, and stats must describe what actually ran.
    state = runtime.state_dict()
    return {
        "scenario": scenario.name,
        "mode": "lazy" if runtime.lazy else "eager",
        "ticks": runtime.tick,
        "state": state,
        "stats": runtime.stats(),
        "trace": [
            {"seq": event.seq, "tick": event.tick, "kind": event.kind, "data": dict(event.data)}
            for event in runtime.trace
        ],
    }


def _format_run(payload: dict[str, Any], *, include_trace: bool) -> str:
    state = payload["state"]
    lines = [
        f"Scenario: {payload['scenario']}",
        f"Mode: {payload['mode']}  Tick: {payload['ticks']}  "
        f"T3/T4 conflict policy: {state['conflict_policy']}",
    ]
    energy = ", ".join(f"{name}={amount}" for name, amount in state["energy"].items())
    lines.append(f"Runtime energy accounts: {energy or '(none)'}")
    protocols = ", ".join(
        f"{protocol['id']}={'enabled' if protocol['enabled'] else 'lapsed'}"
        for protocol in state["protocols"]
    )
    lines.append(f"T3 protocols: {protocols or '(none)'}")
    lines.append("")
    if state["cells"] and state["cells"][0]["variables"]:
        names = list(state["cells"][0]["variables"])
        lines.append("Cell   " + "".join(f"{name:>12}" for name in names))
        for cell in state["cells"]:
            values = "".join(f"{cell['variables'][name]:>12}" for name in names)
            lines.append(f"{cell['cell']:<6} {values}")
    stats = payload["stats"]
    lines.append("")
    lines.append(
        f"Rule evaluations: {stats['rule_evaluations']}  "
        f"applied: {stats['rules_applied']}  rejected: {stats['rules_rejected']}  "
        f"cell-Tick visits: {stats['tick_visits']}"
    )
    if include_trace:
        lines.append("")
        lines.append("Trace (seq | tick | kind | data):")
        for event in payload["trace"]:
            compressed = json.dumps(event["data"], ensure_ascii=False, separators=(",", ":"))
            lines.append(f"{event['seq']:>4} | {event['tick']:>4} | {event['kind']:<20} | {compressed}")
    return "\n".join(lines)


def _command_run(args: argparse.Namespace) -> int:
    scenario = load_scenario_file(args.scenario)
    ticks = args.ticks if args.ticks is not None else scenario.ticks
    if type(ticks) is not int or ticks <= 0:
        raise OrdError("scenario ticks must be a positive integer")
    changes: dict[str, Any] = {}
    if args.lazy:
        changes["lazy"] = True
    elif args.eager:
        changes["lazy"] = False
    if changes:
        scenario = scenario.but(**changes)
    runtime = Runtime(scenario, conflict_policy=args.policy)
    runtime.step(ticks)
    payload = _run_payload(runtime, scenario)
    if args.json:
        print(_json_dump(payload))
    else:
        print(_format_run(payload, include_trace=args.trace))
    return 0


def _format_defense(report: dict[str, Any]) -> str:
    lines = [
        f"Built-in defense experiment | {report['ticks']} Ticks",
        "Nine identical cells; illustrative numbers only (reserve=3, renewal cost=2, "
        "T4 generation=1).",
    ]
    for policy, result in report["policies"].items():
        lines.append("")
        lines.append(f"Policy: {policy}")
        lines.append("tick   reserve  protocol.on  " + "  ".join(f"cell{i}" for i in range(9)))
        for row in result["rows"]:
            values = "  ".join(f"{value:>5}" for value in row["matter_by_cell"])
            lines.append(
                f"{row['tick']:>4}   {row['energy']['reserve']:>7}  "
                f"{str(row['protocol_enabled']):>11}  {values}"
            )
    return "\n".join(lines)


def _format_lazy(report: dict[str, Any]) -> str:
    eager = report["eager"]
    lazy = report["lazy"]
    before = lazy["before_full_materialization"]
    after = lazy["after_full_materialization"]
    lines = [
        f"Built-in lazy experiment | {report['ticks']} Ticks | cell {report['activate_cell']} "
        f"activated every Tick from {report['activate_from_tick']}",
        f"Logical states equivalent after catch-up and materialization: {report['equivalent']}",
        f"Rule evaluations, eager: {eager['stats']['rule_evaluations']}",
        f"Rule evaluations, lazy before observing other cells: "
        f"{before['stats']['rule_evaluations']} "
        f"(saved {lazy['saved_evaluations_before_materialization']})",
        f"Rule evaluations, lazy after full materialization: "
        f"{after['stats']['rule_evaluations']} "
        f"(saved {lazy['saved_evaluations_after_materialization']})",
        f"Eager digest: {eager['digest']}",
        f"Lazy digest:  {after['digest']}",
        "Note: full catch-up after activation runs the missed local Ticks; savings come only "
        "from environments that remain unobserved.",
    ]
    return "\n".join(lines)


def _command_demo(args: argparse.Namespace) -> int:
    if args.kind == "defense":
        report = defense_uniformity(ticks=args.ticks or 6)
        print(_json_dump(report) if args.json else _format_defense(report))
    else:
        report = lazy_equivalence(ticks=args.ticks or 20)
        print(_json_dump(report) if args.json else _format_lazy(report))
    return 0


def _command_gui(args: argparse.Namespace) -> int:
    # Imported lazily so ``run``/``demo`` do not pay for NiceGUI imports.
    if args.colony:
        from .sim.gui import launch as launch_colony

        launch_colony(host=args.host, port=args.port, show=not args.no_open, reload=args.reload)
        return 0

    from .console.app import launch

    launch(host=args.host, port=args.port, show=not args.no_open, reload=args.reload)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        return int(args.handler(args))
    except (OrdError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
