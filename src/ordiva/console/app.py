"""NiceGUI presentation layer for the Ordiva rule laboratory.

The console is intentionally a *view*: every world mutation goes through the
same Runtime calls used by the CLI.  Each browser tab owns one ``WorldSession``
so two tabs can inspect different experiments without sharing mutable state.

Redrawing the page only reads non-activating previews.  Selecting a cell is an
explicit observation and is therefore the only map interaction that can make a
lazy cell catch up.
"""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any

from nicegui import ui

from .session import (
    PRESET_ORDER,
    PRESETS,
    EventView,
    Preset,
    WorldSession,
    describe_event,
    format_bool_expr,
    format_int_expr,
    format_module_action,
)
from ..core.errors import OrdError

_CSS = (Path(__file__).parent / "assets" / "console.css").read_text(encoding="utf-8")
_AUTO_LIMIT = 100
_FEED_LIMIT = 80

# Deliberately inline SVG: no icon CDN, font download or internet access needed.
_ICON_PATHS: dict[str, str] = {
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.3v5.1l3.4 2"/>',
    "energy": '<path d="M13 2.5 5.5 13h5.4l-.4 8.5L18.5 11h-5.5z"/>',
    "shield": '<path d="M12 3 5 6v5.2c0 4.2 2.7 7.9 7 9.3 4.3-1.4 7-5.1 7-9.3V6z"/><path d="m8.8 11.7 2.2 2.2 4.2-4.5"/>',
    "cpu": '<rect x="6.5" y="6.5" width="11" height="11" rx="2"/><rect x="9.5" y="9.5" width="5" height="5" rx=".6"/><path d="M9 2.5v4M15 2.5v4M9 17.5v4M15 17.5v4M2.5 9h4M2.5 15h4M17.5 9h4M17.5 15h4"/>',
    "play": '<path d="M8 5.2v13.6L18.3 12z" fill="currentColor" stroke="none"/>',
    "pause": '<path d="M8.2 5.5v13M15.8 5.5v13" stroke-width="2.5"/>',
    "step": '<path d="M5 12h13M12 6l6 6-6 6"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "reset": '<path d="M3.5 12a8.5 8.5 0 1 0 2.6-6.1L3 8.7"/><path d="M3 3.5v5.2h5.2"/>',
    "eye": '<path d="M2.5 12S6 6.1 12 6.1 21.5 12 21.5 12 18 17.9 12 17.9 2.5 12 2.5 12Z"/><circle cx="12" cy="12" r="2.5"/>',
    "layers": '<path d="m12 3 9 5-9 5-9-5z"/><path d="m3.5 12.5 8.5 4.7 8.5-4.7M3.5 16.6l8.5 4.7 8.5-4.7"/>',
    "scan": '<path d="M4 8V5.5A1.5 1.5 0 0 1 5.5 4H8M16 4h2.5A1.5 1.5 0 0 1 20 5.5V8M20 16v2.5a1.5 1.5 0 0 1-1.5 1.5H16M8 20H5.5A1.5 1.5 0 0 1 4 18.5V16"/><circle cx="12" cy="12" r="2.6"/>',
    "terminal": '<path d="m5 7 5 5-5 5M12.5 17H19"/>',
    "cursor": '<path d="m6 3.5 11.5 7.6-5.1 1.3L10 17.8z"/>',
    "wake": '<circle cx="12" cy="12" r="3.1"/><path d="M12 3v2.6M12 18.4V21M3 12h2.6M18.4 12H21M5.6 5.6l1.9 1.9M16.5 16.5l1.9 1.9M18.4 5.6l-1.9 1.9M7.5 16.5l-1.9 1.9"/>',
    "moon": '<path d="M19.5 14.3A8 8 0 0 1 9.7 4.5a8.1 8.1 0 1 0 9.8 9.8z"/>',
    "bolt": '<path d="M13 2.5 5.5 13h5.4l-.4 8.5L18.5 11h-5.5z"/>',
    "arrow": '<path d="M5 12h13M13 7l5 5-5 5"/>',
}
_ICON_NAMES = frozenset(_ICON_PATHS)


def icon(name: str, size: int = 16, stroke: float = 1.7) -> str:
    """Return a small, stroke-based inline icon."""

    if name not in _ICON_NAMES:
        raise KeyError(name)
    return (
        f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
        f'stroke="currentColor" stroke-width="{stroke}" stroke-linecap="round" '
        f'stroke-linejoin="round" aria-hidden="true">{_ICON_PATHS[name]}</svg>'
    )


def _clean(text: object) -> str:
    return html.escape(str(text), quote=True)


def _tone_class(tone: str) -> str:
    return {
        "applied": "t-applied",
        "blocked": "t-blocked",
        "warning": "t-blocked",
        "exempt": "t-exempt",
        "stale": "t-stale",
        "awake": "t-awake",
        "idle": "t-idle",
        "protocol": "t-protocol",
        "alert": "t-alert",
        "energy": "t-energy",
        "lazy": "t-lazy",
    }.get(tone, "t-neutral")


# ------------------------------------------------------------------ derived UI state


def _cell_status(session: WorldSession, cell_id: int) -> tuple[str, str]:
    """Return (short status label, tone) from the latest persisted evidence."""

    preview = session.preview(cell_id)
    if preview.pending_ticks > 0:
        return f"STALE −{preview.pending_ticks}", "stale"
    event = session.latest_cell_event(cell_id)
    if event is not None:
        if event.kind == "rule.applied":
            delta = int(event.data.get("delta", 0))
            if event.data.get("exempt_from_t3"):
                return f"EXEMPT {delta:+d}", "exempt"
            return f"APPLIED {delta:+d}", "applied"
        if event.kind == "rule.rejected":
            if event.data.get("reason") == "out_of_range":
                return "REJECTED", "blocked"
            return "BLOCKED", "blocked"
    if session.lazy:
        return ("AWAKE", "awake") if cell_id in session.awake else ("SLEEPING", "idle")
    return "READY", "idle"


def _progress(value: int, maximum: int | None) -> float:
    if maximum is None or maximum <= 0:
        return 0.0
    return max(0.0, min(100.0, 100.0 * value / maximum))


def _energy_flows(session: WorldSession) -> tuple[int, int]:
    charged = sum(
        int(event.data["amount"])
        for event in session.runtime.trace
        if event.kind == "protocol.charged"
    )
    generated = sum(
        int(event.data["amount"])
        for event in session.runtime.trace
        if event.kind == "energy.generated"
    )
    return charged, generated


def _sparkline(values: list[int]) -> str:
    """Tiny inline SVG trend line, scaled to its own observed range."""

    width, height, pad = 102, 30, 3.5
    if not values:
        values = [0]
    lo, hi = min(values), max(values)
    span = hi - lo
    count = len(values)

    def point(index: int, value: int) -> tuple[float, float]:
        x = pad + (index * (width - 2 * pad) / max(1, count - 1))
        ratio = 0.5 if span == 0 else (value - lo) / span
        y = height - pad - ratio * (height - 2 * pad)
        return x, y

    coords = [point(index, value) for index, value in enumerate(values)]
    points = " ".join(f"{x:.1f},{y:.1f}" for x, y in coords)
    first_x, last_x = coords[0][0], coords[-1][0]
    area = f"{first_x:.1f},{height - pad:.1f} {points} {last_x:.1f},{height - pad:.1f}"
    tip_x, tip_y = coords[-1]
    return (
        f'<svg class="spark" viewBox="0 0 {width} {height}" role="img" aria-label="Energy balance trend">'
        f'<polygon class="area" points="{area}"/>'
        f'<polyline class="line" points="{points}"/>'
        f'<circle class="tip" cx="{tip_x:.1f}" cy="{tip_y:.1f}" r="2.3"/>'
        "</svg>"
    )


# -------------------------------------------------------------------- HTML fragments


def _topbar(session: WorldSession) -> str:
    return (
        '<div class="topbar-inner">'
        '<div class="brand">'
        '<span class="brand-glyph" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i></span>'
        '<span class="brand-name">ORDIVA</span><span class="brand-slash">/</span>'
        '<span class="brand-sub">WORLD CONSOLE</span></div>'
        '<div class="top-meta">'
        '<a class="top-link" href="/colony">CREDIT COLONY <span aria-hidden="true">↗</span></a>'
        '<span class="meta-chip">RULE LABORATORY</span>'
        '<span class="online"><span class="pulse-dot"></span>RUNTIME ONLINE</span>'
        f'<span class="top-tick">TICK <b>{session.tick:03d}</b></span>'
        "</div></div>"
    )


def _hero(session: WorldSession) -> str:
    return (
        '<div class="hero-copy">'
        '<div class="eyebrow"><span class="eyebrow-line"></span>INTERACTIVE RULE LABORATORY</div>'
        '<h1>世界在<span class="grad">规则</span>中运行。</h1>'
        "<p>每个数值的变化，都是一次受约束的 T1 求值。观察嵌套规则如何塑造世界，而不越过 Runtime。</p>"
        "</div>"
    )


def _preset_intro() -> str:
    return "<strong>EXPERIMENTS</strong><small>选择场景会重置世界</small>"


def _short_preset_note(preset: Preset) -> str:
    return {
        "defense": "约束绑定写入者",
        "exempt": "T4 任命者豁免",
        "lazy": "惰性局部环境",
    }[preset.id]


def _policy_note(session: WorldSession) -> str:
    if session.policy == "t4_appointee_exempt":
        return "T4 任命的 T1 不受 T3 协议约束。"
    return "T3 约束同样作用于 T4 任命的 T1。"


def _doctrine(session: WorldSession) -> str:
    return (
        f'<span class="doctrine-icon">{icon("layers", 15)}</span>'
        '<span class="doctrine-copy">'
        '<span class="doctrine-label">CONFLICT DOCTRINE</span>'
        f'<span class="doctrine-code">{_clean(session.policy)}</span>'
        f'<span class="doctrine-note">{_policy_note(session)}</span>'
        "</span>"
    )


def _kpis(session: WorldSession) -> str:
    tick = session.tick
    lazy = session.lazy
    accounts = session.energy_accounts
    reserve = sum(accounts.values())
    charged, generated = _energy_flows(session)
    if tick == 0:
        planned_cost = sum(p.cost_per_tick for p in session.protocols())
        planned_gain = sum(g.amount for g in session.runtime.scenario.generators)
        flow = (
            f'<span class="neg">T3 −{planned_cost}/tick</span>'
            '<span class="dot-sep"></span>'
            f'<span class="pos">T4 +{planned_gain}/tick</span>'
        )
        flow_label = "planned flow"
    else:
        flow = (
            f'<span class="neg">T3 −{charged}</span>'
            '<span class="dot-sep"></span>'
            f'<span class="pos">T4 +{generated}</span>'
        )
        flow_label = "live flow"
    account_label = " + ".join(_clean(name) for name in accounts) or "no account"
    reserve_trend = [sum(point.values()) for point in session.energy_history]

    protocols = session.protocols()
    active = sum(1 for protocol in protocols if protocol.enabled)
    if not protocols:
        protocol_value, protocol_cls, protocol_card = "NONE", "", "sky"
        protocol_pill = '<span class="mini-pill">IDLE</span>'
        protocol_foot = "此世界没有配置 T3 防御协议"
    elif active == len(protocols):
        first = protocols[0]
        protocol_value, protocol_cls, protocol_card = "ACTIVE", "", "sky"
        protocol_pill = '<span class="mini-pill">PROTECTED</span>'
        protocol_foot = (
            f"<b>{_clean(first.id)}</b><span class=\"dot-sep\"></span>"
            f"−{first.cost_per_tick} energy / Tick · 余额继续付费"
        )
    elif active == 0:
        first = protocols[0]
        protocol_value, protocol_cls, protocol_card = "LAPSED", "", "rose"
        protocol_pill = '<span class="mini-pill lapsed">UNFUNDED</span>'
        protocol_foot = (
            f"<b>{_clean(first.id)}</b><span class=\"dot-sep\"></span>"
            "余额不足 · 协议约束已解除"
        )
    else:
        protocol_value, protocol_cls, protocol_card = "PARTIAL", "", "sky"
        protocol_pill = f'<span class="mini-pill">PROTECTED {active}/{len(protocols)}</span>'
        protocol_foot = f"{active} / {len(protocols)} 个 T3 协议仍在持续付费"

    stats = session.stats()
    evaluations = stats.get("rule_evaluations", 0)
    applied = stats.get("rules_applied", 0)
    rejected = stats.get("rules_rejected", 0)
    mode_sub = "惰性补算 · 仅唤醒 / 观测的格子求值" if lazy else "9 个局部环境逐 Tick 同步求值"

    return (
        '<section class="kpi-grid" aria-label="World metrics">'
        # World clock
        '<article class="kpi cyan">'
        f'<div class="kpi-head"><span class="kpi-label">WORLD CLOCK</span><span class="kpi-icon">{icon("clock", 15)}</span></div>'
        f'<div class="kpi-main"><div class="kpi-value">{tick:02d}<span class="unit">/ TICK</span></div>'
        f'<span class="mini-pill{" lazy" if lazy else ""}">{"LAZY" if lazy else "EAGER"}</span></div>'
        f'<div class="kpi-foot">{mode_sub}</div>'
        "</article>"
        # Energy account
        '<article class="kpi gold">'
        f'<div class="kpi-head"><span class="kpi-label">ENERGY RESERVE</span><span class="kpi-icon">{icon("energy", 15)}</span></div>'
        f'<div class="kpi-main"><div class="kpi-value">{reserve}<span class="unit">ENERGY</span></div>{_sparkline(reserve_trend)}</div>'
        f'<div class="kpi-foot"><b>{account_label}</b><span class="dot-sep"></span>{flow}'
        f'<span class="unit">· {flow_label}</span></div>'
        "</article>"
        # T3 protocol
        f'<article class="kpi {protocol_card}">'
        f'<div class="kpi-head"><span class="kpi-label">DEFENSE PROTOCOL</span><span class="kpi-icon">{icon("shield", 15)}</span></div>'
        f'<div class="kpi-main"><div class="kpi-value status">{protocol_value}</div>{protocol_pill}</div>'
        f'<div class="kpi-foot">{protocol_foot}</div>'
        "</article>"
        # Runtime work
        '<article class="kpi violet">'
        f'<div class="kpi-head"><span class="kpi-label">RULE EVALUATIONS</span><span class="kpi-icon">{icon("cpu", 15)}</span></div>'
        f'<div class="kpi-main"><div class="kpi-value">{evaluations}</div><span class="mini-pill">RUNTIME WORK</span></div>'
        f'<div class="kpi-foot"><span class="ratio"><span class="pos">applied {applied}</span></span>'
        f'<span class="dot-sep"></span><span class="ratio"><span class="neg">rejected {rejected}</span></span></div>'
        "</article>"
        "</section>"
    )


def _world_head(session: WorldSession) -> str:
    return (
        '<div class="panel-head">'
        f'<div class="panel-title"><span class="panel-icon">{icon("eye", 15)}</span>'
        "<div><h2>WORLD MAP</h2><p>3 × 3 局部环境 · 点击格子选择并观测</p></div></div>"
        '<div class="head-meta"><b>9</b> CELLS <span class="dot-sep"></span> T4 → T3 → T1</div>'
        "</div>"
    )


def _tile_inner(session: WorldSession, cell_id: int, label: str, tone: str) -> str:
    preview = session.preview(cell_id)
    items = list(preview.variables.items())
    if not items:
        return (
            f'<div class="tile-top"><span class="tile-id">CELL <b>{cell_id:02d}</b></span>'
            f'<span class="tile-state">{_clean(label)}</span></div>'
            '<div class="tile-mid"><div class="tile-var">EMPTY</div>'
            '<div class="tile-value">—</div></div>'
            '<div class="tile-bottom"><div class="tile-op">No variables in this environment</div></div>'
        )
    variable, value = items[0]
    maximum = session.max_value(variable)
    percent = _progress(value, maximum)
    module = session.module_for(cell_id, variable)
    if module is not None:
        chip = f'<span class="tile-mod">{icon("bolt", 10)}T1 · {_clean(module.id)}</span>'
        action = format_module_action(module)
        # Keep the tile compact: show the right-hand side of the rule.
        op_text = f"{'+' if module.operation == 'add' else '='}{format_int_expr(module.operand)}"
    else:
        chip = '<span class="tile-mod">NO T1 BOUND</span>'
        op_text = "unbound"
    cap = f'<span class="cap">/ {maximum}</span>' if maximum is not None else ""
    return (
        '<div class="tile-top">'
        f'<span class="tile-id">CELL <b>{cell_id:02d}</b></span>'
        f'<span class="tile-state">{_clean(label)}</span>'
        "</div>"
        '<div class="tile-mid">'
        f'<div class="tile-var">{_clean(variable)}</div>'
        f'<div class="tile-value">{value}{cap}</div>'
        "</div>"
        '<div class="tile-bottom">'
        f'<div class="tile-bar"><i style="width:{percent:.1f}%"></i></div>'
        f'<div class="tile-foot">{chip}<span class="tile-op">{_clean(op_text)}</span></div>'
        "</div>"
    )


def _map_footer(session: WorldSession) -> str:
    hint = "点击格子 = 观测，并触发惰性补算" if session.lazy else "点击格子查看绑定的 T1 与局部状态"
    return (
        '<div class="map-footer">'
        '<div class="legend">'
        '<span><i class="applied"></i>APPLIED</span>'
        '<span><i class="blocked"></i>BLOCKED</span>'
        '<span><i class="stale"></i>STALE</span>'
        '<span><i class="awake"></i>AWAKE</span>'
        "</div>"
        f'<div class="map-hint">{icon("cursor", 11)}{hint}</div>'
        "</div>"
    )


def _rule_code(module) -> str:
    condition = _clean(format_bool_expr(module.condition))
    operand = _clean(format_int_expr(module.operand))
    target = _clean(module.target)
    operator = "+=" if module.operation == "add" else "="
    return (
        f'<span class="kw">when</span>  {condition}\n'
        f'<span class="kw">{target}</span> <span class="op">{operator}</span> <span class="num">{operand}</span>'
    )


def _inspector(session: WorldSession) -> str:
    cell_id = session.selected_cell
    preview = session.preview(cell_id)
    label, tone = _cell_status(session, cell_id)
    items = list(preview.variables.items())
    variable, value = items[0] if items else ("—", 0)
    maximum = session.max_value(variable) if items else None
    percent = _progress(value, maximum)
    cap = f'<span class="cap">/ {maximum}</span>' if maximum is not None else ""
    progress_html = f'<div class="inspect-progress"><i style="width:{percent:.1f}%"></i></div>' if maximum is not None else ""

    appointments = session.cell_appointments(cell_id)
    appointment = next((a for a in appointments if a.variable == variable), None)
    module = session.module_for(cell_id, variable)
    appointed = appointment.appointed_by if appointment is not None else "—"

    if module is not None and appointment is not None:
        policy_class = " exempt" if session.policy == "t4_appointee_exempt" else ""
        if session.policy == "t4_appointee_exempt":
            policy_text = "<b>任命者豁免：</b>T3 的冻结约束不适用于这条由 T4 任命的 T1。"
        else:
            policy_text = "<b>约束绑定写入者：</b>即使由 T4 任命，这条 T1 仍须服从已生效的 T3 协议。"
        rule_html = (
            '<div class="rule-card">'
            '<div class="rule-top"><span class="rule-label">T1 / VARIABLE-BOUND RULE</span>'
            f'<span class="appoint-tag">{_clean(appointed)} APPOINTED</span></div>'
            '<div class="rule-name-row">'
            f'<span class="rule-name">{_clean(module.id)}</span>'
            f'<span class="rule-bind">{_clean(appointment.binding_id)}</span></div>'
            f'<div class="rule-code">{_rule_code(module)}</div>'
            f'<div class="rule-note">只绑定变量 <b>{_clean(module.target)}</b>。每次执行由 <b>Runtime</b> 使用 Tick 快照与当前约束统一裁定。</div>'
            f'<div class="rule-policy{policy_class}"><i></i><span>{policy_text}</span></div>'
            "</div>"
        )
    else:
        rule_html = (
            '<div class="rule-card rule-empty">'
            '<div class="rule-top"><span class="rule-label">T1 / VARIABLE-BOUND RULE</span></div>'
            '<div class="rule-name-row"><span class="rule-name">未绑定规则</span></div>'
            '<div class="rule-note">此变量没有 T1。没有 T1 的变量完全合法，其值只会由初始化或其它合法写入改变。</div>'
            "</div>"
        )

    lazy_html = ""
    if session.lazy:
        if preview.pending_ticks > 0:
            state_cls, state_label = "t-stale", "STALE"
            text = (
                f"落后 {preview.pending_ticks} 个 Tick。选中此格会触发 Runtime 按历史扣费记录补算；"
                "仅仅重绘监控面板不会推进时间。"
            )
        elif cell_id in session.awake:
            state_cls, state_label = "t-awake", "AWAKE"
            text = "已加入唤醒集：之后的每个 Tick 都会随世界一起求值，局部环境保持同步。"
        else:
            state_cls, state_label = "t-synced", "SYNCED"
            text = (
                f"已同步到 Tick {preview.last_synced_tick:02d}。休眠格只在被观测时补算，"
                "不会自动追赶世界。"
            )
        lazy_html = (
            f'<div class="lazy-box"><strong class="{state_cls}">{state_label}</strong>{text}</div>'
        )

    pending_class = ' class="t-stale"' if preview.pending_ticks > 0 else ""
    extra_html = ""
    if len(items) > 1:
        extra = "".join(
            f'<span><b>{_clean(name)}</b> {item_value} / {session.max_value(name) if session.max_value(name) is not None else "∞"}</span>'
            for name, item_value in items[1:]
        )
        extra_html = f'<div class="inspect-extra">ALSO IN THIS CELL {extra}</div>'

    return (
        '<div class="panel-head">'
        f'<div class="panel-title"><span class="panel-icon">{icon("scan", 15)}</span>'
        "<div><h2>CELL INSPECTOR</h2><p>局部环境与绑定规则</p></div></div>"
        f'<div class="head-meta">CELL <b>{cell_id:02d}</b></div>'
        "</div>"
        '<div class="inspect-body">'
        '<div class="inspect-hero">'
        '<div class="inspect-hero-main">'
        f'<div class="inspect-var-label">{_clean(str(variable).upper())} / LOCAL VALUE</div>'
        f'<div class="inspect-value">{value}{cap}</div>{progress_html}'
        "</div>"
        '<div class="inspect-side">'
        f'<span class="status-pill {_tone_class(tone)}">{_clean(label)}</span>'
        "</div></div>"
        '<div class="inspect-facts">'
        f'<div class="fact"><label>SYNCED AT</label><b>T{preview.last_synced_tick:02d}</b></div>'
        f'<div class="fact"><label>PENDING</label><b{pending_class}>{preview.pending_ticks} Ticks</b></div>'
        f'<div class="fact"><label>APPOINTED BY</label><b>{_clean(appointed)}</b></div>'
        "</div>"
        f"{extra_html}{rule_html}{lazy_html}"
        "</div>"
    )


def _authority() -> str:
    nodes = (
        ("T4", "APPOINTS"),
        ("T3", "CONSTRAINS"),
        ("T1", "COMPUTES"),
        ("RT", "COMMITS"),
    )
    arrows = '<span class="auth-arrow">→</span>'
    return (
        '<div class="authority-label">AUTHORITY PATH</div>'
        '<div class="authority-flow">'
        + arrows.join(
            f'<div class="auth-node"><b>{name}</b><small>{verb}</small></div>' for name, verb in nodes
        )
        + "</div>"
    )


def _event_row(event: EventView) -> str:
    tone = _tone_class(event.tone)
    return (
        f'<div class="event-row {tone}">'
        '<span class="event-rail"></span>'
        '<div class="event-body">'
        f'<div class="event-meta"><span class="event-tick">T{event.tick:02d}</span>'
        f'<span class="event-label">{_clean(event.label)}</span></div>'
        f'<div class="event-msg">{_clean(event.message)}</div>'
        '</div>'
        f'<span class="event-seq">#{event.seq:03d}</span>'
        "</div>"
    )


def _feed(session: WorldSession) -> str:
    total = len(session.runtime.trace)
    shown = session.events(limit=_FEED_LIMIT) if total else []
    if shown:
        body = '<div class="feed-list">' + "".join(_event_row(event) for event in shown) + "</div>"
        if total > len(shown):
            foot_text = f"LATEST {len(shown)} / {total} EVENTS"
        else:
            first_seq = shown[-1].seq if shown else 0
            foot_text = f"SEQ {first_seq:03d}–{shown[0].seq:03d}" if first_seq != shown[0].seq else f"SEQ {shown[0].seq:03d}"
        foot = (
            '<div class="feed-foot"><span>NEWEST FIRST</span>'
            f"<span>{foot_text}</span></div>"
        )
    else:
        body = (
            '<div class="event-empty">'
            f'<div class="empty-orb">{icon("terminal", 19)}</div>'
            "<strong>The world is quiet.</strong>"
            "<span>推进一个 Tick，观察 Runtime 如何裁定每一条 T1 规则。</span>"
            "</div>"
        )
        foot = ""
    return (
        '<div class="feed-inner">'
        '<div class="panel-head">'
        f'<div class="panel-title"><span class="panel-icon">{icon("terminal", 15)}</span>'
        "<div><h2>EVENT STREAM</h2><p>Runtime 裁定记录 · 最新在前</p></div></div>"
        f'<div class="feed-head-count">{total}<small>EVENTS</small></div>'
        "</div>"
        f"{body}{foot}</div>"
    )


# --------------------------------------------------------------------------- page


@ui.page("/", title="Ordiva // World Console", dark=True)
def world_console() -> None:
    """Register the single-page console; each client receives its own session."""

    ui.add_head_html(f"<style>{_CSS}</style>")
    session = WorldSession()
    control: dict[str, Any] = {"playing": False}

    def refresh() -> None:
        console.refresh()

    def pause() -> None:
        control["playing"] = False

    def select_cell(cell_id: int) -> None:
        try:
            session.observe(cell_id)
        except OrdError as exc:  # defensive: bad scenario state should not kill the page
            ui.notify(str(exc), type="negative")
        refresh()

    def step(ticks: int) -> None:
        try:
            session.step(ticks)
        except OrdError as exc:
            ui.notify(str(exc), type="negative")
        refresh()

    def toggle_play() -> None:
        control["playing"] = not control["playing"]
        refresh()

    def reset_world(preset_id: str | None = None) -> None:
        pause()
        try:
            session.reset(preset_id)
        except OrdError as exc:
            ui.notify(str(exc), type="negative")
        refresh()

    def toggle_wake() -> None:
        session.toggle_awake(session.selected_cell)
        refresh()

    def auto_tick() -> None:
        if not control["playing"]:
            return
        if session.tick >= _AUTO_LIMIT:
            pause()
            ui.notify(f"自动推进已在 Tick {_AUTO_LIMIT} 暂停，以免无界积累事件。", type="info")
            refresh()
            return
        try:
            session.step(1)
        except OrdError as exc:
            pause()
            ui.notify(str(exc), type="negative")
        refresh()

    def raw_button(classes: str, handler, inner: str) -> None:
        """A real <button> with custom content (keyboard-accessible)."""

        with ui.element("button").classes(classes).on("click", handler):
            ui.html(inner, sanitize=False)

    @ui.refreshable
    def console() -> None:
        with ui.column().classes("ord-root"):
            ui.html(_topbar(session), tag="header", sanitize=False).classes("topbar")

            with ui.element("main").classes("ord-main"):
                # ------------------------------------------------------ hero
                with ui.element("div").classes("hero-row"):
                    ui.html(_hero(session), sanitize=False)
                    with ui.element("div").classes("hero-controls"):
                        playing = bool(control["playing"])
                        raw_button(
                            "ctl playing" if playing else "ctl",
                            toggle_play,
                            icon("pause" if playing else "play", 14)
                            + f'<span>{"Pause" if playing else "Autoplay"}</span>',
                        )
                        raw_button(
                            "ctl primary",
                            lambda: step(1),
                            icon("step", 14) + "<span>Step +1 Tick</span>",
                        )
                        raw_button(
                            "ctl",
                            lambda: step(5),
                            icon("plus", 13) + "<span>+5 Ticks</span>",
                        )
                        raw_button(
                            "ctl ghost",
                            lambda: reset_world(),
                            icon("reset", 13) + "<span>Reset</span>",
                        )

                # -------------------------------------------- experiment switch
                with ui.element("div").classes("preset-bar"):
                    ui.html(_preset_intro(), sanitize=False).classes("preset-intro")
                    for preset in (PRESETS[key] for key in PRESET_ORDER):
                        active = preset.id == session.preset_id
                        classes = "preset-tab active" if active else "preset-tab"
                        raw_button(
                            classes,
                            lambda preset_id=preset.id: reset_world(preset_id),
                            f'<span class="preset-num">{preset.number}</span>'
                            '<span class="preset-copy">'
                            f"<strong>{_clean(preset.title)}</strong>"
                            f"<small>{_clean(_short_preset_note(preset))}</small>"
                            "</span>",
                        )
                    ui.html(_doctrine(session), sanitize=False).classes("doctrine")

                # -------------------------------------------------- overview KPIs
                ui.html(_kpis(session), sanitize=False).classes("fill")

                # ----------------------------------------------------- workbench
                with ui.element("div").classes("workbench"):
                    with ui.element("section").classes("panel world-panel"):
                        ui.html(_world_head(session), sanitize=False).classes("fill")
                        with ui.element("div").classes("world-grid"):
                            for cell_id in range(len(session.runtime.peek_cells())):
                                label, tone = _cell_status(session, cell_id)
                                classes = f"cell-tile tone-{tone}"
                                if cell_id == session.selected_cell:
                                    classes += " selected"
                                raw_button(
                                    classes,
                                    lambda cid=cell_id: select_cell(cid),
                                    _tile_inner(session, cell_id, label, tone),
                                )
                        ui.html(_map_footer(session), sanitize=False).classes("fill")

                    with ui.element("section").classes("panel inspector"):
                        ui.html(_inspector(session), sanitize=False).classes("fill")
                        if session.lazy:
                            awake = session.selected_cell in session.awake
                            wake_label = "让它休眠 · 移出唤醒集" if awake else "保持唤醒 · 加入唤醒集"
                            with ui.element("div").classes("wake-wrap"):
                                raw_button(
                                    "wake-btn awake" if awake else "wake-btn",
                                    toggle_wake,
                                    icon("moon" if awake else "wake", 14)
                                    + f"<span>{wake_label}</span>",
                                )
                        ui.html(_authority(), sanitize=False).classes("authority")

                    ui.html(_feed(session), sanitize=False).classes("panel feed-panel")

    console()
    ui.timer(0.9, auto_tick)


def launch(*, host: str = "127.0.0.1", port: int = 8080, show: bool = True, reload: bool = False) -> None:
    """Start the NiceGUI development server for the Ordiva console."""

    from ..sim.gui import register_colony_page

    register_colony_page("/colony")
    ui.run(
        host=host,
        port=port,
        title="Ordiva // World Console",
        dark=True,
        show=show,
        reload=reload,
        language="zh-CN",
    )


__all__ = ["launch", "world_console", "icon"]
