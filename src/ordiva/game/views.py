"""Read models for Ordiva v1.2.

The engine is deliberately unaware of screens.  These functions are the only
bridge between a saved world and a client: the ordinary view filters every
field before serialisation, while the full view exists only behind the Host's
authorised DEBUG switch.
"""

from __future__ import annotations

from copy import deepcopy
import re
from typing import Any

from .defs import RULES_VERSION, TUTORIAL_STEPS


def _key(x: int, y: int) -> str:
    return f"{x},{y}"


def _visible(engine: Any, player: str, full_vision: bool) -> set[tuple[int, int]]:
    if full_vision:
        return {(x, y) for r in engine.world["rooms"]
                for x in range(r["x"], r["x"] + r["w"]) for y in range(r["y"], r["y"] + r["h"])}
    return set(engine._observer_cells(player))


def _event_visible(ev: dict[str, Any], player: str) -> bool:
    return bool(ev.get("public")) or ev.get("owner") == player or ev.get("actor") == player


_TICK_WORD = re.compile(
    r"(?<![A-Za-z])ticks?(?![A-Za-z])(?:\s*(?:为|是|:|：|=)?\s*\d+)?"
    r"|(?:时点|回合|轮次)(?:\s*(?:为|是|:|：|=)?\s*\d+)?|第\s*\d+\s*轮",
    re.I,
)


def _mentions_tick(value: Any) -> bool:
    """Whether a public record exposes the clock, including through DSL/prose."""
    if isinstance(value, dict):
        return any(_mentions_tick(k) or _mentions_tick(v) for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return any(_mentions_tick(v) for v in value)
    return isinstance(value, str) and _TICK_WORD.search(value) is not None


def _strip_tick(value: Any) -> Any:
    """Recursively remove timing side-channels when the tick is forbidden."""
    if isinstance(value, dict):
        return {
            k: _strip_tick(v) for k, v in value.items()
            if not (isinstance(k, str) and (
                k == "tick" or k.endswith("_tick") or k.startswith("tick_")
                or k in ("loaded_at", "loadedAt")
            ))
        }
    if isinstance(value, list):
        return [_strip_tick(v) for v in value]
    if isinstance(value, str):
        return _TICK_WORD.sub("", value)
    return value


def _unit_public(unit: dict[str, Any], *, own: bool) -> dict[str, Any]:
    keys = ["id", "owner", "kind", "name", "x", "y", "hp", "max_hp", "alive", "capacity", "vision", "attack", "range", "movable"]
    out = {k: deepcopy(unit.get(k)) for k in keys}
    out["visible"] = True
    if own:
        out.update({
            "wallet": unit.get("wallet", 0), "cargo": deepcopy(unit.get("cargo", {})), "intent": unit.get("intent"),
            "card": deepcopy(unit.get("card")), "card_history": deepcopy(unit.get("card_history", [])),
            "last_error": deepcopy(unit.get("last_error")), "stats": deepcopy(unit.get("stats", {})),
            "loaded_at": (unit.get("card") or {}).get("loaded_at", 0), "gift": bool(unit.get("gift")),
            "produced_price": unit.get("produced_price", 0), "book_value": unit.get("book_value", 0),
        })
    return out


def _t3_public(t3: dict[str, Any], *, own: bool) -> dict[str, Any]:
    keys = ["id", "owner", "name", "x", "y", "hp", "max_hp", "vision", "active", "disabled",
            "disabled_reason", "defense_reason", "invaded_by", "invaded_at"]
    out = {k: deepcopy(t3.get(k)) for k in keys}
    out["visible"] = True
    if own:
        out.update({
            "defense_enabled": bool(t3.get("defense_enabled")), "defense_active": bool(t3.get("defense_active")),
            "defense_level": int(t3.get("defense_level", 2)), "policy": deepcopy(t3.get("policy", {})),
            "inventory": (t3.get("policy") or {}).get("inventory", "open"),
            "control_slot": t3.get("control_slot"), "loaded_card": deepcopy(t3.get("card")),
            "last_error": deepcopy(t3.get("last_error")), "stats": deepcopy(t3.get("stats", {})),
        })
    return out


def player_view(engine: Any, player: str = "owner", *, full_vision: bool = False,
                full_intel: bool = False, hide_tick: bool = False) -> dict[str, Any]:
    """Return the JSON document a player is allowed to receive.

    Enemies in visible cells expose only public observables.  Wallet, cargo,
    executed card, failure details, T3 accounts and policies, hidden-cell
    inventories and all unseen variables are omitted rather than zeroed.
    """
    w = engine.world
    if player not in w["hosts"]:
        raise ValueError(f"unknown player {player}")
    visible = _visible(engine, player, full_vision)
    vkeys = {_key(x, y) for x, y in visible}
    inventory_keys = {f"cell:{k}" for k in vkeys}
    tick = int(w["tick"])

    host = w["hosts"][player]
    rooms = deepcopy(w["rooms"])
    public_players = [
        {"id": k, "name": h.get("name"), "title": h.get("title"), "color": h.get("color")}
        for k, h in w["hosts"].items()
    ]
    own_host = {
        "id": player, "name": host.get("name"), "title": host.get("title"), "color": host.get("color"),
        "quota": int(host.get("quota", 0)), "max": int(host.get("max", 30)),
        "regen_amount": int(host.get("regen_amount", 2)),
        "ledger": [deepcopy(row) for row in w.get("host_ledger", []) if row.get("player") == player][-120:],
    }

    units: dict[str, Any] = {}
    for uid, u in w["units"].items():
        own = u.get("owner") == player
        if not u.get("alive"):
            # Own destroyed units remain inspectable for their failure reason;
            # other destroyed units disappear with their visibility.
            if own:
                units[uid] = _unit_public(u, own=True)
            continue
        if own:
            units[uid] = _unit_public(u, own=True)
        elif (u["x"], u["y"]) in visible or full_intel:
            units[uid] = _unit_public(u, own=False)

    t3s: dict[str, Any] = {}
    for tid, t in w["t3s"].items():
        own = t.get("owner") == player
        if own:
            d = _t3_public(t, own=True)
            d["account"] = int(w.get("t3_accounts", {}).get(tid, {}).get("credit", 0))
            d["core_credit"] = int(w.get("inventories", {}).get(f"cell:{t['x']},{t['y']}", {}).get("credit", 0))
            t3s[tid] = d
        elif (t["x"], t["y"]) in visible or full_vision or full_intel:
            t3s[tid] = _t3_public(t, own=False)

    t4 = deepcopy(w.get("t4"))
    if t4:
        t4.pop("active", None)
        if not ((t4["x"], t4["y"]) in visible or full_intel):
            # The body's identity and defended state are public lore; its
            # detailed activation remains a privileged observation.
            t4.pop("note", None)

    inventories: dict[str, Any] = {}
    for ck, inv in w.get("inventories", {}).items():
        if ck in inventory_keys:
            inventories[ck] = {k: int(v) for k, v in inv.items() if int(v) != 0}
    sources: list[dict[str, Any]] = []
    for s in w.get("sources", []):
        seen = (s["x"], s["y"]) in visible
        item = {k: deepcopy(s.get(k)) for k in ("id", "name", "x", "y", "period", "issue_amount")}
        item.update({"visible": seen, "observers": [player] if player in s.get("observers", []) else [],
                     "available": int(w.get("inventories", {}).get(f"cell:{_key(s['x'], s['y'])}", {}).get("credit", 0)) if seen else None,
                     "in_my_room": any(r["id"] == s.get("room") and r.get("owner") == player for r in w["rooms"])})
        if seen:
            item["cumulative_issued"] = int(s.get("cumulative_issued", 0))
        sources.append(item)

    variables: list[dict[str, Any]] = []
    for v in w.get("vars", []):
        if v.get("name") == "tick" and hide_tick:
            continue
        if player != "owner" and v.get("layer") and v.get("owner") == "T4" and v["name"] not in ("obstacle.durability",):
            continue
        item = {k: deepcopy(v.get(k)) for k in ("id", "name", "tier", "scope", "value_kind", "default", "lo", "hi", "owner", "writable_by", "description", "origin", "layer")}
        item["readable"] = True
        variables.append(item)

    cells: dict[str, Any] = {}
    for x, y in sorted(visible):
        ck = _key(x, y)
        room = engine.room_at(x, y)
        g = w.get("inventories", {}).get(f"cell:{ck}", {})
        vals: dict[str, Any] = {}
        for v in w.get("vars", []):
            if v.get("scope") not in ("cell", "t4_body"):
                continue
            name = v["name"]
            if player != "owner" and name == "world.rumor":
                continue
            if name == "t4.body_active" and not full_intel:
                continue
            vals[name] = deepcopy(engine._cell_var_value(v, x, y))
            if name == "obstacle.durability" and int(vals[name]) == 0 and ck not in w.get("var_values", {}).get(v["id"], {}):
                vals[name] = 0  # explicit known zero, distinct from an unknown cell
        cells[ck] = {
            "x": x, "y": y, "room": room["id"] if room else None,
            "terrain": room.get("name") if room else "未定义区域", "ground": {k: int(n) for k, n in g.items() if int(n) != 0},
            "variables": vals,
        }
    global_vars: list[dict[str, Any]] = []
    for v in w.get("vars", []):
        if v.get("scope") == "global" and not (v.get("name") == "tick" and hide_tick):
            global_vars.append({"id": v["id"], "name": v["name"], "value": tick if v["name"] == "tick" else deepcopy(w.get("var_values", {}).get(v["id"], v.get("default"))),
                                "readonly": True, "owner": v.get("owner", "T4"), "origin": v.get("origin", "内置")})

    visible_cards = deepcopy(engine.visible_cards(player))
    events = [deepcopy(ev) for ev in w.get("events", []) if _event_visible(ev, player)]
    out: dict[str, Any] = {
        "rules_version": RULES_VERSION, "format": "ordiva.player-view.v1", "player": player,
        "world_id": w["world_id"], "title": w.get("title"), "mode": w.get("mode", "formal"),
        "tick": tick, "grid": deepcopy(w["grid"]), "rooms": rooms, "players": public_players,
        "host": own_host, "units": units, "t3s": t3s, "t4": t4,
        "inventories": inventories, "sources": sources, "variables": variables,
        "cells": cells, "global_vars": global_vars, "visible": sorted(vkeys),
        "cards": visible_cards, "events": events, "ledger": [deepcopy(x) for x in w.get("ledger", []) if _event_visible(x, player)][-120:],
        "recipes": deepcopy(w.get("recipes", {})), "resources": {k: deepcopy(v) for k, v in w.get("resources", {}).items() if v.get("registered")},
        "stats": deepcopy(w.get("stats", {})), "inventory_bounds": deepcopy(w.get("inventory_bounds", {})),
        "tutorial_steps": [{"step": s, "title": t, "hint": h} for s, t, h in TUTORIAL_STEPS],
        "source_schedules": [{"id": s["id"], "period": s.get("period"), "issue_amount": s.get("issue_amount")} for s in w.get("sources", [])],
        "blueprints": deepcopy(getattr(engine, "blueprints", {})),
    }
    if hide_tick:
        # Some public messages embed a clock value or a scheduled tick in prose
        # rather than a numeric field.  Cards and DSL can also make their timing
        # observable.  Do not leave parallel clock records in the projection.
        clock_kinds = {"tick", "issuance", "issuance-skipped"}
        out["events"] = [ev for ev in out["events"]
                         if ev.get("kind") not in clock_kinds and not _mentions_tick(ev)]
        out["ledger"] = [ev for ev in out["ledger"]
                         if ev.get("kind") not in clock_kinds and not _mentions_tick(ev)]
        if isinstance(out.get("cards"), dict):
            out["cards"] = {key: card for key, card in out["cards"].items()
                            if not _mentions_tick(key) and not _mentions_tick(card)}
        elif isinstance(out.get("cards"), list):
            out["cards"] = [card for card in out["cards"] if not _mentions_tick(card)]
        out = _strip_tick(out)
        # Relative schedules and wall-clock creation metadata are alternate
        # ways to infer the hidden turn clock; they are not part of the view.
        out.pop("source_schedules", None)
        out.pop("created_at", None)
        # player_view is still usable by the UI as a document, but carries no
        # clock or historical time substitute.
        out["tick_hidden"] = True
    return out


def debug_view(engine: Any, *, hide_tick: bool = False) -> dict[str, Any]:
    """Complete authorised diagnostic state.  Never contains Host secrets."""
    out = deepcopy(engine.world)
    out["last_error"] = deepcopy(engine.last_error)
    out["host_settings_redacted"] = {
        "endpoint_configured": bool(engine.host_settings.get("endpoint")),
        "model": engine.host_settings.get("model", ""),
        "timeout": engine.host_settings.get("timeout", 12.0),
        "connected": engine.host_settings.get("connected"),
        "last_check": engine.host_settings.get("last_check", ""),
        "api_key": "***" if engine.host_settings.get("api_key") else "",
    }
    if hide_tick:
        out = _strip_tick(out)
    return out


def map_layers(engine: Any, player: str = "owner", *, full_vision: bool = False,
               full_intel: bool = False) -> dict[str, Any]:
    """A compact cell-oriented projection for map renderers (never mutates)."""
    pv = player_view(engine, player, full_vision=full_vision, full_intel=full_intel)
    return {"world_id": pv["world_id"], "tick": pv.get("tick"), "visible": pv["visible"],
            "cells": pv["cells"], "units": pv["units"], "t3s": pv["t3s"], "sources": pv["sources"]}
