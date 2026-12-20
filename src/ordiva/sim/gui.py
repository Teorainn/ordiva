"""NiceGUI view of the Credit Colony.

Every value on this page is read from a detached ``ColonyRuntime.snapshot()``.
Buttons are requests to advance or reset the real world; nothing here keeps a
second, browser-side copy of credits, inventory, positions or production flags.
"""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any

from nicegui import ui

from ..core.errors import OrdError
from .runtime import ColonyRuntime, create_colony

_CSS = (Path(__file__).parent / "assets" / "colony.css").read_text(encoding="utf-8")
_ZOOM_SIZES = (26, 30, 34, 38, 42)
_DEFAULT_ZOOM = 2
_AUTO_INTERVAL = 0.8
_AUTO_LIMIT = 200
_FEED_LIMIT = 60
_REGISTERED: set[str] = set()

_STATE_CLASS = {0: "s-idle", 1: "s-moving", 2: "s-harvest", 3: "s-returning", 4: "s-delivering", 5: "s-blocked"}
_STATE_COLOR = {
    0: "#94a7b9",
    1: "#6bc9ff",
    2: "#f6c768",
    3: "#65e1b6",
    4: "#c3a2ff",
    5: "#fb899a",
}
_EVENT_TONE = {
    "funding": ("FUNDING", "t-spent"),
    "spawn": ("SPAWNED", "t-produced"),
    "assign": ("ASSIGNED", "t-assigned"),
    "move": ("MOVED", "t-moved"),
    "blocked": ("BLOCKED", "t-problem"),
    "harvest_begin": ("HARVEST START", "t-harvested"),
    "harvest": ("HARVESTED", "t-harvested"),
    "return": ("RETURNING", "t-delivered"),
    "arrive": ("ARRIVED", "t-transfer"),
    "deliver": ("DELIVERED", "t-delivered"),
    "idle": ("IDLE", "t-problem"),
}

# Inline SVG keeps the colony usable offline; no icon CDN is involved.
_ICON_PATHS = {
    "logo": '<rect x="3" y="3" width="6.5" height="6.5" rx="1.5"/><rect x="14.5" y="3" width="6.5" height="6.5" rx="1.5"/><rect x="3" y="14.5" width="6.5" height="6.5" rx="1.5"/><rect x="14.5" y="14.5" width="6.5" height="6.5" rx="1.5"/>',
    "play": '<path d="M8 5.2v13.6L18.3 12z" fill="currentColor" stroke="none"/>',
    "pause": '<path d="M8.2 5.5v13M15.8 5.5v13" stroke-width="2.5"/>',
    "step": '<path d="M5 12h13M12 6l6 6-6 6"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "reset": '<path d="M3.5 12a8.5 8.5 0 1 0 2.6-6.1L3 8.7"/><path d="M3 3.5v5.2h5.2"/>',
    "cpu": '<rect x="6.5" y="6.5" width="11" height="11" rx="2"/><rect x="9.5" y="9.5" width="5" height="5" rx=".6"/><path d="M9 2.5v4M15 2.5v4M9 17.5v4M15 17.5v4M2.5 9h4M2.5 15h4M17.5 9h4M17.5 15h4"/>',
    "base": '<path d="m12 3 9 9-9 9-9-9z"/><path d="m12 8 4 4-4 4-4-4z"/>',
    "node": '<path d="m12 2.8 8 4.7v9.4l-8 4.4-8-4.4V7.5z"/><path d="m8 10 4-2.3 4 2.3v4L12 16.3 8 14z"/>',
    "creep": '<circle cx="12" cy="12" r="7.5"/><circle cx="12" cy="12" r="2.6" fill="currentColor" stroke="none"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3"/>',
    "terminal": '<path d="m5 7 5 5-5 5M12.5 17H19"/>',
    "grid": '<path d="M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z"/>',
    "empty": '<circle cx="12" cy="12" r="8"/><path d="M8.5 14.5h7M9 9.5h.01M15 9.5h.01"/>',
}


def _clean(value: object) -> str:
    return html.escape(str(value), quote=True)


def icon(name: str, size: int = 15) -> str:
    if name not in _ICON_PATHS:
        raise KeyError(name)
    fill = 'fill="currentColor" stroke="none"' if name == "logo" else 'fill="none"'
    return (
        f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" {fill} stroke="currentColor" '
        f'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        f"{_ICON_PATHS[name]}</svg>"
    )


def _entity(snapshot: dict[str, Any], selected_id: str | None) -> tuple[str | None, dict[str, Any] | None]:
    if selected_id is None:
        return None, None
    for kind in ("creep", "resource", "base", "controller"):
        if kind == "creep":
            collection = snapshot["creeps"]
        elif kind == "resource":
            collection = snapshot["resources"]
        else:
            collection = [snapshot[kind]]
        for entity in collection:
            if entity["id"] == selected_id:
                return kind, entity
    return None, None


def _entity_position(snapshot: dict[str, Any], selected_id: str | None) -> tuple[int, int] | None:
    kind, entity = _entity(snapshot, selected_id)
    if kind in ("creep", "resource", "base") and entity is not None:
        return int(entity["x"]), int(entity["y"])
    return None


def _topbar(snapshot: dict[str, Any], playing: bool, *, lab_available: bool) -> str:
    back = (
        '<a class="c-backlink" href="/">← RULE LAB</a>'
        if lab_available
        else '<span class="c-backlink">16 × 16 WORLD</span>'
    )
    status = "AUTOPLAY RUNNING" if playing else "RUNTIME ONLINE"
    return (
        '<div class="c-top-inner">'
        '<div class="c-brand">'
        f'<span class="c-logo">{icon("logo", 16)}</span>'
        '<span class="c-wordmark">ORDIVA</span><span class="c-slash">/</span>'
        '<span class="c-product">CREDIT COLONY</span></div>'
        '<div class="c-topmeta">'
        f"{back}"
        '<span class="c-status"><i></i>'
        f"{status}</span>"
        f'<span class="c-tickchip">TICK {snapshot["tick"]:03d}</span>'
        "</div></div>"
    )


def _hero_html() -> str:
    return (
        '<div>'
        '<div class="c-kicker">INTERACTIVE CREDIT ECONOMY</div>'
        '<h1 class="c-title">每一枚 Credit，都有<em>来处与去处</em>。</h1>'
        '<p class="c-sub">Controller 决策、Creep 移动与搬运、资源点库存和 Base 入账，都发生在同一个真实世界。'
        "这里只观察结果；按 <code>Step +1 Tick</code> 让规则继续运转。</p>"
        "</div>"
    )


def _kpis(snapshot: dict[str, Any]) -> str:
    controller, base, economy = snapshot["controller"], snapshot["base"], snapshot["economy"]
    cards = [
        ("WORLD CLOCK", f'{snapshot["tick"]:03d}', "", "atomic ticks", "#67d9e9", "#67d9e9"),
        (
            "GLOBAL CREDIT",
            str(economy["global_credit"]),
            "",
            f'issued {economy["issued_credit"]} · burned {economy["burned"]}',
            "#79e1c0",
            "#79e1c0",
        ),
        (
            "CONTROLLER",
            str(controller["credit"]),
            "",
            f'fleet {controller["creep_count"]} / {controller["creep_limit"]}',
            "#f5c36e",
            "#f5c36e",
        ),
        ("BASE VAULT", str(base["credit"]), "", f'at ({base["x"]}, {base["y"]})', "#c2a4ff", "#c2a4ff"),
        (
            "HARVESTED",
            str(economy["harvested_total"]),
            "",
            f'harvest batches · rate {controller["harvest_rate"]}',
            "#7fbfff",
            "#7fbfff",
        ),
        (
            "DELIVERED",
            str(economy["delivered_total"]),
            "",
            "transferred cargo → Base",
            "#f5b58b",
            "#f5b58b",
        ),
    ]
    out = ['<div class="c-kpis">']
    for label, value, suffix, note, ink, tint in cards:
        out.append(
            f'<div class="ckpi" style="--ink:{ink};--tint:{tint}">'
            f'<div class="ckpi-label">{label}<span>{suffix}</span></div>'
            f'<div class="ckpi-val">{_clean(value)}</div>'
            f'<div class="ckpi-note">{_clean(note)}</div></div>'
        )
    out.append("</div>")
    return "".join(out)


def _map_header(snapshot: dict[str, Any]) -> str:
    return (
        '<div><div class="c-eyebrow">WORLD DATA / LIVE SNAPSHOT</div>'
        f'<h2 class="c-title2">Sector map <span style="color:#4d667e;font:500 9px var(--mono)">'
        f'16 × 16</span></h2></div>'
        '<div style="display:flex;align-items:center;gap:10px">'
        '<span class="c-smallnote">CLICK A CELL<br>TO INSPECT</span></div>'
    )


def _tile_html(snapshot: dict[str, Any], x: int, y: int, selected_id: str | None) -> str:
    creeps = [c for c in snapshot["creeps"] if c["x"] == x and c["y"] == y]
    node = next((n for n in snapshot["resources"] if n["x"] == x and n["y"] == y), None)
    is_base = (snapshot["base"]["x"], snapshot["base"]["y"]) == (x, y)
    parts: list[str] = []
    aria = []
    if is_base:
        parts.append('<span class="base-mark"><b>B</b></span>')
        aria.append("Base vault")
    if node is not None:
        parts.append(f'<span class="node-mark{" empty" if node["credit"] == 0 else ""}"></span>')
        parts.append(f'<span class="node-credit">{node["credit"]}</span>')
        aria.append(f'Resource {node["name"]}, {node["credit"]} Credit')
    if creeps:
        dots = "".join(
            f'<span class="creep-dot {_STATE_CLASS[c["state"]]}" title="{_clean(c["name"])}">'
            f'{c["name"].rsplit("-", 1)[-1].lstrip("0") or "0"}</span>'
            for c in creeps
        )
        parts.append(f'<span class="creep-stack">{dots}</span>')
        aria.append(", ".join(f'{c["name"]} {c["state_label"]}' for c in creeps))
    if not aria:
        aria.append("empty terrain")
    coord = f"{x},{y}"
    return (
        f'<span class="tile-coord">{coord}</span>{"".join(parts)}'
        f'<span style="display:none">{_clean(coord)}: {_clean("; ".join(aria))}</span>'
    )


def _map_footer(snapshot: dict[str, Any]) -> str:
    return (
        '<div class="c-legend">'
        '<span><i class="lg base"></i>BASE</span>'
        '<span><i class="lg node"></i>NODE · CREDIT</span>'
        '<span><i class="lg creep"></i>CREEP</span>'
        '<span style="color:#577187">STATE BY COLOUR →</span></div>'
        '<span class="map-hint">X → EAST  ·  Y ↓ SOUTH  ·  SELECTION STAYS INSPECTABLE</span>'
    )


def _kv(label: str, value: str, *, tone: str = "", wide: bool = False, extra: str = "") -> str:
    classes = "kv wide" if wide else "kv"
    value_class = f"kv-value {tone}".strip()
    return (
        f'<div class="{classes}"><div class="kv-label">{_clean(label)}</div>'
        f'<div class="{value_class}">{value}</div>{extra}</div>'
    )


def _inspector_html(snapshot: dict[str, Any], selected_id: str | None, selected_pos: tuple[int, int] | None = None) -> str:
    kind, entity = _entity(snapshot, selected_id)
    head = (
        '<div class="c-panelhead compact"><div><div class="c-eyebrow">ENTITY INSPECTOR</div>'
        '<h2 class="c-title2">Inside the world</h2></div>'
        '<span class="c-smallnote">READ MODEL<br>DETACHED</span></div>'
    )
    if kind is None or entity is None:
        where = f"Sector ({selected_pos[0]}, {selected_pos[1]})" if selected_pos is not None else "No selection"
        return (
            head
            + f'<div class="insp-body"><div class="insp-empty"><strong>{_clean(where)}</strong>'
            "This tile holds no entity. Coordinates use a zero-based grid; pick a Creep, Node, "
            "Base or the Controller to inspect its real fields.</div></div>"
        )
    if kind == "controller":
        body = (
            state_line("AUTHORITY ROOT", "self-governed", "#67d9e9")
            + '<div class="kv-grid">'
            + _kv("TREASURY", f'{entity["credit"]} <small style="color:#758da4">Credit</small>', tone="amber")
            + _kv("FLEET", f'{entity["creep_count"]} <small style="color:#758da4">/ {entity["creep_limit"]}</small>', tone="cyan")
            + _kv("SPAWN COST", f'{entity["spawn_cost"]} Credit')
            + _kv("HARVEST RATE", f'{entity["harvest_rate"]} / batch', tone="amber")
            + "</div>"
            + '<p class="insp-note">The Controller can read the Base vault, pay for a Creep birth and assign an idle Creep. '
            "Its authority is the real identity in the simulation, not the CSS badge on this page.</p>"
        )
        icon_name, label, tag, title = "cpu", "Controller", "GOVERNANCE", "Controller"
    elif kind == "base":
        owner = entity.get("controller_id") or snapshot["controller"]["id"]
        body = (
            state_line("VAULT · STORES CREDIT", f'({entity["x"]}, {entity["y"]})', "#c2a4ff")
            + '<div class="kv-grid">'
            + _kv("BALANCE", f'{entity["credit"]} <small style="color:#758da4">Credit</small>', tone="violet")
            + _kv("POSITION", f'x {entity["x"]} · y {entity["y"]}')
            + _kv("OWNER", f"<span style='color:#a4c5d6'>Controller</span><br>{_clean(_short_id(owner))}", wide=True)
            + "</div>"
            + '<p class="insp-note">Creep cargo is deposited here by the delivery rule. The vault also funds the Controller '
            "for each new birth; those are internal transfers, not newly issued Credit.</p>"
        )
        icon_name, label, tag, title = "base", "Base", "SETTLEMENT", "Base"
    elif kind == "resource":
        available = entity["credit"] > 0
        color = "#f6c768" if available else "#8999a9"
        body = (
            state_line("AVAILABLE TO HARVEST" if available else "DEPLETED", f'ordinal {entity["ordinal"]}', color)
            + '<div class="kv-grid">'
            + _kv("CREDIT STOCK", f'{entity["credit"]}', tone="amber" if available else "")
            + _kv("POSITION", f'x {entity["x"]} · y {entity["y"]}')
            + _kv("ORDINAL", f'{entity["ordinal"]}')
            + _kv("OWNER", "Controller")
            + "</div>"
            + '<p class="insp-note">Unharvested stock is not yet spendable Credit in the Controller or Base account. '
            "Only a Creep standing on this Node can transfer a harvest batch into cargo.</p>"
        )
        icon_name, label, tag, title = "node", entity["name"], "RESOURCE NODE", "Resource Node"
    else:
        state = entity["state"]
        color = _STATE_COLOR[state]
        target = entity.get("current_task")
        if target:
            if target["kind"] == "resource":
                node_name = next((n["name"] for n in snapshot["resources"] if n["id"] == target["node"]), target["node"])
                task_text = f'{node_name} → ({target["x"]}, {target["y"]})'
            else:
                task_text = f'Base → ({target["x"]}, {target["y"]})'
        else:
            task_text = "none — awaiting Controller"
        capacity = max(1, int(entity["capacity"]))
        percent = max(0, min(100, round(int(entity["inventory"]) * 100 / capacity)))
        cargo_bar = f'<div class="cargo-track"><span class="cargo-fill" style="width:{percent}%"></span></div>'
        body = (
            state_line(entity["state_label"].replace("_", " ").upper(), f'state {state}', color)
            + '<div class="kv-grid">'
            + _kv("CARGO", f'{entity["inventory"]} <small style="color:#758da4">/ {entity["capacity"]}</small>', tone="amber", wide=True, extra=cargo_bar)
            + _kv("POSITION", f'({entity["x"]}, {entity["y"]})')
            + _kv("CREATED", f'tick {entity["creation_tick"]}')
            + _kv("CURRENT TASK", _clean(task_text), tone="cyan", wide=True)
            + _kv("CONTROLLER", _clean(entity["controller_id"]), wide=True)
            + "</div>"
            + '<p class="insp-note">Position, cargo and task are committed by one Tick, after the three phases finish. '
            "A harvested batch leaves the Node before it reaches Base; watch the conservation figures above.</p>"
        )
        icon_name, label, tag, title = "creep", entity["name"], "AGENT", "Creep"
    return (
        head
        + f'<div class="insp-body"><div class="insp-title-row"><span class="entity-icon">{icon(icon_name, 15)}</span>'
        f'<div><div class="insp-name">{_clean(label)}</div><div class="insp-type">{_clean(title)}</div></div>'
        f'<span class="insp-kind">{tag}</span></div>'
        f'<div class="insp-uuid"><span>UUID</span>{_clean(entity["id"])}</div>'
        f"{body}</div>"
    )


def state_line(label: str, right: str, color: str) -> str:
    return (
        f'<div class="state-line" style="--state:{color}"><i></i><strong>{_clean(label)}</strong>'
        f"<small>{_clean(right)}</small></div>"
    )


def _short_id(identifier: str) -> str:
    return identifier if len(identifier) <= 14 else identifier.split("-", 1)[0] + "…"


def _roster_header(snapshot: dict[str, Any]) -> str:
    total = 6 + len(snapshot["creeps"])
    return (
        '<div class="c-panelhead compact"><div><div class="c-eyebrow">INSPECT BY IDENTITY</div>'
        '<h2 class="c-title2">Entity index</h2></div>'
        f'<span class="c-smallnote">{total} ENTITIES<br>{len(snapshot["creeps"])} CREEP{"S" if len(snapshot["creeps"]) != 1 else ""} BORN</span></div>'
    )


def _roster_row_html(kind: str, entity: dict[str, Any]) -> str:
    if kind == "creep":
        color = _STATE_COLOR[entity["state"]]
        state = entity["state_label"].replace("_", " ").upper()
        return (
            f'<span class="rdot" style="--state:{color}"></span>'
            f'<span class="rname">{_clean(entity["name"])}</span>'
            f'<span class="rid">{_clean(_short_id(entity["id"]))}</span>'
            f'<span class="rstate" style="--state:{color}">{_clean(state)}</span>'
        )
    labels = {
        "controller": ("cpu", "#67d9e9", f'TREASURY {entity.get("credit", 0)}'),
        "base": ("base", "#c2a4ff", f'VAULT {entity.get("credit", 0)}'),
        "resource": ("node", "#f6c768" if entity.get("credit", 0) > 0 else "#8999a9", f'STOCK {entity.get("credit", 0)}'),
    }
    icon_name, color, state = labels[kind]
    return (
        f'<span class="entity-icon" style="width:20px;height:20px;border-radius:5px">{icon(icon_name, 11)}</span>'
        f'<span class="rname">{_clean(entity["name"])}</span>'
        f'<span class="rid">{_clean(_short_id(entity["id"]))}</span>'
        f'<span class="rstate" style="--state:{color}">{state}</span>'
    )


def _feed_html(snapshot: dict[str, Any], events: list[dict[str, Any]], total_events: int) -> str:
    header = (
        '<div class="c-panelhead"><div><div class="c-eyebrow">TRACE / NEWEST FIRST</div>'
        '<h2 class="c-title2">Event stream</h2></div>'
        f'<div class="c-feed-total"><strong>{len(events):02d} SHOWN</strong><span>OF {total_events} RECORDED</span></div></div>'
    )
    if not events:
        return (
            header
            + '<div class="c-feed is-empty"><div class="cempty"><span class="cempty-orb">'
            + icon("empty", 17)
            + '</span><strong>The colony is waiting.</strong><span>Press Step +1 Tick. The Controller will decide whether it can afford a birth, '
            "and the first event will appear here.</span></div></div>"
            + '<div class="c-foot">NEWEST FIRST · COMMITTED TICKS ONLY</div>'
        )
    names = {c["id"]: c["name"] for c in snapshot["creeps"]}
    nodes = {r["id"]: r["name"] for r in snapshot["resources"]}
    rows = []
    for event in events:
        kind = event.get("kind", "unknown")
        label, tone = _EVENT_TONE.get(kind, (str(kind).replace("_", " ").upper(), ""))
        entity_name = "TREASURY"
        if event.get("node_id") in nodes and kind in ("harvest_begin", "harvest", "blocked"):
            entity_name = f'{names.get(event.get("entity_id"), "CREEP")} · {nodes[event["node_id"]]}'
        elif event.get("entity_id") in names:
            entity_name = names[event["entity_id"]].upper()
        rows.append(
            f'<div class="cevent {tone}"><span class="ctick">{event.get("tick", 0):03d}</span>'
            f'<div class="cebody"><div class="cehead"><span class="ckind">{_clean(label)}</span>'
            f'<span class="centity">{_clean(entity_name)}</span></div>'
            f'<div class="ctext">{_clean(event.get("text", ""))}</div></div></div>'
        )
    return (
        header
        + f'<div class="c-feed">{"".join(rows)}</div>'
        + f'<div class="c-foot">NEWEST FIRST · LATEST {len(events)} / {total_events} · TICK 000 IS BIRTH/PAYMENT</div>'
    )


def _colony_page(path: str) -> None:
    ui.add_head_html(f"<style>{_CSS}</style>")
    state: dict[str, Any] = {
        "colony": create_colony(),
        "selected_id": None,
        "selected_pos": None,
        "playing": False,
        "zoom": _DEFAULT_ZOOM,
    }
    state["selected_id"] = state["colony"].controller.id

    def refresh() -> None:
        page.refresh()

    def snapshot() -> dict[str, Any]:
        return state["colony"].snapshot()

    def select_entity(entity_id: str) -> None:
        state["selected_id"] = entity_id
        state["selected_pos"] = _entity_position(snapshot(), entity_id)
        refresh()

    def select_tile(x: int, y: int) -> None:
        snap = snapshot()
        creep = next((c for c in snap["creeps"] if (c["x"], c["y"]) == (x, y)), None)
        node = next((n for n in snap["resources"] if (n["x"], n["y"]) == (x, y)), None)
        if creep is not None:
            entity_id = creep["id"]
        elif node is not None:
            entity_id = node["id"]
        elif (snap["base"]["x"], snap["base"]["y"]) == (x, y):
            entity_id = snap["base"]["id"]
        else:
            entity_id = None
        state["selected_id"], state["selected_pos"] = entity_id, (x, y)
        refresh()

    def advance(ticks: int) -> None:
        try:
            state["colony"].advance(ticks)
        except OrdError as exc:
            state["playing"] = False
            ui.notify(f"Tick 回滚，世界没有推进：{exc}", type="negative")
        refresh()

    def toggle_play() -> None:
        state["playing"] = not state["playing"]
        refresh()

    def reset_world() -> None:
        state["playing"] = False
        state["colony"] = create_colony()
        state["selected_id"] = state["colony"].controller.id
        state["selected_pos"] = None
        state["zoom"] = _DEFAULT_ZOOM
        refresh()

    def change_zoom(delta: int) -> None:
        state["zoom"] = max(0, min(len(_ZOOM_SIZES) - 1, state["zoom"] + delta))
        refresh()

    def auto_tick() -> None:
        if not state["playing"]:
            return
        if state["colony"].tick >= _AUTO_LIMIT:
            state["playing"] = False
            ui.notify(f"Autoplay paused at Tick {_AUTO_LIMIT}. You can still Step or Reset.", type="info")
            refresh()
            return
        advance(1)

    def raw_button(classes: str, handler, inner: str) -> None:
        with ui.element("button").classes(classes).on("click", handler):
            ui.html(inner, sanitize=False)

    @ui.refreshable
    def page() -> None:
        snap = snapshot()
        colony: ColonyRuntime = state["colony"]
        events = colony.events(_FEED_LIMIT)
        playing = bool(state["playing"])
        selected_id = state["selected_id"]
        selected_pos = _entity_position(snap, selected_id) if selected_id is not None else state["selected_pos"]
        tile_px = _ZOOM_SIZES[state["zoom"]]
        with ui.column().classes("c-root"):
            ui.html(_topbar(snap, playing, lab_available=path != "/"), tag="header", sanitize=False).classes("c-topbar")
            with ui.element("main").classes("c-main"):
                with ui.element("div").classes("c-hero"):
                    ui.html(_hero_html(), sanitize=False)
                    with ui.element("div").classes("c-controls"):
                        raw_button(
                            "cbtn running" if playing else "cbtn",
                            toggle_play,
                            icon("pause" if playing else "play", 12)
                            + f'<span>{"Pause autoplay" if playing else "Autoplay"}</span>',
                        )
                        raw_button("cbtn primary", lambda: advance(1), icon("step", 12) + "<span>Step +1 Tick</span>")
                        raw_button("cbtn", lambda: advance(5), icon("plus", 11) + "<span>+5 Ticks</span>")
                        raw_button("cbtn ghost", reset_world, icon("reset", 12) + "<span>Reset</span>")
                ui.html(_kpis(snap), sanitize=False)
                with ui.element("div").classes("c-workbench"):
                    with ui.element("section").classes("c-panel c-map-panel"):
                        with ui.element("div").classes("c-panelhead"):
                            ui.html(_map_header(snap), sanitize=False)
                            with ui.element("div").classes("c-zoom"):
                                raw_button("", lambda: change_zoom(-1), "−")
                                ui.html(f"<output>{tile_px}</output>", sanitize=False)
                                raw_button("", lambda: change_zoom(1), "+")
                        with ui.element("div").classes("c-viewport"):
                            with ui.element("div").classes("c-grid").style(f"--tile: {tile_px}px"):
                                for y in range(snap["map_height"]):
                                    for x in range(snap["map_width"]):
                                        classes = "ctile"
                                        if selected_pos == (x, y):
                                            classes += " selected"
                                        if (snap["base"]["x"], snap["base"]["y"]) == (x, y):
                                            classes += " is-base"
                                        if any(n["x"] == x and n["y"] == y for n in snap["resources"]):
                                            classes += " is-resource"
                                        raw_button(
                                            classes,
                                            lambda sx=x, sy=y: select_tile(sx, sy),
                                            _tile_html(snap, x, y, selected_id),
                                        )
                        ui.html(_map_footer(snap), sanitize=False).classes("c-mapfooter")
                    with ui.element("div").classes("c-middle"):
                        with ui.element("section").classes("c-panel"):
                            ui.html(_inspector_html(snap, selected_id, selected_pos), sanitize=False)
                        with ui.element("section").classes("c-panel"):
                            ui.html(_roster_header(snap), sanitize=False)
                            fixed: list[tuple[str, dict[str, Any]]] = [("controller", snap["controller"]), ("base", snap["base"])]
                            fixed.extend(("resource", node) for node in snap["resources"])
                            with ui.element("div").classes("roster-list"):
                                for kind, entity in fixed:
                                    classes = "rrow selected" if entity["id"] == selected_id else "rrow"
                                    raw_button(classes, lambda eid=entity["id"]: select_entity(eid), _roster_row_html(kind, entity))
                                ui.html('<div class="roster-sep"></div>', sanitize=False)
                                if not snap["creeps"]:
                                    ui.html(
                                        '<div class="roster-empty">No Creeps yet. The Controller will produce the first one '
                                        "only when its treasury can pay the birth cost.</div>",
                                        sanitize=False,
                                    )
                                for creep in snap["creeps"]:
                                    classes = "rrow selected" if creep["id"] == selected_id else "rrow"
                                    raw_button(classes, lambda eid=creep["id"]: select_entity(eid), _roster_row_html("creep", creep))
                    ui.html(_feed_html(snap, events, len(colony.trace)), sanitize=False).classes("c-panel c-feed-panel")
                with ui.element("div").classes("c-footbar"):
                    ui.html(
                        "<span>ONE SHARED WORLD PER TAB · SIMULATION COMMITTED BEFORE THE PICTURE IS REDRAWN</span>"
                        + (
                            '<span><a href="/">← Nine-cell laboratory</a></span>'
                            if path != "/"
                            else "<span>ORDIVA / CREDIT COLONY</span>"
                        ),
                        sanitize=False,
                    ).classes("c-footrow")

    page()
    ui.timer(_AUTO_INTERVAL, auto_tick)


def register_colony_page(path: str = "/colony") -> None:
    """Register the isolated colony view; never imports the nine-cell app."""

    if path in _REGISTERED:
        return

    @ui.page(path, title="Ordiva // Credit Colony", dark=True)
    def colony_view() -> None:
        _colony_page(path)

    _REGISTERED.add(path)


def launch(*, host: str = "127.0.0.1", port: int = 8080, show: bool = True, reload: bool = False) -> None:
    register_colony_page("/")
    ui.run(
        host=host,
        port=port,
        title="Ordiva // Credit Colony",
        dark=True,
        show=show,
        reload=reload,
        language="zh-CN",
    )


__all__ = ["launch", "register_colony_page"]
