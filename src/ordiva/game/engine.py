"""Deterministic, transactional engine for Ordiva v1.2.

The engine is the authority for every action in the GUI, tests and simulated
multiplayer world.  A model response is only a proposal: it cannot commit a
variable, move a unit or spend quota without passing this module.
"""

from __future__ import annotations

import json
import os
import random
import re
import time
import uuid
from collections import deque
from copy import deepcopy
from fractions import Fraction
from functools import wraps
from pathlib import Path
from typing import Any, Callable

from . import dsl
from .defs import (
    RECIPE_DEFAULTS, RESOURCE_DEFAULTS, RULES_VERSION, T2_DEFS, WORLD_FORMAT,
    frac, recipe_error, recipe_valuation,
)
from .presets import collector_card, preset_catalog

COLLECT_FEE = 1
MOVE_FEE = 1
DELIVER_FEE = 1
ATTACK_FEE = 1
BREAK_FEE = 1
HANDOFF_FEE = 1
TRANSFER_FEE = 1
INVADE_FEE = 1
PRODUCE_ACTION_FEE = 1
T3_MAINTENANCE = 2
T3_INTERCEPT_FEE = 3
DEFAULT_START_CREDIT = 8
MAX_EVENTS = 800
MAX_HOST_LOG = 800

DEFAULT_CARDS = {
    "collector": "preset.collector.composite",
    "raider": "preset.attack",
    "guardian": "preset.guard",
    "wall": "preset.building.wall",
    "tower": "preset.building.tower",
    "vault": "preset.building.vault",
}


def _json_default(value: Any) -> Any:
    """Keep exact numeric recipe metadata readable in saved worlds."""
    if isinstance(value, Fraction):
        return str(value)
    if isinstance(value, (set, frozenset, tuple)):
        return list(value)
    if isinstance(value, Path):
        return str(value)
    raise TypeError(f"{type(value).__name__} is not JSON serializable")


class GameError(Exception):
    """A rejected transaction, normally with no mutation.

    ``committed`` is reserved for an independent defence that succeeded while
    the attacking request was rejected (a paid pre-interception).  Callers
    must persist that defence, but still report the attack as rejected.
    """

    def __init__(self, code: str, message: str, *, committed: bool = False, **details: Any):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details
        self.committed = bool(committed)

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "details": self.details}


def _cell_key(x: int, y: int) -> str:
    return f"{int(x)},{int(y)}"


def _parse_cell_key(key: str) -> tuple[int, int]:
    a, b = key.split(",")
    return int(a), int(b)


def _valid_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _atomic(method: Callable[..., Any]) -> Callable[..., Any]:
    """Roll back a rejected engine action, including nested DSL execution.

    A successful paid pre-interception is an independent defensive action;
    its GameError is explicitly marked ``committed`` so it is retained.
    """
    @wraps(method)
    def wrapper(self: "WorldEngine", *args: Any, **kwargs: Any) -> Any:
        before = deepcopy(self.world)
        try:
            result = method(self, *args, **kwargs)
            # Bounds are not just an input check on the first write.  Fees,
            # upkeep, deliveries and card programs can all take the last unit
            # out of a bucket, so every successful public mutation is checked
            # as a whole and rolled back if any bucket is illegal afterwards.
            self._assert_stock_bounds()
            return result
        except GameError as exc:
            if not exc.committed:
                self.world = before
            raise
        except BaseException:
            self.world = before
            raise
    return wrapper


class WorldEngine:
    """One loaded world.  All public commands are serialized by the caller's
    single-process lock; every method validates before committing.
    """

    def __init__(self, world: dict[str, Any], *, storage_path: str | os.PathLike | None = None):
        if not isinstance(world, dict) or world.get("format") != WORLD_FORMAT:
            raise GameError("bad-world", "不是 Ordiva v1.2 世界存档")
        self.world = world
        self.storage_path = Path(storage_path) if storage_path else None
        # Read-only loader metadata.  It is never serialized into the world,
        # but lets a caller persist a successful compatibility cleanup.
        self.load_migrations: list[dict[str, Any]] = []
        # Deliberately runtime-only: a Host secret can never enter a save,
        # exported evidence, player view or LAN response.
        self.host_settings: dict[str, Any] = {
            "endpoint": "", "api_key": "", "model": "", "timeout": 12.0,
            "connected": None, "last_check": "",
        }
        self.last_error: dict[str, Any] | None = None

    # ------------------------------------------------------------------ ids/log
    def _next_id(self, prefix: str) -> str:
        n = int(self.world.get("counter", 0)) + 1
        self.world["counter"] = n
        return f"{prefix}.{n}"

    def _event(self, event_kind: str, message: str, *, actor: str | None = None,
               owner: str | None = None, public: bool = False, **data: Any) -> dict[str, Any]:
        reserved = {"seq", "tick", "kind", "message", "actor", "owner", "public"}
        conflict = reserved.intersection(data)
        if conflict:
            raise GameError("event-field-conflict", f"事件附加字段不能覆盖保留名：{', '.join(sorted(conflict))}")
        ev = {
            "seq": int(self.world.get("event_seq", 0)) + 1, "tick": int(self.world["tick"]),
            "kind": event_kind, "message": message, "actor": actor, "owner": owner,
            "public": bool(public), **deepcopy(data),
        }
        self.world["event_seq"] = ev["seq"]
        self.world["events"].append(ev)
        if len(self.world["events"]) > MAX_EVENTS:
            self.world["events"] = self.world["events"][-MAX_EVENTS:]
        # A public ledger row carries no secret; an owner row is shown only to
        # that player.  T4-only debug rows are not in public ledger at all.
        self.world["ledger"].append(deepcopy(ev))
        if len(self.world["ledger"]) > MAX_EVENTS * 2:
            self.world["ledger"] = self.world["ledger"][-MAX_EVENTS * 2:]
        return ev

    def _host_log(self, player: str, event_kind: str, delta: int, balance: int, **data: Any) -> None:
        self.world["host_ledger"].append({
            "tick": self.world["tick"], "player": player, "kind": event_kind,
            "delta": int(delta), "balance": int(balance), **data,
        })
        if len(self.world["host_ledger"]) > MAX_HOST_LOG:
            self.world["host_ledger"] = self.world["host_ledger"][-MAX_HOST_LOG:]

    def _player(self, player: str) -> dict[str, Any]:
        if player not in self.world["hosts"]:
            raise GameError("unknown-player", f"世界中没有玩家 {player}")
        return self.world["hosts"][player]

    # ---------------------------------------------------------------- lifecycle
    @property
    def tick(self) -> int:
        return int(self.world["tick"])

    @property
    def world_id(self) -> str:
        return self.world["world_id"]

    def to_dict(self) -> dict[str, Any]:
        return deepcopy(self.world)

    def save(self, path: str | os.PathLike | None = None) -> str:
        target = Path(path) if path else self.storage_path
        if target is None:
            raise GameError("no-save-path", "未指定存档路径")
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(target.suffix + ".tmp")
        payload = json.dumps(self.world, ensure_ascii=False, indent=1, default=_json_default)
        with tmp.open("w", encoding="utf-8") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, target)
        self.storage_path = target
        return str(target)

    # ------------------------------------------------------------------ helpers
    def _rooms(self) -> list[dict[str, Any]]:
        return self.world["rooms"]

    def room_at(self, x: int, y: int) -> dict[str, Any] | None:
        for room in self._rooms():
            if room["x"] <= x < room["x"] + room["w"] and room["y"] <= y < room["y"] + room["h"]:
                return room
        return None

    def _require_in_room(self, x: int, y: int) -> dict[str, Any]:
        room = self.room_at(x, y)
        if room is None:
            raise GameError("out-of-world", f"({x},{y}) 不在任何已知房间内")
        return room

    def _unit(self, unit_id: str) -> dict[str, Any]:
        unit = self.world["units"].get(unit_id)
        if unit is None or not unit.get("alive", False):
            raise GameError("no-unit", f"实体 {unit_id} 不存在或已摧毁")
        return unit

    def _t3(self, t3_id: str) -> dict[str, Any]:
        t3 = self.world["t3s"].get(t3_id)
        if t3 is None:
            raise GameError("no-t3", f"没有 T3 本体 {t3_id}")
        return t3

    def _owner_t3(self, player: str, near_x: int | None = None, near_y: int | None = None) -> dict[str, Any]:
        cands = [t for t in self.world["t3s"].values() if t["owner"] == player]
        if not cands:
            raise GameError("no-t3", f"玩家 {player} 在此世界没有 T3 本体")
        if near_x is not None and near_y is not None:
            cands.sort(key=lambda t: (abs(t["x"] - near_x) + abs(t["y"] - near_y), t["id"]))
        else:
            cands.sort(key=lambda t: t["id"])
        return cands[0]

    def _ground(self, x: int, y: int) -> dict[str, int]:
        return self.world["inventories"].setdefault("cell:" + _cell_key(x, y), {})

    def _unit_at(self, x: int, y: int, *, ignore: str | None = None) -> dict[str, Any] | None:
        uid = self.world["occ"].get(_cell_key(x, y))
        if uid and uid != ignore:
            u = self.world["units"].get(uid)
            if u and u.get("alive"):
                return u
        return None

    def _t3_at(self, x: int, y: int, *, enemy_of: str | None = None, active_only: bool = False) -> dict[str, Any] | None:
        cands = [t for t in self.world["t3s"].values() if t["x"] == x and t["y"] == y]
        if enemy_of is not None:
            cands = [t for t in cands if t["owner"] != enemy_of]
        if active_only:
            cands = [t for t in cands if t.get("active", True)]
        return sorted(cands, key=lambda t: t["id"])[0] if cands else None

    def _source(self, source_id: str) -> dict[str, Any]:
        for s in self.world["sources"]:
            if s["id"] == source_id:
                return s
        raise GameError("no-source", f"没有来源 {source_id}")

    def _visible_sources_for(self, unit: dict[str, Any]) -> list[dict[str, Any]]:
        return [s for s in self.world["sources"] if self._cell_visible(unit, s["x"], s["y"])]

    def _nearest_source(self, unit: dict[str, Any]) -> dict[str, Any] | None:
        ss = self.world["sources"]
        if not ss:
            return None
        return sorted(ss, key=lambda s: (abs(s["x"] - unit["x"]) + abs(s["y"] - unit["y"]), s["id"]))[0]

    def _blocked(self, x: int, y: int, *, ignore_unit: str | None = None) -> bool:
        if self.room_at(x, y) is None:
            return True
        if self._get_cell_var_by_name("obstacle.durability", x, y) > 0:
            return True
        u = self._unit_at(x, y, ignore=ignore_unit)
        return u is not None

    def _bresenham(self, x0: int, y0: int, x1: int, y1: int) -> list[tuple[int, int]]:
        pts: list[tuple[int, int]] = []
        dx, dy = abs(x1 - x0), abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx - dy
        x, y = x0, y0
        while True:
            pts.append((x, y))
            if x == x1 and y == y1:
                break
            e2 = 2 * err
            if e2 > -dy:
                err -= dy
                x += sx
            if e2 < dx:
                err += dx
                y += sy
        return pts

    def has_los(self, x0: int, y0: int, x1: int, y1: int) -> bool:
        pts = self._bresenham(x0, y0, x1, y1)
        for x, y in pts[1:-1]:
            if self._get_cell_var_by_name("obstacle.durability", x, y) > 0:
                return False
            u = self._unit_at(x, y)
            if u is not None and u["kind"] == "wall":
                return False
        return True

    def _vision_radius(self, entity: dict[str, Any]) -> int:
        if entity.get("scope_kind") == "t3" or entity.get("is_t3"):
            return int(entity.get("vision", 3))
        return int(entity.get("vision", 3))

    def _cell_visible(self, viewer: dict[str, Any], x: int, y: int) -> bool:
        dx, dy = abs(viewer["x"] - x), abs(viewer["y"] - y)
        if dx + dy > self._vision_radius(viewer):
            return False
        # An obstacle cell is perceived (so it can be targeted) only from a
        # clear line to it.  A wall T2 is itself visible if it is in range.
        return self.has_los(viewer["x"], viewer["y"], x, y)

    def _t3_viewer(self, t3: dict[str, Any]) -> dict[str, Any]:
        return {"x": t3["x"], "y": t3["y"], "vision": 3, "scope_kind": "t3"}

    def _observers_for_player(self, player: str) -> list[dict[str, Any]]:
        obs: list[dict[str, Any]] = []
        for u in self.world["units"].values():
            if u.get("alive") and u["owner"] == player:
                obs.append(u)
        for t in self.world["t3s"].values():
            if t["owner"] == player and t.get("active", True):
                obs.append(self._t3_viewer(t))
        return obs

    def _observer_cells(self, player: str) -> set[tuple[int, int]]:
        out: set[tuple[int, int]] = set()
        for ob in self._observers_for_player(player):
            r = self._vision_radius(ob)
            for x in range(ob["x"] - r, ob["x"] + r + 1):
                for y in range(ob["y"] - r, ob["y"] + r + 1):
                    if self.room_at(x, y) is not None and self._cell_visible(ob, x, y):
                        out.add((x, y))
        return out

    # ------------------------------------------------------------ variables
    def _var_def(self, var_id: str) -> dict[str, Any] | None:
        for v in self.world["vars"]:
            if v["id"] == var_id:
                return v
        return None

    def _var_def_by_name(self, name: str) -> dict[str, Any] | None:
        for v in self.world["vars"]:
            if v["name"] == name:
                return v
        return None

    def _get_cell_var_by_name(self, name: str, x: int, y: int) -> Any:
        v = self._var_def_by_name(name)
        if v is None:
            return 0
        return self._cell_var_value(v, x, y)

    def _cell_var_value(self, v: dict[str, Any], x: int, y: int) -> Any:
        if v["name"] == "tick":
            return self.tick
        if v.get("scope") == "global":
            return self.world["var_values"].get(v["id"], v.get("default"))
        vals = self.world["var_values"].get(v["id"], {})
        return vals.get(_cell_key(x, y), v.get("default"))

    def read_variable(self, var_id_or_name: str, x: int | None = None, y: int | None = None,
                      *, actor: str = "dev", allow_hidden: bool = False) -> dict[str, Any]:
        """Read with explicit values for 0, undefined and denied.

        ``tick`` is never shadowed: both the reserved name and its T1V id are
        refused to ordinary readers regardless of the requested cell/layer.
        """

        name = var_id_or_name.split("var.", 1)[-1] if var_id_or_name.startswith("var.") else var_id_or_name
        if name == "tick" or var_id_or_name in ("tick", "var.tick"):
            allowed = allow_hidden or actor in ("T4", "dev")
            if not allowed:
                return {"status": "denied", "error": "tick 只读且角色不可见；隐藏读取不会返回替代值或历史值。"}
            return {"status": "value", "value": self.tick, "readonly": True, "owner": "T4"}
        v = self._var_def(var_id_or_name) or self._var_def_by_name(var_id_or_name)
        if v is None:
            return {"status": "undefined", "error": f"变量 {var_id_or_name} 未定义"}
        if v.get("scope") in ("cell", "t4_body") and (x is None or y is None):
            return {"status": "undefined", "error": "逐格变量需要坐标"}
        val = self._cell_var_value(v, x or 0, y or 0)
        return {
            "status": "zero" if val == 0 else "value", "value": val, "var_id": v["id"],
            "name": v["name"], "owner": v.get("owner", "T4"), "default": v.get("default"),
            "lo": v.get("lo"), "hi": v.get("hi"), "source": v.get("origin", "内在定义"),
        }

    def list_variables(self) -> list[dict[str, Any]]:
        return deepcopy(self.world["vars"])

    # --------------------------------------------------------- host & cards
    def _host(self, player: str) -> dict[str, Any]:
        return self._player(player)

    def _check_host(self, player: str, fee: int, kind: str) -> dict[str, Any]:
        h = self._host(player)
        if h["quota"] < fee:
            raise GameError(
                "host-quota", f"Host 额度不足：{kind} 需要 {fee}，现有 {h['quota']}，缺 {fee - h['quota']}。已装卡仍可运行。",
                need=fee, have=h["quota"], short=fee - h["quota"],
            )
        return h

    def _spend_host(self, player: str, fee: int, kind: str, *, card_id: str = "",
                    request_id: str = "", detail: str = "") -> None:
        h = self._check_host(player, fee, kind)
        h["quota"] -= fee
        self._host_log(player, kind, -fee, h["quota"], card_id=card_id, request_id=request_id, detail=detail)

    def _host_regenerate(self) -> None:
        for player, h in sorted(self.world["hosts"].items()):
            if h["quota"] < h["max"]:
                add = min(h["regen_amount"], h["max"] - h["quota"])
                h["quota"] += add
                self._host_log(player, "host-refill", add, h["quota"])

    def card_versions(self, card_id: str) -> list[dict[str, Any]]:
        return deepcopy(self.world["card_versions"].get(card_id, []))

    def get_card(self, card_id: str, version: int | None = None) -> dict[str, Any]:
        vs = self.world["card_versions"].get(card_id, [])
        if not vs:
            raise GameError("no-card", f"没有卡片 {card_id}")
        if version is None:
            return deepcopy(vs[-1])
        for c in vs:
            if c["version"] == version:
                return deepcopy(c)
        raise GameError("no-version", f"卡片 {card_id} 没有版本 {version}")

    @_atomic
    def store_card(self, raw: dict[str, Any], *, owner: str = "public", keep_version: int | None = None) -> dict[str, Any]:
        """Publish a validated version.  Old versions are never overwritten."""

        card = dsl.validate_card(raw)
        card["owner"] = owner
        existing = self.world["card_versions"].get(card["id"], [])
        if keep_version is not None:
            if any(c["version"] == keep_version for c in existing):
                raise GameError("version-exists", "补丁版本号已存在，不能覆盖历史")
            card["version"] = keep_version
        elif existing:
            card["version"] = max(c["version"] for c in existing) + 1
        else:
            card["version"] = 1
        if not existing:
            self.world["card_versions"][card["id"]] = []
        self.world["card_versions"][card["id"]].append(card)
        return deepcopy(card)

    def _card_visible_to(self, card: dict[str, Any], player: str) -> bool:
        return card.get("owner", "public") == "public" or card.get("owner") == player

    def visible_cards(self, player: str) -> list[dict[str, Any]]:
        out = []
        for cid in sorted(self.world["card_versions"]):
            heads = [c for c in self.world["card_versions"][cid] if self._card_visible_to(c, player)]
            if heads:
                out.append(deepcopy(heads[-1]))
        return out

    def install_preset_library(self) -> None:
        for c in preset_catalog():
            raw = deepcopy(c)
            raw.pop("owner", None)
            self.store_card(raw, owner="public")

    # ----------------------------------------------------------- source schedule
    def _cell_credit(self, x: int, y: int) -> int:
        return int(self._ground(x, y).get("credit", 0))

    def _resource(self, name: str) -> dict[str, Any]:
        r = self.world["resources"].get(name)
        if r is None or not r.get("registered"):
            raise GameError("unregistered-resource", f"资源 {name} 尚未注册")
        return r

    def _settle_source(self, src: dict[str, Any], upto: int) -> None:
        """Apply issuance at each elapsed period event independently.

        Capacity is checked against the ground bucket at the exact event.
        Events are never summed before clipping, and a withdrawal between
        events is visible to the next event.
        """

        period = int(src.get("period", 0))
        amount = int(src.get("issue_amount", 0))
        last = int(src.get("last_settled_tick", 0))
        upto = int(upto)
        if period <= 0 or amount <= 0 or upto <= last:
            src["last_settled_tick"] = max(last, upto)
            return
        first_n = last // period + 1
        last_n = upto // period
        for n in range(first_n, last_n + 1):
            at = n * period
            inv = self._ground(src["x"], src["y"])
            resource = self._resource("credit")
            cur = int(inv.get("credit", 0))
            free = int(resource["hi"]) - 1 - cur
            actual = max(0, min(amount, free))
            if actual > 0:
                inv["credit"] = cur + actual
                src.setdefault("cumulative_issued", 0)
                src["cumulative_issued"] += actual
                self._event(
                    "issuance", f"负熵点 {src['id']} 在 tick {at} 实发 {actual}（拟发 {amount}，合法空位 {free}）",
                    actor="T4", public=False, source=src["id"], scheduled_tick=at,
                    proposed=amount, issued=actual, free=free, balance_after=cur + actual,
                    ground={"before": cur, "after": cur + actual},
                )
            else:
                self._event(
                    "issuance-skipped", f"负熵点 {src['id']} 在 tick {at} 已满，本期不发行",
                    actor="T4", public=False, source=src["id"], scheduled_tick=at,
                    proposed=amount, issued=0, free=free, balance_after=cur,
                )
        src["last_settled_tick"] = upto

    def _refresh_source_observers(self, *, settle: bool = True) -> None:
        active_players = []
        for player in sorted(self.world["hosts"]):
            active_players.append((player, self._observer_cells(player)))
        for s in self.world["sources"]:
            obs = [p for p, cells in active_players if (s["x"], s["y"]) in cells]
            s["observers"] = obs
            if obs and settle:
                self._settle_source(s, self.tick)

    @_atomic
    def wake_source(self, source_id: str) -> dict[str, Any]:
        """Explicit observation/wakeup for tests and the T4 inspector."""

        s = self._source(source_id)
        before = self._cell_credit(s["x"], s["y"])
        self._settle_source(s, self.tick)
        return {"source": source_id, "tick": self.tick, "before": before,
                "after": self._cell_credit(s["x"], s["y"]), "last_settled_tick": s["last_settled_tick"]}

    def set_source_schedule(self, source_id: str, issue_amount: int, period: int) -> None:
        if not _valid_int(issue_amount) or issue_amount < 0 or not _valid_int(period) or period < 0:
            raise GameError("bad-source-schedule", "发行量和周期必须为非负整数")
        s = self._source(source_id)
        s["issue_amount"] = issue_amount
        s["period"] = period

    # ------------------------------------------------------------- add helpers
    def _add_inventory_delta(self, bucket: str, resource: str, delta: int) -> tuple[int, int]:
        inv = self.world["inventories"].setdefault(bucket, {})
        before = int(inv.get(resource, 0))
        after = before + int(delta)
        if after == 0 and resource != "credit":
            inv.pop(resource, None)
        else:
            inv[resource] = after
        return before, after

    def _cargo_total(self, unit: dict[str, Any]) -> int:
        return sum(int(v) for v in unit.get("cargo", {}).values())

    def _cargo_add(self, unit: dict[str, Any], resource: str, delta: int) -> tuple[int, int]:
        r = self._resource(resource)
        cargo = unit.setdefault("cargo", {})
        before = int(cargo.get(resource, 0))
        after = before + int(delta)
        hi = int(r["hi"])
        lo = int(r["lo"])
        if after < lo or after >= hi:
            raise GameError("inventory-bounds", f"{unit['id']} 随身 {resource} 余额 {after} 不在 [{lo},{hi}) 内")
        total_after = self._cargo_total(unit) + int(delta)
        if total_after > int(unit.get("capacity", 0)):
            raise GameError("capacity", f"{unit['id']} 容量不足：需要 {total_after}，容量 {unit['capacity']}")
        if after == 0:
            cargo.pop(resource, None)
        else:
            cargo[resource] = after
        return before, after

    def _ground_add(self, x: int, y: int, resource: str, delta: int) -> tuple[int, int]:
        r = self._resource(resource)
        inv = self._ground(x, y)
        before = int(inv.get(resource, 0))
        after = before + int(delta)
        if after < int(r["lo"]) or after >= int(r["hi"]):
            raise GameError(
                "inventory-bounds", f"地面 {resource} 余额 {after} 越界，合法区间为 [{r['lo']},{r['hi']})",
                resource=resource, before=before, after=after, lo=r["lo"], hi=r["hi"],
            )
        inv[resource] = after
        return before, after

    def _pay_wallet(self, unit: dict[str, Any], amount: int, reason: str) -> None:
        if amount <= 0:
            return
        have = int(unit.get("wallet", 0))
        if have < amount:
            raise GameError("insufficient-fee", f"{unit['id']} 支付「{reason}」需要 {amount} credit，钱包只有 {have}，缺 {amount - have}；整笔失败。",
                            need=amount, have=have, short=amount - have)
        unit["wallet"] = have - amount

    def _in_range(self, a: dict[str, Any], target: dict[str, Any]) -> bool:
        dist = abs(a["x"] - target["x"]) + abs(a["y"] - target["y"])
        if target.get("is_t3") or target in self.world["t3s"].values():
            return dist == 1
        return 1 <= dist <= int(a.get("range", 1))

    def _choose_target(self, unit: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        """Return nearest visible hostile T2, else hostile active T3."""

        hostile: list[dict[str, Any]] = []
        for other in self.world["units"].values():
            if other.get("alive") and other["owner"] != unit["owner"] and self._cell_visible(unit, other["x"], other["y"]):
                hostile.append(other)
        if hostile:
            hostile.sort(key=lambda t: (abs(t["x"] - unit["x"]) + abs(t["y"] - unit["y"]), t["id"]))
            t = hostile[0]
            return t, {"kind": "t2", "id": t["id"], "x": t["x"], "y": t["y"], "hp": t["hp"]}
        t3s = []
        for t in self.world["t3s"].values():
            if t["owner"] != unit["owner"] and t.get("active", True) and self._cell_visible(unit, t["x"], t["y"]):
                t3s.append(t)
        if t3s:
            t3s.sort(key=lambda t: (abs(t["x"] - unit["x"]) + abs(t["y"] - unit["y"]), t["id"]))
            t = t3s[0]
            return t, {"kind": "t3", "id": t["id"], "x": t["x"], "y": t["y"], "hp": 1}
        return None, None

    def _target_ctx(self, unit: dict[str, Any], target_obj: dict[str, Any] | None, target_meta: dict[str, Any] | None) -> dict[str, Any]:
        if target_obj is None or target_meta is None:
            return {"visible": False, "in_range": False, "in_los": False, "distance": 9999,
                    "hostile": False, "hp": 0, "kind": "none"}
        dist = abs(target_obj["x"] - unit["x"]) + abs(target_obj["y"] - unit["y"])
        return {
            "visible": self._cell_visible(unit, target_obj["x"], target_obj["y"]), "in_range": self._in_range(unit, target_obj),
            "in_los": self.has_los(unit["x"], unit["y"], target_obj["x"], target_obj["y"]),
            "distance": dist, "hostile": target_obj["owner"] != unit["owner"],
            "hp": target_obj.get("hp", 1), "kind": target_meta["kind"],
        }

    def _source_ctx(self, unit: dict[str, Any], src: dict[str, Any] | None, *, reveal: bool = False) -> dict[str, Any]:
        if src is None:
            return {"at": False, "distance": 9999, "available": -1, "known": False, "negentropy": 0}
        vis = reveal or self._cell_visible(unit, src["x"], src["y"])
        return {
            "at": unit["x"] == src["x"] and unit["y"] == src["y"], "distance": abs(src["x"] - unit["x"]) + abs(src["y"] - unit["y"]),
            "available": self._cell_credit(src["x"], src["y"]) if vis else -1, "known": vis,
            "negentropy": 1 if vis else 0, "id": src["id"],
        }

    def unit_context(self, unit: dict[str, Any], card: dict[str, Any], target_obj: dict[str, Any] | None = None,
                     target_meta: dict[str, Any] | None = None, *, reveal_source: bool = False) -> dict[str, Any]:
        params = card.get("params", {})
        core = self._owner_t3(unit["owner"], unit["x"], unit["y"])
        src = self._nearest_source(unit)
        g = self._ground(core["x"], core["y"])
        own_core_viewer = {"x": core["x"], "y": core["y"], "vision": 100, "kind": "core"}
        hostile_near = False
        guard_radius = int(params.get("guard_radius", 3))
        for other in self.world["units"].values():
            if other.get("alive") and other["owner"] != unit["owner"]:
                if abs(other["x"] - core["x"]) + abs(other["y"] - core["y"]) <= guard_radius and self._cell_visible(unit, other["x"], other["y"]):
                    hostile_near = True
                    break
        ctx: dict[str, Any] = {
            "tick": self.tick, "threshold": int(params.get("threshold", 0)),
            "target_amount": int(params.get("target_amount", params.get("threshold", 0))),
            "reserve": int(params.get("reserve", 0)),
            "empty_return": bool(params.get("empty_return", False)),
            "min_wallet": int(params.get("min_wallet", 0)),
            "self": {
                "carry": int(unit["cargo"].get("credit", 0)),
                "carry_credit": int(unit["cargo"].get("credit", 0)),
                "credit": int(unit["wallet"]), "wallet": int(unit["wallet"]),
                "capacity": int(unit["capacity"]), "intent": unit.get("intent", "gather"),
                "hp": int(unit["hp"]), "max_hp": int(unit["max_hp"]), "kind": unit["kind"],
                "x": unit["x"], "y": unit["y"],
                "at_source": unit["x"] == src["x"] and unit["y"] == src["y"] if src else False,
                "at_core": unit["x"] == core["x"] and unit["y"] == core["y"],
                "in_range": self._in_range(unit, target_obj) if target_obj is not None else False,
                "room": self.room_at(unit["x"], unit["y"])["id"],
            },
            "core": {
                "credit": int(g.get("credit", 0)), "at": unit["x"] == core["x"] and unit["y"] == core["y"],
                "distance": abs(core["x"] - unit["x"]) + abs(core["y"] - unit["y"]),
                "wood": int(g.get("wood", 0)), "stone": int(g.get("stone", 0)), "plank": int(g.get("plank", 0)),
                "hostile_near": hostile_near, "stock_credit": self._cargo_total(unit),
            },
            "source": self._source_ctx(unit, src, reveal=reveal_source),
            "target": self._target_ctx(unit, target_obj, target_meta),
            "room": {"cells": len(self._observer_cells(unit["owner"])), "owner_id": core["id"]},
            "world": {"tick_readable": True},
        }
        return ctx

    # ------------------------------------------------------------- pathfinding
    def _next_step(self, unit: dict[str, Any], goal_cells: set[tuple[int, int]]) -> tuple[int, int] | None:
        start = (unit["x"], unit["y"])
        if start in goal_cells:
            return None
        q: deque[tuple[int, int]] = deque([start])
        parent: dict[tuple[int, int], tuple[int, int] | None] = {start: None}
        while q:
            x, y = q.popleft()
            for nx, ny in ((x, y - 1), (x + 1, y), (x, y + 1), (x - 1, y)):
                if (nx, ny) in parent or self.room_at(nx, ny) is None:
                    continue
                if self._get_cell_var_by_name("obstacle.durability", nx, ny) > 0:
                    continue
                other = self._unit_at(nx, ny, ignore=unit["id"])
                if other is not None:
                    continue
                parent[(nx, ny)] = (x, y)
                if (nx, ny) in goal_cells:
                    cur = (nx, ny)
                    while parent[cur] is not None and parent[parent[cur]] is not None:
                        cur = parent[cur]  # type: ignore[assignment]
                    return cur
                q.append((nx, ny))
        return None

    def _next_step_toward(self, unit: dict[str, Any], target_kind: str, target_obj: dict[str, Any] | None = None) -> tuple[int, int] | None:
        if target_kind == "core":
            core = self._owner_t3(unit["owner"], unit["x"], unit["y"])
            goal = {(core["x"], core["y"])}
        elif target_kind == "source":
            src = self._nearest_source(unit)
            if src is None:
                return None
            goal = {(src["x"], src["y"])}
        else:
            if target_obj is None:
                target_obj, _ = self._choose_target(unit)
            if target_obj is None:
                return None
            if target_obj.get("is_t3"):
                goal = set()
                for dx, dy in ((0, 1), (1, 0), (0, -1), (-1, 0)):
                    gx, gy = target_obj["x"] + dx, target_obj["y"] + dy
                    if self.room_at(gx, gy) is not None and self._get_cell_var_by_name("obstacle.durability", gx, gy) <= 0 and self._unit_at(gx, gy, ignore=unit["id"]) is None:
                        goal.add((gx, gy))
            else:
                r = max(1, int(unit.get("range", 1)))
                goal = set()
                for x in range(target_obj["x"] - r, target_obj["x"] + r + 1):
                    for y in range(target_obj["y"] - r, target_obj["y"] + r + 1):
                        d = abs(x - target_obj["x"]) + abs(y - target_obj["y"])
                        if 1 <= d <= r and self.room_at(x, y) is not None and self._get_cell_var_by_name("obstacle.durability", x, y) <= 0 and self._unit_at(x, y, ignore=unit["id"]) is None:
                            goal.add((x, y))
            if not goal:
                return None
        return self._next_step(unit, goal)

    @_atomic
    def _move_unit(self, unit: dict[str, Any], nx: int, ny: int, *, reason: str = "move") -> dict[str, Any]:
        if not unit.get("movable", False):
            raise GameError("immovable", f"{unit['id']}（{T2_DEFS[unit['kind']]['name']}）是不可移动 T2，不能换卡、寻路或牵引。")
        if not (0 <= nx <= 1000 and 0 <= ny <= 1000) or self.room_at(nx, ny) is None:
            raise GameError("out-of-world", f"目标格 ({nx},{ny}) 不在房间内")
        if self._get_cell_var_by_name("obstacle.durability", nx, ny) > 0:
            raise GameError("blocked-obstacle", f"({nx},{ny}) 的自然障碍尚未破除")
        other = self._unit_at(nx, ny, ignore=unit["id"])
        if other is not None:
            raise GameError("slot-occupied", f"({nx},{ny}) 已被 {other['id']} 占用；同级 T2 不能共格", occupant=other["id"])
        if abs(nx - unit["x"]) + abs(ny - unit["y"]) != 1:
            raise GameError("not-adjacent", "T2 每步只能移动一格")
        self._pay_wallet(unit, MOVE_FEE, "移动一格")
        old = (unit["x"], unit["y"])
        self.world["occ"].pop(_cell_key(*old), None)
        unit["x"], unit["y"] = nx, ny
        self.world["occ"][_cell_key(nx, ny)] = unit["id"]
        self._event(
            "move", f"{unit['id']} 从 ({old[0]},{old[1]}) 走到 ({nx},{ny})，支付 {MOVE_FEE}",
            actor=unit["owner"], owner=unit["owner"], unit=unit["id"], reason=reason,
            from_cell=list(old), to_cell=[nx, ny], fee=MOVE_FEE, wallet_after=unit["wallet"],
            roundtrip=int(self._cargo_total(unit)),
        )
        return {"ok": True, "from": list(old), "to": [nx, ny], "wallet": unit["wallet"]}

    # -------------------------------------------------------------- persistence
    def _check_loaded_integrity(self) -> None:
        """Validate the same-version structure, not merely the envelope.

        Missing additive counters get defaults in load_world.  Anything that
        would make command execution ambiguous (wrong types, malformed stocks,
        invalid references or occupied/out-of-bounds state) fails closed.
        """
        def corrupt(message: str) -> None:
            raise GameError("corrupt-save", message)

        w = self.world
        if not isinstance(w.get("world_id"), str) or not w["world_id"].strip():
            corrupt("world_id 缺失或类型错误")
        if not _valid_int(w.get("tick")) or w["tick"] < 0:
            corrupt("tick 必须是非负整数")
        if not _valid_int(w.get("world_epoch")) or w["world_epoch"] < 1:
            corrupt("world_epoch 必须是正整数")
        for key in ("hosts", "rooms", "units", "t3s", "t3_accounts", "inventories", "resources",
                    "var_values", "cards", "sources", "recipes"):
            if not isinstance(w.get(key), (dict, list)):
                corrupt(f"{key} 容器类型错误")
        for key in ("hosts", "units", "t3s", "t3_accounts", "inventories", "resources",
                    "var_values", "recipes", "occ"):
            if not isinstance(w.get(key), dict):
                corrupt(f"{key} 必须是对象")
        for key in ("rooms", "cards", "sources", "events", "ledger", "host_ledger"):
            if not isinstance(w.get(key), list):
                corrupt(f"{key} 必须是数组")
        if not w["hosts"]:
            corrupt("世界没有玩家")
        for player, host in w["hosts"].items():
            if not isinstance(player, str) or not player or not isinstance(host, dict):
                corrupt("玩家表含空标识或非对象条目")
            for key in ("quota", "max", "regen_amount"):
                if not _valid_int(host.get(key)) or host[key] < 0:
                    corrupt(f"玩家 {player} 的 {key} 非法")
            if host["quota"] > host["max"] or host["max"] <= 0:
                corrupt(f"玩家 {player} 的额度必须满足 0<=quota<=max")
        host_ids = set(w["hosts"])
        if w.get("mode") not in ("tutorial", "formal", "blank"):
            corrupt("场景模式非法")
        grid = w.get("grid")
        if not isinstance(grid, dict) or any(not _valid_int(grid.get(k)) or grid[k] <= 0 for k in ("w", "h")):
            corrupt("grid 尺寸非法")
        room_ids: set[str] = set()
        for room in w["rooms"]:
            if not isinstance(room, dict) or not isinstance(room.get("id"), str) or room["id"] in room_ids:
                corrupt("房间缺少唯一 id")
            if any(not _valid_int(room.get(k)) for k in ("x", "y", "w", "h")) or room["w"] <= 0 or room["h"] <= 0:
                corrupt(f"房间 {room.get('id')} 坐标/尺寸类型错误")
            room_ids.add(room["id"])

        def in_room(x: Any, y: Any) -> bool:
            return _valid_int(x) and _valid_int(y) and self.room_at(x, y) is not None

        t4 = w.get("t4")
        if not isinstance(t4, dict) or not in_room(t4.get("x"), t4.get("y")):
            corrupt("T4 本体缺失或位于未定义房间")

        # Revalidate every stored card version, not just the newest head.  A
        # loadable card carries executable rules, so accepting an unchecked
        # snapshot here would turn a malformed save into a DSL execution path.
        card_index: dict[tuple[str, int], dict[str, Any]] = {}
        if not isinstance(w.get("card_versions"), dict):
            corrupt("card_versions 必须是对象")
        if not isinstance(w.get("llm_cache", {}), dict):
            corrupt("llm_cache 必须是对象")
        for cid, versions in w["card_versions"].items():
            if not isinstance(cid, str) or not cid or not isinstance(versions, list) or not versions:
                corrupt("卡片版本表含空版本链")
            for card in versions:
                if not isinstance(card, dict) or card.get("id") != cid:
                    corrupt(f"卡片 {cid} 版本条目标识错误")
                version = card.get("version")
                if not _valid_int(version) or version <= 0 or (cid, version) in card_index:
                    corrupt(f"卡片 {cid} 版本号非法或重复")
                if card.get("owner", "public") not in (host_ids | {"public"}):
                    corrupt(f"卡片 {cid} 的私人归属未知")
                try:
                    valid_card = dsl.validate_card(deepcopy(card))
                except dsl.CardError as exc:
                    corrupt(f"卡片 {cid} v{version} 规则无效：{exc}")
                if valid_card != card:
                    corrupt(f"卡片 {cid} v{version} 不是校验器接受的规范结构")
                card_index[(cid, version)] = card

        def check_installed(entity_id: str, entity: dict[str, Any], owner: str) -> None:
            for history in entity.get("card_history", []):
                if (not isinstance(history, dict) or not isinstance(history.get("id"), str)
                        or not _valid_int(history.get("version")) or not _valid_int(history.get("tick"))):
                    corrupt(f"实体 {entity_id} 的卡片历史结构非法")
                card = card_index.get((history["id"], history["version"]))
                if card is None or card.get("owner", "public") not in ("public", owner):
                    corrupt(f"实体 {entity_id} 的历史引用未知或他人私卡")
            installed = entity.get("card")
            if installed is None:
                return
            if not isinstance(installed, dict):
                corrupt(f"实体 {entity_id} 的已装卡不是对象")
            key = (installed.get("id"), installed.get("version"))
            card = card_index.get(key)
            if card is None or card.get("owner", "public") not in ("public", owner):
                corrupt(f"实体 {entity_id} 的已装卡引用未知或为他人私卡")
            for field in ("id", "version", "name", "scope", "params", "rules", "source"):
                if installed.get(field) != card.get(field):
                    corrupt(f"实体 {entity_id} 的已装卡 {field} 与版本库不一致")
            if not _valid_int(installed.get("loaded_at")) or installed["loaded_at"] < 0:
                corrupt(f"实体 {entity_id} 的已装卡时间非法")
            if not entity.get("card_history"):
                corrupt(f"实体 {entity_id} 有已装卡却没有历史")

        for uid, unit in w["units"].items():
            if not isinstance(unit, dict) or unit.get("id") != uid or not isinstance(unit.get("owner"), str):
                corrupt(f"单位 {uid} 标识或归属错误")
            if unit["owner"] not in host_ids:
                corrupt(f"单位 {uid} 的归属玩家不存在")
            if unit.get("kind") not in T2_DEFS:
                corrupt(f"单位 {uid} 的类型未知")
            if not in_room(unit.get("x"), unit.get("y")):
                corrupt(f"单位 {uid} 位于未定义房间")
            cargo = unit.get("cargo", {})
            if not isinstance(cargo, dict) or any(not isinstance(k, str) or not _valid_int(v) for k, v in cargo.items()):
                corrupt(f"单位 {uid} 货物不是整数库存")
            if any(name not in w["resources"] for name in cargo):
                corrupt(f"单位 {uid} 携带未注册资源")
            if not _valid_int(unit.get("capacity")) or unit["capacity"] < 0 or sum(cargo.values()) > unit["capacity"]:
                corrupt(f"单位 {uid} 载量非法")
            if not _valid_int(unit.get("wallet")) or unit["wallet"] < 0 or any(v < 0 for v in cargo.values()):
                corrupt(f"单位 {uid} 钱包或货物为负")
            if not _valid_int(unit.get("hp")) or not _valid_int(unit.get("max_hp")) or unit["hp"] < 0 or unit["max_hp"] <= 0 or unit["hp"] > unit["max_hp"]:
                corrupt(f"单位 {uid} 耐久非法")
            if not isinstance(unit.get("alive"), bool) or unit["alive"] != (unit["hp"] > 0):
                corrupt(f"单位 {uid} 存活标记与耐久不一致")
            check_installed(uid, unit, unit["owner"])
        t3_rooms: set[str] = set()
        for tid, t3 in w["t3s"].items():
            if not isinstance(t3, dict) or t3.get("id") != tid or not isinstance(t3.get("owner"), str):
                corrupt(f"本体 {tid} 标识或归属错误")
            if t3["owner"] not in host_ids:
                corrupt(f"本体 {tid} 的归属玩家不存在")
            if not in_room(t3.get("x"), t3.get("y")):
                corrupt(f"本体 {tid} 位于未定义房间")
            room = self.room_at(t3["x"], t3["y"])
            if room["id"] in t3_rooms:
                corrupt(f"房间 {room['id']} 有多个 T3，违反每房一个核心")
            t3_rooms.add(room["id"])
            if tid not in w["t3_accounts"]:
                corrupt(f"本体 {tid} 缺少防御专户")
            acc = w["t3_accounts"][tid]
            if not isinstance(acc, dict) or not _valid_int(acc.get("credit")) or acc["credit"] < 0:
                corrupt(f"本体 {tid} 防御专户非法")
            if not _valid_int(t3.get("hp")) or not _valid_int(t3.get("max_hp")) or t3["hp"] < 0 or t3["max_hp"] <= 0 or t3["hp"] > t3["max_hp"]:
                corrupt(f"本体 {tid} 耐久非法")
            policy = t3.get("policy")
            if (not isinstance(policy, dict) or policy.get("inventory") not in ("open", "blocked")
                    or not isinstance(policy.get("whitelist", []), list)):
                corrupt(f"本体 {tid} 库存政策结构非法")
            for entry in policy.get("whitelist", []):
                if (not isinstance(entry, dict) or not isinstance(entry.get("actor"), str)
                        or entry.get("action") != "deliver" or entry.get("target") != tid):
                    corrupt(f"本体 {tid} 白名单条目非法")
            check_installed(tid, t3, t3["owner"])
        if set(w["t3_accounts"]) != set(w["t3s"]):
            corrupt("防御专户与 T3 集合不一致")
        for key, inv in w["inventories"].items():
            if not isinstance(inv, dict) or not isinstance(key, str):
                corrupt("地面库存容器非法")
            if not key.startswith("cell:"):
                corrupt(f"地面库存 {key} 不是格子地址")
            try:
                ix, iy = _parse_cell_key(key[5:])
            except (TypeError, ValueError):
                corrupt(f"地面库存 {key} 地址格式错误")
            if not in_room(ix, iy):
                corrupt(f"地面库存 {key} 位于未定义房间")
            if any(not isinstance(k, str) or not _valid_int(v) or v < 0 for k, v in inv.items()):
                corrupt(f"地面库存 {key} 含非整数或负库存")
            if any(name not in w["resources"] for name in inv):
                corrupt(f"地面库存 {key} 含未注册资源")
        if not isinstance(w.get("sources"), list):
            corrupt("sources 必须是数组")
        source_ids: set[str] = set()
        for src in w["sources"]:
            if not isinstance(src, dict) or not isinstance(src.get("id"), str) or src["id"] in source_ids:
                corrupt("来源缺少唯一标识")
            source_ids.add(src["id"])
            if not in_room(src.get("x"), src.get("y")):
                corrupt(f"来源 {src['id']} 位于未定义房间")
            for field in ("period", "issue_amount"):
                if not _valid_int(src.get(field)) or src[field] <= 0:
                    corrupt(f"来源 {src['id']} 的 {field} 必须为正整数")
            for field in ("initial_stock", "last_settled_tick", "cumulative_issued"):
                if not _valid_int(src.get(field)) or src[field] < 0:
                    corrupt(f"来源 {src['id']} 的 {field} 非法")
            if src["last_settled_tick"] > w["tick"]:
                corrupt(f"来源 {src['id']} 的结算时间在未来")
            observers = src.get("observers", [])
            if not isinstance(observers, list) or any(not isinstance(p, str) or p not in host_ids for p in observers):
                corrupt(f"来源 {src['id']} 的观察者引用非法")
        for name, r in w["resources"].items():
            if not isinstance(r, dict) or not _valid_int(r.get("lo")) or not _valid_int(r.get("hi")):
                corrupt(f"资源 {name} 范围非法")
            if r["lo"] < 0 or r["lo"] >= r["hi"]:
                corrupt(f"资源 {name} 范围必须为 0<=lo<hi")
            low, high = self._min_stock(name), self._max_stock(name)
            if low < r["lo"] or high >= r["hi"]:
                corrupt(f"资源 {name} 现有库存 [{low},{high}] 不符合范围 [{r['lo']},{r['hi']})")
        for vid, values in w["var_values"].items():
            definition = self._var_def(vid)
            if definition is None or not isinstance(values, dict):
                corrupt(f"变量值 {vid} 引用未知定义或不是对象")
            # Runtime writes are sparse cell overrides.  A missing key (and an
            # empty map) is the definition's default, never a materialized 0.
            # Tick is reserved and has no layer entry; accepting a non-empty
            # tick map would let a save shadow the non-shadowable clock.
            if definition.get("name") == "tick":
                if values:
                    corrupt("只读 tick 不得有存储覆盖值")
                continue
            for ck, value in values.items():
                try:
                    vx, vy = _parse_cell_key(ck)
                except (TypeError, ValueError):
                    corrupt(f"变量 {vid} 含非法格子地址")
                if not in_room(vx, vy):
                    corrupt(f"变量 {vid} 含房外格子 {ck}")
                self._validate_var_value(definition, value)
        # Rebuild occupancy from the single authoritative entity position; a
        # save can never smuggle two T2 into one slot.  Compare stored usage
        # too so corrupt occupancy silently cannot become a legal move.
        occ: dict[str, str] = {}
        for uid, u in w["units"].items():
            if u.get("alive"):
                key = _cell_key(u["x"], u["y"])
                if key in occ:
                    raise GameError("corrupt-save", f"存档中 {key} 同时被 {occ[key]} 与 {uid} 占用")
                occ[key] = uid
        if w.get("occ") != occ:
            corrupt("占用索引与存活单位位置不一致")

    # ---------------------------------------------------------- cards & loading
    @_atomic
    def load_card(self, entity_id: str, card_id: str, version: int | None = None,
                  *, replace: bool = True, request_id: str = "") -> dict[str, Any]:
        """Load a versioned card into a T2/T3; L is charged only after checks."""

        if entity_id in self.world["t3s"]:
            ent = self._t3(entity_id)
            if not ent.get("active", True) or ent.get("disabled"):
                raise GameError("t3-disabled", "失能 T3 不能主动装载新卡")
            ent["is_t3_slot"] = True
        else:
            ent = self._unit(entity_id)
        card = self.get_card(card_id, version)
        expected_scope = "T3" if entity_id in self.world["t3s"] else "T2"
        if card["scope"] != expected_scope:
            raise GameError("wrong-scope", f"{entity_id} 需要 {expected_scope} 卡，{card['id']} 是 {card['scope']} 卡")
        owner = ent["owner"]
        if not self._card_visible_to(card, owner):
            raise GameError("card-permission", "这张卡属于其他玩家的私有上下文，不能装载")
        if ent.get("card") is not None and not replace:
            raise GameError("slot-full", "该槽位已有策略卡")
        dp = card["id"]
        one_use = bool(isinstance(card.get("params", {}).get("single_use"), bool) and card["params"].get("single_use"))
        if one_use:
            # One-use variants are consumed as a distinct slot, never reused.
            dp = card["id"] + f"@{card['version']}#once"
        else:
            dp = card["id"]
            if ent.get("loaded_once_key") == dp:
                raise GameError("single-use", "该一次性卡已装载过")
        # Charge only after every precondition has succeeded.
        self._check_host(owner, int(self.world.get("load_fee", 1)), "load")
        snap = deepcopy(card)
        if one_use:
            ent["loaded_once_key"] = dp
        ent["card"] = {
            "id": card["id"], "version": card["version"], "name": card["name"],
            "scope": card["scope"], "params": deepcopy(card["params"]),
            "rules": deepcopy(card["rules"]), "source": card["source"], "loaded_at": self.tick,
        }
        ent["card_history"] = ent.get("card_history", []) + [{
            "id": card["id"], "version": card["version"], "tick": self.tick,
        }]
        fee = int(self.world.get("load_fee", 1))
        self._spend_host(owner, fee, "load", card_id=f"{card['id']}@v{card['version']}", request_id=request_id)
        self._event(
            "card-load", f"{entity_id} 装载 {card['name']} v{card['version']}，扣 Host {fee}；本 tick 不运行新卡",
            actor=owner, owner=owner, entity=entity_id, card_id=card["id"], version=card["version"],
            fee_L=fee, host_quota_after=self._host(owner)["quota"], request_id=request_id,
        )
        return {"ok": True, "entity": entity_id, "card_id": card["id"], "version": card["version"],
                "fee_L": fee, "host_quota": self._host(owner)["quota"]}

    @_atomic
    def compose_new_card(self, name: str, card_ids: list[tuple[str, int | None]], *, owner: str,
                         card_id: str | None = None, version: int | None = None) -> dict[str, Any]:
        """Combine validated segments without generation fee; loading still costs L."""

        if not name or not name.strip():
            raise GameError("bad-card", "组合卡必须有名称")
        segments = [self.get_card(cid, ver) for cid, ver in card_ids]
        for c in segments:
            if not self._card_visible_to(c, owner):
                raise GameError("card-permission", "不能组合其他玩家的私有卡")
        cid = card_id or f"composed.{uuid.uuid4().hex[:8]}"
        try:
            merged = dsl.compose_cards(cid, name.strip(), segments, source="composed", params={
                k: v for c in segments for k, v in c.get("params", {}).items()
            })
        except dsl.CardError as exc:
            raise GameError(exc.code, str(exc)) from exc
        card = self.store_card(merged, owner=owner, keep_version=version)
        self._event("card-compose", f"组合新卡 {card['name']} v{card['version']}（无生成费）",
                    actor=owner, owner=owner, card_id=card["id"], version=card["version"])
        return card

    @_atomic
    def patch_card(self, card_id: str, base_version: int, changes: dict[str, Any], *,
                   editor: str = "dev", owner: str = "public") -> dict[str, Any]:
        """DEBUG copy-on-write; malformed changes never touch existing versions."""

        if editor not in ("dev", "T4"):
            raise GameError("debug-unauthorized", "只有授权的 DEBUG 试验者可以复制修改预设")
        if not changes:
            raise GameError("empty-patch", "没有修改")
        base = self.get_card(card_id, base_version)
        patch = deepcopy(base)
        for k in ("name", "nl", "params", "rules"):
            if k in changes:
                patch[k] = deepcopy(changes[k])
        patch["source"] = "user" if base["source"] in ("preset", "composed") else base["source"]
        patch.pop("owner", None)
        try:
            valid = dsl.validate_card(patch)
        except dsl.CardError as exc:
            self._event("card-rejected", f"补丁被拒（{exc.code}）：{exc}", actor=editor, owner=owner)
            raise GameError(exc.code, str(exc)) from exc
        stored = self.store_card(valid, owner=base.get("owner", owner))
        self._event("card-publish", f"由 v{base_version} 复制并校验为 v{stored['version']}：{stored['name']}",
                    actor=editor, owner=owner, card_id=card_id, version=stored["version"])
        return stored

    @_atomic
    def restore_card(self, card_id: str, version: int, *, actor: str = "dev") -> dict[str, Any]:
        old = self.get_card(card_id, version)
        self._event("card-restore", f"恢复旧版为当前：{card_id} v{version}", actor=actor, card_id=card_id, version=version)
        # Append a byte-for-byte copy as the new head, keeping an auditable chain.
        clone = deepcopy(old)
        clone["version"] = old["version"]
        clone["restored_from"] = old["version"]
        clone.pop("owner", None)
        stored = self.store_card(clone, owner=old.get("owner", "public"))
        return stored

    def _default_building_card(self, kind: str) -> dict[str, Any]:
        cid = DEFAULT_CARDS.get(kind)
        if not cid:
            raise GameError("bad-kind", f"未知 T2 类型 {kind}")
        return self.get_card(cid)

    # ------------------------------------------------------------ unit economy
    def _unit_at_source(self, unit: dict[str, Any]) -> dict[str, Any] | None:
        for s in self.world["sources"]:
            if s["x"] == unit["x"] and s["y"] == unit["y"]:
                return s
        return None

    def _reset_intent_after_delivery(self, unit: dict[str, Any]) -> None:
        unit["intent"] = "gather"
        unit["last_return_reset_tick"] = self.tick

    def _deliver_from_unit(self, unit: dict[str, Any], amount: int, *, quiet: bool = False) -> dict[str, Any]:
        if not unit.get("alive"):
            raise GameError("no-unit", "单位已摧毁")
        if not _valid_int(amount) or amount <= 0:
            raise GameError("bad-amount", "交付数量必须是正整数")
        core = self._owner_t3(unit["owner"], unit["x"], unit["y"])
        if (unit["x"], unit["y"]) != (core["x"], core["y"]):
            raise GameError("not-at-core", f"交付需要在 {core['owner']} 的核心格 ({core['x']},{core['y']})，单位在 ({unit['x']},{unit['y']})")
        carried = int(unit["cargo"].get("credit", 0))
        if amount > carried:
            raise GameError("insufficient-cargo", f"单位随身只有 {carried} credit，不能交付 {amount}")
        policy = core.setdefault("policy", {"inventory": core.get("inventory", "open"), "whitelist": []})
        mode = policy.get("inventory", "open")
        allowed = mode == "open"
        by = None
        if not allowed:
            for wl in policy.get("whitelist", []):
                if wl.get("actor") == unit["id"] and wl.get("action") == "deliver" and wl.get("target") == core["id"]:
                    allowed, by = True, wl
                    break
        if not allowed:
            mode_cn = "封锁" if mode == "blocked" else "未知"
            raise GameError(
                "inventory-policy", f"被 {core['id']} 的库存政策「{mode_cn}」拦截：{unit['id']} 的 exact(actor,deliver,target) 不在白名单；还携带 {carried}，未交付 1 credit。",
                t3=core["id"], carried=carried, requested=amount, mode=mode,
            )
        have_wallet = int(unit["wallet"])
        if have_wallet < DELIVER_FEE:
            raise GameError("insufficient-fee", f"交付费不足：需要 {DELIVER_FEE}，钱包 {have_wallet}，缺 {DELIVER_FEE - have_wallet}；货仍为 {carried}，整笔失败。",
                            need=DELIVER_FEE, have=have_wallet, short=DELIVER_FEE - have_wallet, carried=carried)
        g = self._ground(core["x"], core["y"])
        before = int(g.get("credit", 0))
        r = self._resource("credit")
        if before + amount >= int(r["hi"]):
            raise GameError("inventory-bounds", f"核心地面余额已满：{before}+{amount} 超过上限 {int(r['hi']) - 1}；还携带 {carried}，交付未发生。",
                            before=before, amount=amount, hi=r["hi"], carried=carried)
        # All checks passed: commit wallet fee + cargo + ground together.
        unit["wallet"] = have_wallet - DELIVER_FEE
        unit["cargo"]["credit"] = carried - amount
        if unit["cargo"]["credit"] == 0:
            unit["cargo"].pop("credit", None)
        g["credit"] = before + amount
        self._reset_intent_after_delivery(unit)
        ev = self._event(
            "deliver", f"{unit['id']} 向 {core['id']} 实际交付 {amount} credit，行动费 {DELIVER_FEE}，钱包余 {unit['wallet']}",
            actor=unit["owner"], owner=unit["owner"], unit=unit["id"], t3=core["id"],
            resource="credit", amount=amount, fee=DELIVER_FEE,
            ground={"before": before, "after": before + amount},
            carried={"before": carried, "after": carried - amount},
            wallet={"before": have_wallet, "after": unit["wallet"]},
            whitelist=by, location=[core["x"], core["y"]],
        )
        return {"ok": True, "delivered": amount, "fee": DELIVER_FEE, "wallet": unit["wallet"],
                "carried": carried - amount, "ground": before + amount, "event": ev["seq"]}

    @_atomic
    def _collect_from_ground(self, unit: dict[str, Any], amount: int, *, reserve_check: int = 0) -> dict[str, Any]:
        if not _valid_int(amount) or amount <= 0:
            raise GameError("bad-amount", "采集数量必须是正整数")
        src = self._unit_at_source(unit)
        if src is None:
            raise GameError("not-at-source", "单位不在负熵点地面上")
        if not self._cell_visible(unit, unit["x"], unit["y"]):
            raise GameError("visibility", "当前位置不可见")
        if int(unit["wallet"]) < COLLECT_FEE + reserve_check:
            raise GameError(
                "insufficient-fee",
                f"采集及返程预算不足：需要采集费 {COLLECT_FEE} + 返程预留 {reserve_check}，钱包 {unit['wallet']}，缺 {COLLECT_FEE + reserve_check - int(unit['wallet'])}。",
                need=COLLECT_FEE + reserve_check, have=unit["wallet"],
            )
        g = self._ground(unit["x"], unit["y"])
        available = int(g.get("credit", 0))
        if amount > available:
            raise GameError("insufficient-ground", f"地面只有 {available}，不能采集 {amount}")
        carried = int(unit["cargo"].get("credit", 0))
        # Validate new values before committing any of them.
        r = self._resource("credit")
        if carried + amount >= int(r["hi"]):
            raise GameError("inventory-bounds", "随身 credit 超界")
        if self._cargo_total(unit) + amount > int(unit["capacity"]):
            raise GameError("capacity", f"容量只有 {unit['capacity']}，不能装入 {self._cargo_total(unit) + amount}")
        before_wallet = int(unit["wallet"])
        unit["wallet"] = before_wallet - COLLECT_FEE
        unit["cargo"]["credit"] = carried + amount
        g["credit"] = available - amount
        ev = self._event(
            "collect", f"{unit['id']} 从 {src['id']} 地面采集 {amount}，支付 {COLLECT_FEE}",
            actor=unit["owner"], owner=unit["owner"], unit=unit["id"], source=src["id"],
            resource="credit", amount=amount, fee=COLLECT_FEE,
            ground={"before": available, "after": available - amount},
            carried={"before": carried, "after": carried + amount},
            wallet={"before": before_wallet, "after": unit["wallet"]}, location=[unit["x"], unit["y"]],
        )
        return {"ok": True, "collected": amount, "fee": COLLECT_FEE, "walked": False,
                "wallet": unit["wallet"], "carried": carried + amount, "event": ev["seq"]}

    def _gather_once(self, unit: dict[str, Any], card: dict[str, Any]) -> dict[str, Any]:
        """Combined movement+collect primitive used by the composite card."""

        params = card.get("params", {})
        threshold = int(params.get("threshold", 50))
        reserve_param = int(params.get("reserve", 0))
        src = self._unit_at_source(unit)
        if src is None:
            # Must be able to pay one move; step_toward handles failure atomically.
            step = self._next_step_toward(unit, "source")
            if step is None:
                raise GameError("no-path", "没有通往可见来源的合法路径")
            return self._move_unit(unit, step[0], step[1], reason="gather-once")
        carried = int(unit["cargo"].get("credit", 0))
        if carried >= threshold:
            raise GameError("threshold-reached", "已经达到阈值，应走回运规则")
        core = self._owner_t3(unit["owner"], unit["x"], unit["y"])
        return_budget = (abs(core["x"] - unit["x"]) + abs(core["y"] - unit["y"])) * MOVE_FEE + DELIVER_FEE + reserve_param
        if int(unit["wallet"]) < COLLECT_FEE + return_budget:
            raise GameError(
                "insufficient-fee",
                f"回程预算不足：采集费 {COLLECT_FEE} + 回程移动 {return_budget - DELIVER_FEE - reserve_param} + 交付费 {DELIVER_FEE} + 预留 {reserve_param}，钱包 {unit['wallet']}，缺 {COLLECT_FEE + return_budget - int(unit['wallet'])}；未采集，未扣费。",
                need=COLLECT_FEE + return_budget, have=unit["wallet"],
            )
        available = int(self._ground(unit["x"], unit["y"]).get("credit", 0))
        hi = int(self._resource("credit")["hi"])
        amount = min(threshold - carried, int(unit["capacity"]) - self._cargo_total(unit), available, hi - 1 - carried)
        if amount <= 0:
            raise GameError("nothing-to-collect", "阈值、容量、来源或地面区间没有可用空间")
        res = self._collect_from_ground(unit, amount, reserve_check=return_budget)
        res["walked"] = False
        return res

    # ------------------------------------------------------ transfers & handoffs
    @_atomic
    def unit_transfer_ground(self, unit_id: str, resource: str, amount: int, direction: str) -> dict[str, Any]:
        """T2V ground ↔ T2 carry (the two buckets are checked independently)."""

        unit = self._unit(unit_id)
        if not _valid_int(amount) or amount <= 0:
            raise GameError("bad-amount", "数量必须是正整数")
        r = self._resource(resource)
        g = self._ground(unit["x"], unit["y"])
        lo, hi = int(r["lo"]), int(r["hi"])
        if int(unit.get("wallet", 0)) < TRANSFER_FEE:
            raise GameError("insufficient-fee", f"取放需要 {TRANSFER_FEE} credit 行动费，钱包不足；未转移库存。",
                            need=TRANSFER_FEE, have=int(unit.get("wallet", 0)))
        wallet_after = int(unit["wallet"]) - TRANSFER_FEE
        if resource == "credit" and wallet_after < lo:
            raise GameError("inventory-bounds", "扣除取放费后钱包将低于 credit 下界；未转移库存")
        if direction == "pickup":
            gb = int(g.get(resource, 0))
            if gb < amount:
                raise GameError("insufficient-ground", f"地面 {resource} 不足")
            if gb - amount < lo:
                raise GameError("inventory-bounds", f"地面 {resource} 取后 {gb - amount} 将低于下界 {lo}；未转移库存")
            if self._cargo_total(unit) + amount > int(unit["capacity"]):
                raise GameError("capacity", "随身容量不足")
            if int(unit["cargo"].get(resource, 0)) + amount >= hi:
                raise GameError("inventory-bounds", f"随身 {resource} 将越过上界 {hi}；未转移库存")
            self._pay_wallet(unit, TRANSFER_FEE, "从地面取物")
            self._cargo_add(unit, resource, amount)
            g[resource] = gb - amount
            self._event("pickup", f"{unit_id} 从 ({unit['x']},{unit['y']}) 地面取 {amount} {resource}", actor=unit["owner"], owner=unit["owner"],
                        unit=unit_id, resource=resource, amount=amount, fee=TRANSFER_FEE, wallet_after=unit["wallet"],
                        ground={"before": gb, "after": gb - amount})
        elif direction == "drop":
            cb = int(unit["cargo"].get(resource, 0))
            if cb < amount:
                raise GameError("insufficient-cargo", f"随身 {resource} 不足")
            if cb - amount < lo:
                raise GameError("inventory-bounds", f"随身 {resource} 交后 {cb - amount} 将低于下界 {lo}；未转移库存")
            old = int(g.get(resource, 0))
            if old + amount >= hi:
                raise GameError("inventory-bounds", f"地面 {resource} 将越过上界 {hi}；未转移库存")
            self._pay_wallet(unit, TRANSFER_FEE, "向地面放物")
            self._cargo_add(unit, resource, -amount)
            self._ground_add(unit["x"], unit["y"], resource, amount)
            self._event("ground-drop", f"{unit_id} 向 ({unit['x']},{unit['y']}) 地面交出 {amount} {resource}", actor=unit["owner"], owner=unit["owner"],
                        unit=unit_id, resource=resource, amount=amount, fee=TRANSFER_FEE, wallet_after=unit["wallet"],
                        ground={"before": old, "after": old + amount})
        else:
            raise GameError("bad-direction", "direction 只能是 pickup 或 drop")
        return {"ok": True, "unit": unit_id, "resource": resource, "amount": amount,
                "fee": TRANSFER_FEE, "wallet": unit["wallet"], "cargo": deepcopy(unit["cargo"]),
                "ground": int(g.get(resource, 0))}

    def _adjacent_t2(self, a: dict[str, Any], b: dict[str, Any]) -> None:
        d = abs(a["x"] - b["x"]) + abs(a["y"] - b["y"])
        if d != 1:
            raise GameError("not-adjacent-handoff", f"相邻交接要求曼哈顿距离恰为 1，实际为 {d}；不能同格或越距。")
        if not self.has_los(a["x"], a["y"], b["x"], b["y"]):
            raise GameError("handoff-obstructed", "交接路线被障碍或墙遮挡")

    @_atomic
    def handoff_to_tower(self, unit_id: str, tower_id: str, amount: int) -> dict[str, Any]:
        unit, tower = self._unit(unit_id), self._unit(tower_id)
        if unit["owner"] != tower["owner"]:
            raise GameError("handoff-owner", "不能直接向其他玩家的塔补给")
        if tower["kind"] not in ("tower",):
            raise GameError("not-tower", "目标不是塔")
        self._adjacent_t2(unit, tower)
        if not _valid_int(amount) or amount <= 0:
            raise GameError("bad-amount", "数量必须是正整数")
        if int(unit["cargo"].get("credit", 0)) < amount:
            raise GameError("insufficient-cargo", "运送者随身 credit 不足")
        if int(unit["wallet"]) < HANDOFF_FEE:
            raise GameError("insufficient-fee", "交付补给需要 1 credit 行动费，钱包不足")
        self._pay_wallet(unit, HANDOFF_FEE, "相邻补给塔")
        before = int(tower.get("wallet", 0))
        # credit bound uses the same exclusive interval as every credit bucket.
        hi = int(self._resource("credit")["hi"])
        if before + amount >= hi:
            raise GameError("inventory-bounds", "塔的余额超过区间")
        self._cargo_add(unit, "credit", -amount)
        tower["wallet"] = before + amount
        self._event("tower-supply", f"{unit_id} 向相邻 {tower_id} 补给 {amount} credit（塔余额 {before}→{before + amount}），行动费 1",
                    actor=unit["owner"], owner=unit["owner"], unit=unit_id, tower=tower_id, amount=amount, fee=HANDOFF_FEE,
                    tower_wallet={"before": before, "after": before + amount}, distance=1,
                    cargo_after=deepcopy(unit["cargo"]))
        return {"ok": True, "tower": tower_id, "amount": amount, "tower_wallet": tower["wallet"], "fee": HANDOFF_FEE}

    @_atomic
    def vault_deposit(self, unit_id: str, vault_id: str, amount: int) -> dict[str, Any]:
        unit, vault = self._unit(unit_id), self._unit(vault_id)
        if vault["kind"] != "vault":
            raise GameError("not-vault", "目标不是信用库")
        if unit["owner"] != vault["owner"]:
            raise GameError("vault-owner", "不能直接向其他玩家的信用库存取")
        self._adjacent_t2(unit, vault)
        if not _valid_int(amount) or amount <= 0:
            raise GameError("bad-amount", "数量必须是正整数")
        if int(unit["cargo"].get("credit", 0)) < amount:
            raise GameError("insufficient-cargo", "随身 credit 不足")
        if int(unit["wallet"]) < HANDOFF_FEE:
            raise GameError("insufficient-fee", "存入信用库需要 1 credit 行动费")
        total = self._cargo_total(vault)
        if total + amount > int(vault["capacity"]):
            raise GameError("vault-full", f"信用库容量不足（{total}/{vault['capacity']}）")
        hi = int(self._resource("credit")["hi"])
        vb = int(vault["cargo"].get("credit", 0))
        if vb + amount >= hi:
            raise GameError("inventory-bounds", "信用库的 credit 区间将越界")
        # commit
        unit["wallet"] -= HANDOFF_FEE
        self._cargo_add(unit, "credit", -amount)
        self._cargo_add(vault, "credit", amount)
        self._event("vault-deposit", f"{unit_id} 向相邻 {vault_id} 实际存入 {amount} credit，钱包手续费 1",
                    actor=unit["owner"], owner=unit["owner"], unit=unit_id, vault=vault_id, amount=amount, fee=HANDOFF_FEE,
                    vault_cargo={"before": vb, "after": vb + amount}, distance=1)
        return {"ok": True, "vault": vault_id, "deposited": amount, "vault_credit": vb + amount, "fee": HANDOFF_FEE}

    @_atomic
    def vault_withdraw(self, unit_id: str, vault_id: str, amount: int) -> dict[str, Any]:
        unit, vault = self._unit(unit_id), self._unit(vault_id)
        if vault["kind"] != "vault":
            raise GameError("not-vault", "目标不是信用库")
        if unit["owner"] != vault["owner"]:
            raise GameError("vault-owner", "不能直接向其他玩家的信用库存取")
        self._adjacent_t2(unit, vault)
        if not _valid_int(amount) or amount <= 0:
            raise GameError("bad-amount", "数量必须是正整数")
        vc = int(vault["cargo"].get("credit", 0))
        if vc < amount:
            raise GameError("insufficient-vault", f"信用库只有 {vc}，不能取 {amount}")
        if int(unit["wallet"]) < HANDOFF_FEE:
            raise GameError("insufficient-fee", "从信用库提取需要 1 credit 行动费")
        if self._cargo_total(unit) + amount > int(unit["capacity"]):
            raise GameError("capacity", "提取后超过随身容量")
        hi = int(self._resource("credit")["hi"])
        cb = int(unit["cargo"].get("credit", 0))
        if cb + amount >= hi:
            raise GameError("inventory-bounds", "随身区间将越界")
        unit["wallet"] -= HANDOFF_FEE
        self._cargo_add(vault, "credit", -amount)
        self._cargo_add(unit, "credit", amount)
        self._event("vault-withdraw", f"{unit_id} 从相邻 {vault_id} 实际提取 {amount} credit，钱包手续费 1",
                    actor=unit["owner"], owner=unit["owner"], unit=unit_id, vault=vault_id, amount=amount, fee=HANDOFF_FEE,
                    vault_cargo={"before": vc, "after": vc - amount}, fixed_vault_location=[vault["x"], vault["y"]], distance=1)
        return {"ok": True, "vault": vault_id, "withdrawn": amount, "vault_credit": vc - amount, "fee": HANDOFF_FEE}

    def _make_change(self, amount: Any, actor: str) -> int:
        if not _valid_int(amount) or amount <= 0:
            raise GameError("bad-amount", "转账数量必须是正整数")
        return amount

    # ---------------------------------------------------------- obstacles/combat
    @_atomic
    def break_obstacle(self, unit_id: str, x: int, y: int, *, request_id: str = "") -> dict[str, Any]:
        unit = self._unit(unit_id)
        if abs(unit["x"] - x) + abs(unit["y"] - y) != 1:
            raise GameError("not-adjacent-obstacle", "只能破坏相邻（距离 1）的自然障碍")
        v = self._var_def_by_name("obstacle.durability")
        if v is None:
            raise GameError("no-obstacle-layer", "此世界没有障碍变量")
        cur = int(self.world["var_values"].setdefault(v["id"], {}).get(_cell_key(x, y), v["default"]))
        if cur <= 0:
            raise GameError("no-obstacle", f"({x},{y}) 没有自然障碍（耐久为 0）；玩家建墙属于 T2 实体，不能当障碍变量打。")
        power = int(unit.get("attack", 0))
        if power <= 0:
            raise GameError("cannot-attack", f"{unit['id']} 没有破坏能力")
        if int(unit["wallet"]) < BREAK_FEE:
            raise GameError("insufficient-fee", f"破障需要 {BREAK_FEE} credit，钱包 {unit['wallet']} 不足；未扣耐久。",
                            need=BREAK_FEE, have=unit["wallet"], short=BREAK_FEE - unit["wallet"])
        unit["wallet"] -= BREAK_FEE
        new = max(0, cur - power)
        self.world["var_values"][v["id"]][_cell_key(x, y)] = new
        ev = self._event(
            "obstacle-break", f"{unit_id} 破坏 ({x},{y}) 的自然障碍耐久 {cur}→{new}（攻 {power}，扣费 {BREAK_FEE}）" + ("；阻挡与遮挡解除" if new == 0 else ""),
            actor=unit["owner"], owner=unit["owner"], public=False, unit=unit_id, cell=[x, y], var_id=v["id"],
            durability={"before": cur, "after": new}, damage=power, fee=BREAK_FEE, wallet_after=unit["wallet"],
            cleared=(new == 0), unblocked=(new == 0), request_id=request_id,
        )
        return {"ok": True, "cell": [x, y], "before": cur, "after": new, "damage": power, "cleared": new == 0,
                "wallet": unit["wallet"], "event": ev["seq"]}

    def _hp_destroy(self, target: dict[str, Any]) -> None:
        target["alive"] = False
        target["hp"] = 0
        self.world["occ"].pop(_cell_key(target["x"], target["y"]), None)
        self._event(
            "unit-destroyed", f"{target['owner']} 的 {target['kind']} {target['id']} 在 ({target['x']},{target['y']}) 被摧毁",
            actor=target["owner"], owner=target["owner"], public=False, unit=target["id"], cell=[target["x"], target["y"]], unit_kind=target["kind"],
        )

    @_atomic
    def _attack_t2(self, attacker: dict[str, Any], target: dict[str, Any], *, fee: int = ATTACK_FEE) -> dict[str, Any]:
        if target["id"] == attacker["id"]:
            raise GameError("self-target", "不能攻击自己")
        if target["owner"] == attacker["owner"]:
            raise GameError("friendly-target", "不能攻击同阵营单位")
        if attacker["kind"] == "wall":
            raise GameError("cannot-attack", "墙没有攻击能力")
        if not self._ceil_in_attack_range(attacker, target):
            raise GameError("out-of-range", "目标不在射程内")
        if not self.has_los(attacker["x"], attacker["y"], target["x"], target["y"]):
            raise GameError("no-los", "弹道被自然障碍或墙遮挡；没有扣费或伤害")
        have = int(attacker.get("wallet", 0))
        if have < fee:
            raise GameError("insufficient-fee", f"攻击需要 {fee} credit，钱包 {have}，缺 {fee - have}；目标未受伤，整笔失败。",
                            need=fee, have=have, short=fee - have)
        # Validate target HP before commit
        if int(target.get("hp", 0)) <= 0 or not target.get("alive"):
            raise GameError("target-dead", "目标已失能")
        attacker["wallet"] = have - fee
        power = int(attacker.get("attack", 0))
        before = int(target["hp"])
        target["hp"] = max(0, before - power)
        ev = self._event(
            "attack", f"{attacker['id']} 向 {target['id']} 发起弹道攻击：先付 {fee}，伤害 {power}，HP {before}→{target['hp']}",
            actor=attacker["owner"], owner=attacker["owner"], public=False, unit=attacker["id"], target=target["id"],
            target_owner=target["owner"], fee=fee, damage=power, hp={"before": before, "after": target["hp"]},
            range=int(attacker.get("range", 1)), distance=abs(attacker["x"] - target["x"]) + abs(attacker["y"] - target["y"]),
        )
        if target["hp"] == 0:
            self._hp_destroy(target)
        return {"ok": True, "target": target["id"], "damage": power, "hp_after": target["hp"],
                "fee": fee, "wallet": attacker["wallet"], "destroyed": target["hp"] == 0, "event": ev["seq"]}

    def _ceil_in_attack_range(self, attacker: dict[str, Any], target: dict[str, Any]) -> bool:
        d = abs(attacker["x"] - target["x"]) + abs(attacker["y"] - target["y"])
        return 1 <= d <= int(attacker.get("range", 1))

    @_atomic
    def attempt_invade(self, unit_id: str, t3_id: str) -> dict[str, Any]:
        unit = self._unit(unit_id)
        t3 = self._t3(t3_id)
        if unit["owner"] == t3["owner"]:
            raise GameError("friendly-target", "不能攻入自己的本体")
        if not t3.get("active", True) or t3.get("disabled"):
            raise GameError("already-disabled", f"{t3_id} 已经失能或失守，不能再投放")
        if (unit["x"], unit["y"]) != (t3["x"], t3["y"]):
            raise GameError("out-of-range", "投放必须抵达目标本体所在格（距离 0）；邻格或远程不能投放")
        if not self._cell_visible(unit, t3["x"], t3["y"]):
            raise GameError("no-los", "看不到或没有清晰投放线路")
        if t3.get("control_slot") is not None:
            raise GameError("slot-occupied", f"{t3_id} 的 T1V 控制槽已被占，不能双占")
        if int(unit.get("wallet", 0)) < INVADE_FEE:
            raise GameError("insufficient-fee", f"投放需要 {INVADE_FEE} credit 行动费，钱包不足；未扣费、未占控制槽。",
                            need=INVADE_FEE, have=int(unit.get("wallet", 0)))
        pol = t3.setdefault("policy", {"inventory": t3.get("inventory", "open"), "whitelist": []})
        if t3.get("defense_enabled") and t3.get("defense_active") and pol.get("intercept_enabled", True):
            acc = self.world["t3_accounts"][t3_id]
            if int(acc["credit"]) >= T3_INTERCEPT_FEE:
                # Pre-interception is charged before the attempt; it is not
                # maintenance and does not consume any attacker wallet.
                acc["credit"] -= T3_INTERCEPT_FEE
                ev = self._event(
                    "intercept", f"{t3_id} 的预拦截在攻入提交前启动：扣防御专户 {T3_INTERCEPT_FEE}，阻断 {unit_id} 的投放",
                    actor=t3["owner"], owner=t3["owner"], public=False, t3=t3_id, attacker=unit_id,
                    fee=T3_INTERCEPT_FEE, account_after=acc["credit"],
                )
                raise GameError("intercepted", f"{t3_id} 的 T3 预拦截成功：{unit_id} 的投放被阻断。", committed=True,
                                t3=t3_id, event=ev["seq"], defender_fee=T3_INTERCEPT_FEE)
            # Enabled but cannot pay interception: the attempt passes, while
            # maintenance was attempted separately and is never frozen.
        # Commit control slot + disable T3 atomically.  It gets no rescue action
        # in this tick (T3 cards execute only after T2 stage and are skipped).
        t3["control_slot"] = unit["owner"]
        t3["invaded_by"] = unit["owner"]
        t3["invaded_at"] = self.tick
        t3["active"] = False
        t3["disabled"] = True
        self._pay_wallet(unit, INVADE_FEE, "抵达本体并投放")
        ev = self._event(
            "invaded", f"{unit_id} 在 ({t3['x']},{t3['y']}) 将 {unit['owner']} 的投放写入空 T1V；{t3_id} 失能，所有主动能力在本阶段后不可用",
            actor=t3["owner"], owner=t3["owner"], public=False, attacker_owner=unit["owner"], unit=unit_id, t3=t3_id,
            control_slot={"before": None, "after": unit["owner"]}, active_after=False, fee=INVADE_FEE,
            wallet_after=unit["wallet"],
        )
        return {"ok": True, "t3": t3_id, "new_owner_of_control": unit["owner"], "disabled": True,
                "fee": INVADE_FEE, "wallet": unit["wallet"], "event": ev["seq"]}

    @_atomic
    def _use_attack(self, unit: dict[str, Any], *, guard: bool = False, card: dict[str, Any] | None = None) -> dict[str, Any]:
        target_obj, meta = self._choose_target(unit)
        if target_obj is None or meta is None:
            raise GameError("no-target", "视野内没有敌对 T2 或可投放本体")
        if guard:
            core = self._owner_t3(unit["owner"], unit["x"], unit["y"])
            radius = int((card or {}).get("params", {}).get("guard_radius", 3))
            dcore = abs(target_obj["x"] - core["x"]) + abs(target_obj["y"] - core["y"])
            if dcore > radius:
                raise GameError("guard-range", f"敌对目标距本体 {dcore} 格，超出警戒半径 {radius}，守卫保持位置")
        if meta["kind"] == "t3":
            return self.attempt_invade(unit["id"], target_obj["id"])
        return self._attack_t2(unit, target_obj)

    # --------------------------------------------------------- production
    @_atomic
    def produce_and_load(self, t3_id: str, kind: str, x: int, y: int, *, card_id: str | None = None,
                         card_version: int | None = None, start_credit: int = DEFAULT_START_CREDIT,
                         request_id: str = "") -> dict[str, Any]:
        """Atomic production bundle: fee + material + slot + load + start transfer."""

        t3 = self._t3(t3_id)
        if not t3.get("active", True) or t3.get("disabled"):
            raise GameError("t3-disabled", f"{t3_id} 已失能，不能生产，也不能自救")
        if kind not in T2_DEFS:
            raise GameError("bad-kind", f"未知 T2 类型 {kind}")
        d = T2_DEFS[kind]
        if not _valid_int(x) or not _valid_int(y) or self.room_at(x, y) is None:
            raise GameError("bad-birth-cell", f"出生位 ({x},{y}) 不在房间内")
        if self.room_at(x, y) is not self.room_at(t3["x"], t3["y"]):
            raise GameError("birth-outside-room", "出生位必须与生产者本体处于同一房间；跨房请先移动或由本地产出。")
        try:
            self._require_in_room(x, y)
        except GameError as exc:
            raise GameError("bad-birth-cell", str(exc)) from exc
        if self._get_cell_var_by_name("obstacle.durability", x, y) > 0:
            raise GameError("birth-blocked", f"出生位 ({x},{y}) 有自然障碍，不是空格")
        if self._unit_at(x, y) is not None:
            raise GameError("birth-occupied", f"出生位 ({x},{y}) 已被 {self._unit_at(x, y)['id']} 占用；同级 T2 独占", occupant=self._unit_at(x, y)["id"])
        if not _valid_int(start_credit) or start_credit < 0:
            raise GameError("bad-start-credit", "启动转账必须是非负整数")
        owner = t3["owner"]
        if card_id is None:
            card = self._default_building_card(kind)
        else:
            card = self.get_card(card_id, card_version)
        if card["scope"] != "T2":
            raise GameError("wrong-scope", f"新 T2 只能装载 T2 卡，收到 {card['scope']} 卡")
        if not self._card_visible_to(card, owner):
            raise GameError("card-permission", "不能装载其他玩家的私有卡")
        owner_host = self._host(owner)
        load_fee = int(self.world.get("load_fee", 1))
        self._check_host(owner, load_fee, "load")
        g = self._ground(t3["x"], t3["y"])
        price = int(d["price"])
        total_cash = price + PRODUCE_ACTION_FEE + int(start_credit)
        before_ground = int(g.get("credit", 0))
        if before_ground < total_cash:
            raise GameError(
                "insufficient-production-funds",
                f"生产资金不足：价格 {price} + 行动费 {PRODUCE_ACTION_FEE} + 启动转账 {start_credit} = {total_cash}，核心地面 {before_ground}，缺 {total_cash - before_ground}；材料、占位、装载均未扣。",
                need=total_cash, have=before_ground, short=total_cash - before_ground,
            )
        hi = int(self._resource("credit")["hi"])
        if int(start_credit) >= hi:
            raise GameError("inventory-bounds", "启动转账超过 credit 区间")
        # Commit only after every precondition; no partial birth.
        ground_after = before_ground - total_cash
        g["credit"] = ground_after
        owner_host["quota"] -= load_fee
        uid = self._next_id("u")
        unit = {
            "id": uid, "owner": owner, "kind": kind, "name": d["name"], "x": int(x), "y": int(y),
            "hp": int(d["hp"]), "max_hp": int(d["hp"]), "alive": True, "wallet": int(start_credit),
            "cargo": {}, "capacity": int(d["capacity"]), "vision": int(d["vision"]), "attack": int(d["attack"]),
            "range": int(d["range"]), "movable": bool(d["movable"]), "intent": "gather",
            "created_at_tick": self.tick, "produced_price": price, "book_value": int(d["initial_value"]),
            "card": {
                "id": card["id"], "version": card["version"], "name": card["name"], "scope": card["scope"],
                "params": deepcopy(card["params"]), "rules": deepcopy(card["rules"]), "source": card["source"],
                "loaded_at": self.tick,
            },
            "card_history": [{"id": card["id"], "version": card["version"], "tick": self.tick}],
        }
        self.world["units"][uid] = unit
        self.world["occ"][_cell_key(x, y)] = uid
        self._host_log(owner, "load", -load_fee, owner_host["quota"], card_id=f"{card['id']}@v{card['version']}",
                       request_id=request_id, detail=f"随 {uid} 装载")
        ev = self._event(
            "produce", f"{t3_id} 生产并装载 {uid}（{d['name']}）在 ({x},{y})：价格 {price} + 行动费 {PRODUCE_ACTION_FEE} + 启动转账 {start_credit}，地面 {before_ground}→{ground_after}；Host L {load_fee}",
            actor=owner, owner=owner, unit=uid, unit_kind=kind, birth=[x, y], t3=t3_id, card_id=card["id"], card_version=card["version"],
            production_price=price, embedded_value=int(d["initial_value"]), action_fee=PRODUCE_ACTION_FEE,
            start_credit=int(start_credit), ground={"before": before_ground, "after": ground_after},
            host_fee_L=load_fee, host_quota_after=owner_host["quota"], request_id=request_id,
        )
        return {"ok": True, "unit_id": uid, "kind": kind, "card_id": card["id"], "card_version": card["version"],
                "costs": {"price": price, "action_fee": PRODUCE_ACTION_FEE, "start_credit": start_credit, "host_L": load_fee},
                "ground_before": before_ground, "ground_after": ground_after, "host_quota": owner_host["quota"],
                "event": ev["seq"]}

    def _free_birth_cell(self, t3: dict[str, Any]) -> tuple[int, int] | None:
        room = self.room_at(t3["x"], t3["y"])
        if room is None:
            return None
        cells = [(x, y) for x in range(room["x"], room["x"] + room["w"]) for y in range(room["y"], room["y"] + room["h"])]
        cells.sort(key=lambda p: (abs(p[0] - t3["x"]) + abs(p[1] - t3["y"]), p[1], p[0]))
        for x, y in cells:
            if self._unit_at(x, y) is None and self._get_cell_var_by_name("obstacle.durability", x, y) == 0:
                return x, y
        return None

    def _card_for_product(self, kind: str) -> dict[str, Any]:
        return self._default_building_card(kind)

    # --------------------------------------------------- exact resource recipes
    def preview_recipe(self, recipe: dict[str, Any]) -> dict[str, Any]:
        err = recipe_error(recipe, self.world["resources"])
        out: dict[str, Any] = {"valid": err is None, "error": err}
        if err:
            return out
        v = recipe_valuation(recipe, self.world["resources"])
        out.update({
            "vin": str(v["vin"]), "vout": str(v["vout"]), "gap": str(v["vin"] - v["vout"]),
            "extra_loss": str(v["extra_loss"]), "fee": int(recipe["fee"]),
            "margin_exact": str(v["vin"] - v["vout"] - v["extra_loss"]),
            "strictly_lossy": v["strictly_lossy"],
        })
        return out

    @_atomic
    def register_recipe(self, recipe_id: str, name: str, inputs: dict[str, int], outputs: dict[str, int],
                        *, extra_loss: Any = "0", fee: int = 1, description: str = "",
                        recovery: bool = False, actor: str = "T4") -> dict[str, Any]:
        if actor not in ("T4", "dev"):
            raise GameError("unauthorized", "只有 T4/授权 DEBUG 可定义配方")
        if not isinstance(recipe_id, str) or not re.fullmatch(r"[a-zA-Z0-9_.-]{2,64}", recipe_id):
            raise GameError("bad-recipe-id", "配方 id 不合法")
        if not isinstance(name, str) or not name.strip():
            raise GameError("bad-recipe", "配方必须有名称")
        recipe = {
            "name": name.strip(), "inputs": deepcopy(inputs), "outputs": deepcopy(outputs),
            "extra_loss": str(extra_loss), "fee": fee, "description": description or "T4 注册配方",
            "recovery": bool(recovery),
        }
        err = recipe_error(recipe, self.world["resources"])
        if err:
            self._event("recipe-rejected", f"配方 {recipe_id} 被拒：{err}", actor=actor, public=True)
            raise GameError("invalid-recipe", err)
        if recovery and "credit" not in recipe["outputs"]:
            raise GameError("invalid-recipe", "回收配方应返回 credit")
        if not recovery and "credit" in recipe["outputs"]:
            raise GameError("invalid-recipe", "制造配方不能直接产 credit；回收须显式标记 recovery=true")
        self.world["recipes"][recipe_id] = recipe
        self._event("recipe-registered", f"注册配方 {recipe_id}「{name}」；未执行任何制造或增发", actor=actor, public=True, recipe_id=recipe_id)
        return {"ok": True, "recipe_id": recipe_id, "preview": self.preview_recipe(recipe)}

    @_atomic
    def set_resource_bounds(self, name: str, lo: int, hi: int, *, actor: str = "T4") -> dict[str, Any]:
        if actor not in ("T4", "dev"):
            raise GameError("unauthorized", "只有 T4/授权 DEBUG 可修改变量范围")
        r = self._resource(name)
        if not _valid_int(lo) or not _valid_int(hi) or lo >= hi:
            raise GameError("bad-bounds", "区间必须是整数 lo < hi，按 [lo,hi) 工作")
        if lo < 0:
            raise GameError("bad-bounds", "库存资源下界不能为负")
        # Refuse a definition that would orphan existing stock; balancing is an
        # explicit business operation, never a silent clamp.
        high = self._max_stock(name)
        low = self._min_stock(name)
        if high >= hi or low < lo:
            raise GameError("bounds-conflict", f"现有 {name} 库存范围为 [{low},{high}]，不适应 [{lo},{hi})；先安排库存，不会静默截断。",
                            observed_min=low, observed_max=high)
        r["lo"], r["hi"] = lo, hi
        self._event("resource-bounds", f"{name} 的 T4 范围改为 [{lo},{hi})", actor=actor, public=True,
                    resource=name, lo=lo, hi=hi)
        return {"ok": True, "resource": name, "lo": lo, "hi": hi}

    def set_credit_upper(self, hi: int, *, actor: str = "T4") -> dict[str, Any]:
        return self.set_resource_bounds("credit", 0, hi, actor=actor)

    def _max_stock(self, name: str) -> int:
        values = self._stock_values(name)
        return max(values) if values else 0

    def _min_stock(self, name: str) -> int:
        values = self._stock_values(name)
        return min(values) if values else 0

    def _stock_values(self, name: str) -> list[int]:
        """Every materialized/missing stock bucket; missing is zero."""
        values: list[int] = []
        for inv in self.world["inventories"].values():
            values.append(int(inv.get(name, 0)))
        for u in self.world["units"].values():
            values.append(int(u.get("cargo", {}).get(name, 0)))
            if name == "credit":
                values.append(int(u.get("wallet", 0)))
        for acc in self.world["t3_accounts"].values():
            if name == "credit":
                values.append(int(acc.get("credit", 0)))
        return values

    def _assert_stock_bounds(self) -> None:
        """Keep the range declaration true for every stock holder.

        This is intentionally defined over the same buckets as the T4 range
        editor.  A shared definition prevents approval of a rule that some
        transaction paths do not honour.
        """
        for name, resource in self.world["resources"].items():
            lo, hi = int(resource.get("lo", 0)), int(resource.get("hi", 0))
            for value in self._stock_values(name):
                if value < lo or value >= hi:
                    raise GameError(
                        "stock-bounds-violation",
                        f"交易会使 {name} 库存变为 {value}，超出 [{lo},{hi})；整笔回滚。",
                        resource=name, value=value, lo=lo, hi=hi,
                    )

    def register_resource(self, name: str, display: str, unit_value: Any, usage: str,
                          *, lo: int = 0, hi: int = 100000, actor: str = "T4") -> dict[str, Any]:
        """Register a new layer resource with zero stock; never mints goods."""

        if actor not in ("T4", "dev"):
            raise GameError("unauthorized", "只有 T4/授权 DEBUG 可注册资源")
        if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{1,31}", name):
            raise GameError("bad-resource-name", "资源名只允许字母开头的 2–32 位标识")
        if name in self.world["resources"]:
            raise GameError("resource-exists", f"资源 {name} 已注册；不能覆盖定义")
        if not _valid_int(lo) or not _valid_int(hi) or lo < 0 or lo >= hi:
            raise GameError("bad-bounds", "范围必须为整数 [lo,hi)，且 lo<hi")
        if lo > 0:
            raise GameError("bad-bounds", f"新资源尚无任何库存，缺省值 0 不满足下界 {lo}；请以 lo=0 登记后再存入。")
        if not isinstance(display, str) or not display.strip():
            raise GameError("bad-resource", "注册资源必须有显示名")
        try:
            val = frac(unit_value)
        except ValueError as e:
            raise GameError("bad-value", str(e)) from e
        if val <= 0:
            raise GameError("bad-value", "登记价值必须为正")
        self.world["resources"][name] = {
            "name": name, "display": display.strip(), "unit_value": str(unit_value), "usage": usage or "未指定用途",
            "registered": True, "lo": lo, "hi": hi, "origin": f"{actor} 运行时注册", "visible": True,
        }
        self._event("resource-registered", f"注册资源 {name}（{display}，登记价 {val}，范围 [{lo},{hi})）；库存保持 0，图层自动出现",
                    actor=actor, public=True, resource=name)
        return {"ok": True, "resource": deepcopy(self.world["resources"][name]), "stock": 0}

    def _recipe_txn(self, recipe_id: str, t3_id: str, count: int, *, recovery: bool) -> dict[str, Any]:
        t3 = self._t3(t3_id)
        if not t3.get("active", True) or t3.get("disabled"):
            raise GameError("t3-disabled", f"{t3_id} 已失能，不能制造或回收")
        if not _valid_int(count) or count <= 0:
            raise GameError("bad-amount", "批次数量必须是正整数")
        rcp = self.world["recipes"].get(recipe_id)
        if rcp is None:
            raise GameError("no-recipe", f"没有配方 {recipe_id}")
        if bool(rcp.get("recovery")) != recovery:
            raise GameError("wrong-recipe-kind", "回收配方只能经回收入口执行，制造配方不能用于回收")
        if recipe_error(rcp, self.world["resources"]):
            raise GameError("invalid-recipe", recipe_error(rcp, self.world["resources"]) or "")
        g = self._ground(t3["x"], t3["y"])
        inputs = {k: int(v) * count for k, v in rcp["inputs"].items()}
        outputs = {k: int(v) * count for k, v in rcp["outputs"].items()}
        fee = int(rcp["fee"]) * count
        # Preconditions on the whole batch are checked before any decrement.
        for k, q in inputs.items():
            if int(g.get(k, 0)) < q:
                raise GameError("insufficient-input", f"制造原辅料不足：需要 {q} {k}，生产点地面 {g.get(k, 0)}；未扣行动费和其他原料")
        # For a recovery recipe, sale proceeds are output credit.  They cannot
        # be counted as available before valuation; all inputs are consumed.
        need_credit_fee = inputs.get("credit", 0) + fee
        if int(g.get("credit", 0)) < need_credit_fee:
            raise GameError("insufficient-fee", f"需要 credit 投入+行动费 {need_credit_fee}，地面 {g.get('credit', 0)} 不足；整批失败")
        # Check every resulting bucket bound before mutations.
        projected = deepcopy(g)
        for k, q in inputs.items():
            projected[k] = int(projected.get(k, 0)) - q
        for k, q in outputs.items():
            projected[k] = int(projected.get(k, 0)) + q
        projected["credit"] = projected.get("credit", 0) - fee
        for k, qty in projected.items():
            res = self._resource(k)
            if not (int(res["lo"]) <= qty < int(res["hi"])):
                raise GameError("inventory-bounds", f"配方结算后的 {k}={qty} 越界 [{res['lo']},{res['hi']})；未扣任何材料")
        # Commit all at once.
        for k, q in inputs.items():
            g[k] = int(g.get(k, 0)) - q
        g["credit"] = int(g.get("credit", 0)) - fee
        for k, q in outputs.items():
            g[k] = int(g.get(k, 0)) + q
            if g[k] == 0 and k != "credit":
                g.pop(k, None)
        val = recipe_valuation(rcp, self.world["resources"])
        ev = self._event(
            "recycle" if recovery else "manufacture",
            f"{t3_id} {'回收' if recovery else '制造'} {rcp['name']} ×{count}：投入 {inputs}，产出 {outputs}，行动费 {fee}，V_in={val['vin']} V_out={val['vout']}",
            actor=t3["owner"], owner=t3["owner"], t3=t3_id, recipe_id=recipe_id, count=count,
            inputs=inputs, outputs=outputs, fee=fee, vin=str(val["vin"]), vout=str(val["vout"]),
            extra_loss=str(val["extra_loss"]), strictly_lossy=True, location=[t3["x"], t3["y"]],
        )
        return {"ok": True, "recipe_id": recipe_id, "count": count, "inputs": inputs, "outputs": outputs,
                "fee": fee, "vin": str(val["vin"]), "vout": str(val["vout"]), "ground": deepcopy(g), "event": ev["seq"]}

    @_atomic
    def manufacture(self, recipe_id: str, t3_id: str, count: int = 1) -> dict[str, Any]:
        return self._recipe_txn(recipe_id, t3_id, count, recovery=False)

    @_atomic
    def recycle(self, recipe_id: str, t3_id: str, count: int = 1) -> dict[str, Any]:
        return self._recipe_txn(recipe_id, t3_id, count, recovery=True)

    # --------------------------------------------------------- variables/writes
    def register_cell_variable(self, name: str, *, default: Any = 0, lo: int = 0, hi: int = 100,
                               value_kind: str = "int", owner: str = "T4", description: str = "",
                               writable_by: str = "local_t1", actor: str = "T4") -> dict[str, Any]:
        if actor not in ("T4", "dev"):
            raise GameError("unauthorized", "只有 T4/授权 DEBUG 可注册 T1 逐格变量")
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.]{1,47}", name):
            raise GameError("bad-var-name", "变量名只允许字母开头的 2–48 位标识")
        if name.lower() == "tick" or name in ("var.tick",) or "tick" == name.split(".")[-1].lower():
            raise GameError("reserved-tick", "tick 是受保护的唯一底层只读变量，禁止注册同名变量或遮蔽")
        if self._var_def_by_name(name) is not None:
            raise GameError("var-exists", f"逐格变量 {name} 已定义；重名不重置、不覆盖")
        if value_kind not in ("int", "bool", "str"):
            raise GameError("bad-value-kind", "类型只支持 int/bool/str")
        if value_kind == "int":
            if not _valid_int(lo) or not _valid_int(hi) or lo >= hi:
                raise GameError("bad-bounds", "整数变量需要 lo<hi")
            if not _valid_int(default) or not lo <= default < hi:
                raise GameError("bad-default", "默认值不在 [lo,hi) 内；整个注册拒绝")
        elif value_kind == "bool":
            if not isinstance(default, bool):
                raise GameError("bad-default", "bool 变量默认值必须为布尔")
            lo, hi = 0, 2
        else:
            if not isinstance(default, str) or len(default) > 80:
                raise GameError("bad-default", "str 默认值不合法")
        vid = self._next_id("var")
        v = {
            "id": vid, "name": name, "tier": "T1", "scope": "cell", "value_kind": value_kind,
            "default": default, "lo": lo, "hi": hi, "owner": owner, "writable_by": writable_by,
            "description": description or "运行时注册的逐格变量", "origin": f"{actor} 运行时注册", "layer": True,
        }
        self.world["vars"].append(v)
        self.world["var_values"][vid] = {}
        self._event("var-registered", f"注册 T1 逐格变量 {name}，默认 {default}，范围 [{lo},{hi})；未写入任何格",
                    actor=actor, public=True, var_id=vid, name=name)
        return {"ok": True, "var": deepcopy(v)}

    def _validate_var_value(self, v: dict[str, Any], value: Any) -> Any:
        kind = v.get("value_kind", "int")
        if kind == "bool":
            if not isinstance(value, bool):
                raise GameError("bad-var-value", "该变量需要布尔值")
            return value
        if kind == "str":
            if not isinstance(value, str) or len(value) > 80:
                raise GameError("bad-var-value", "该变量需要不超过 80 字符的文本")
            return value
        if not _valid_int(value):
            raise GameError("bad-var-value", "该变量需要整数")
        if not int(v.get("lo", -10**9)) <= value < int(v.get("hi", 10**9)):
            raise GameError("out-of-bounds", f"值 {value} 不在 [{v.get('lo')},{v.get('hi')})；拒绝写入，不截断")
        return value

    def _set_cell_value(self, v: dict[str, Any], x: int, y: int, value: Any, actor: str) -> dict[str, Any]:
        self._require_in_room(x, y)
        old = self._cell_var_value(v, x, y)
        vals = self.world["var_values"].setdefault(v["id"], {})
        vals[_cell_key(x, y)] = value
        if v["name"] == "t4.body_active":
            self.world["t4"]["active"] = bool(value)
        self._event("var-write", f"{actor} 写 {v['name']}({x},{y})：{old}→{value}", actor=actor, owner=None,
                    cell=[x, y], var_id=v["id"], name=v["name"], before=old, after=value)
        return {"ok": True, "var_id": v["id"], "name": v["name"], "cell": [x, y], "before": old, "after": value}

    @_atomic
    def t4_set_cell_variable(self, var_id: str, x: int, y: int, value: Any, *, actor: str = "T4") -> dict[str, Any]:
        if actor not in ("T4", "dev"):
            raise GameError("forbidden-field", "普通 T3、T2 或卡不能直接修改 T4 的范围/变量；需由 T4 受控校验入口写入")
        if not self.world["t4"].get("active", True) and actor == "T4":
            raise GameError("t4-inactive", "T4 已失活，变量仍保留但 T4 写入入口停用")
        v = self._var_def(var_id) or self._var_def_by_name(var_id)
        if v is None:
            raise GameError("undefined-var", f"未定义变量 {var_id}")
        if v["name"] == "tick":
            raise GameError("readonly-tick", "tick 是底层唯一只读变量，任何角色（含 T4、DEBUG）都不能直写、冻结或遮蔽")
        if v.get("scope") not in ("cell", "t4_body"):
            raise GameError("wrong-scope", "此入口只写逐格 T1 变量")
        value = self._validate_var_value(v, value)
        return self._set_cell_value(v, x, y, value, "T4")

    @_atomic
    def write_local_t1(self, unit_id: str, var_id: str, x: int, y: int, value: Any, *,
                       request_owner: str | None = None) -> dict[str, Any]:
        """A same-cell T1 write request from a concrete, living unit.

        The caller names a unit, never an actor string.  Its current position
        and owner are authoritative, so a script cannot pretend to be a remote
        ``local_t1@x,y`` or borrow another player's unit.  T4-only body
        variables remain behind the formal T4 defense.
        """

        v = self._var_def(var_id) or self._var_def_by_name(var_id)
        if v is None:
            raise GameError("undefined-var", f"未定义变量 {var_id}")
        if v["name"] == "tick" or v["id"] == "var.tick":
            raise GameError("readonly-tick", "tick 对所有写入者只读；不能以局部副本遮蔽或冻结")
        unit = self.world["units"].get(unit_id)
        if unit is None:
            raise GameError("no-unit", f"实体 {unit_id} 不存在")
        if request_owner is not None and unit.get("owner") != request_owner:
            raise GameError("ownership", "只能让自己的单位执行局部写入。")
        if not unit.get("alive"):
            raise GameError("inactive-unit", "失能单位不能执行局部写入。")
        if (int(unit["x"]), int(unit["y"])) != (x, y):
            raise GameError("remote-write", "远处 T1 不能写其他格的本体变量")
        actor = f"local_t1@{x},{y}"
        if not self.world["t4"].get("defended", True) and x == self.world["t4"]["x"] and y == self.world["t4"]["y"]:
            if v.get("owner") == "T4" and v.get("writable_by") == "local_t1_when_undefended" and self.world["t4"].get("active", True):
                value = self._validate_var_value(v, value)
                return self._set_cell_value(v, x, y, value, actor)
        if v.get("owner") == "T4":
            if self.world["t4"].get("defended", True):
                raise GameError("t4-defense", "正式 T4 防御在提交前拦截：T4 本体变量只接受 T4，普通 T1 不能写入")
            raise GameError("forbidden-field", "该变量在本世界不可由普通 T1 写入")
        if v.get("writable_by") == "local_t1":
            value = self._validate_var_value(v, value)
            return self._set_cell_value(v, x, y, value, actor)
        raise GameError("forbidden-field", "作用域/权限不允许这次写入")

    # ------------------------------------------------------- world construction
    @classmethod
    def new_world(cls, *, blank: bool = False, storage_path: str | os.PathLike | None = None,
                  mode: str | None = None) -> "WorldEngine":
        """Create a self-contained v1.2 sandbox with exact, integer economy.

        Nothing in this method contacts a model service.  ``blank`` removes the
        pre-installed worker and the loaded demonstration card while retaining
        the public preset library and a separate practice budget.
        """

        mode = mode or ("blank" if blank else "formal")
        if mode not in ("tutorial", "formal", "blank"):
            raise GameError("bad-mode", "场景只能是 tutorial、formal 或 blank")
        if mode == "blank":
            blank = True
        world: dict[str, Any] = {
            "format": WORLD_FORMAT, "rules_version": RULES_VERSION,
            "mode": mode,
            "world_id": f"world.{uuid.uuid4().hex[:10]}",
            "title": {"tutorial": "OR D I V A · 炉心工坊练习", "formal": "OR D I V A · 双庭世界", "blank": "OR D I V A · 空白注册实验"}[mode],
            "tick": 0, "event_seq": 0, "counter": 0, "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "cache_epoch": 1, "world_epoch": 1, "command_receipts": {},
            "grid": {"w": 16, "h": 10, "tile": 52, "name": "双庭世界 16×10"},
            "rooms": [
                {"id": "room.alpha", "name": "炉心工坊", "x": 1, "y": 1, "w": 7, "h": 8, "owner": "owner", "tint": "#26372f"},
                {"id": "room.beta", "name": "回响庭院", "x": 8, "y": 1, "w": 7, "h": 8, "owner": "rival", "tint": "#302b3f"},
            ],
            "hosts": {
                # v1.2 trial parameters: each Host starts with 10 model
                # credits.  Two preloaded presets cost 2 each, leaving 6.
                "owner": {"name": "玩家 A", "title": "炉心工坊", "color": "#e7b85b", "quota": 10, "max": 10, "regen_amount": 2},
                "rival": {"name": "玩家 B", "title": "回响庭院", "color": "#bca6ff", "quota": 10, "max": 10, "regen_amount": 2},
            },
            "load_fee": 1,
            "t4": {
                "id": "t4.body", "name": "原住民 · T4 本体", "x": 7, "y": 4, "active": True,
                "defended": True, "defense_level": 2, "note": "正式防御仅在受控入口受理与 T4 本体同格的局部写入。",
            },
            "resources": deepcopy(RESOURCE_DEFAULTS),
            "recipes": deepcopy(RECIPE_DEFAULTS),
            "cards": [], "card_versions": {},
            "sources": [
                {"id": "source.alpha", "name": "炉心负熵泉", "x": 2, "y": 2, "period": 10, "issue_amount": 2,
                 "initial_stock": 200, "last_settled_tick": 0, "cumulative_issued": 200, "observers": []},
                {"id": "source.beta", "name": "回响负熵泉", "x": 12, "y": 2, "period": 10, "issue_amount": 2,
                 "initial_stock": 200, "last_settled_tick": 0, "cumulative_issued": 200, "observers": []},
            ],
            "inventories": {},
            "units": {}, "occ": {}, "t3s": {}, "t3_accounts": {},
            "vars": [], "var_values": {},
            "events": [], "ledger": [], "host_ledger": [],
            "stats": {"created_tick": 0, "actions": 0, "delivered": 0, "destroyed": 0, "produced": 0},
            "tutorial_reset_count": 0,
        }
        # layer vars.  tick is a reserved underlying scalar, not a writable row.
        def vdef(vid: str, name: str, tier: str, scope: str, default: Any, *, desc: str, owner: str = "T4",
                writable_by: str = "dev", lo: int = 0, hi: int = 100, kind: str = "int") -> None:
            world["vars"].append({
                "id": vid, "name": name, "tier": tier, "scope": scope, "value_kind": kind, "default": default,
                "lo": lo, "hi": hi, "owner": owner, "writable_by": writable_by, "description": desc, "origin": "内置", "layer": True,
            })
            world["var_values"][vid] = {}
        vdef("var.tick", "tick", "T1", "global", 0, desc="唯一底层只读时间；不落层、不可写、不可遮蔽", kind="int", lo=0, hi=10**9)
        vdef("var.obstacle.durability", "obstacle.durability", "T1", "cell", 0, desc="自然障碍耐久；0 表示空；归零后解除阻挡与遮挡", owner="T4", writable_by="dev", lo=0, hi=100)
        vdef("var.t4.body_active", "t4.body_active", "T4V", "t4_body", True, desc="T4 本体活性；正式防御下普通 T1 不可写", owner="T4", writable_by="local_t1_when_undefended", kind="bool", lo=0, hi=2)
        vdef("var.claim.signal", "claim.signal", "T1", "cell", 0, desc="T1 本格地权信号，仅同格可写", owner="player", writable_by="local_t1", lo=0, hi=100)
        vdef("var.claim.marked", "claim.marked", "T1", "cell", False, desc="本格是否已被占用标记", owner="player", writable_by="local_t1", kind="bool", lo=0, hi=2)
        vdef("var.world.rumor", "world.rumor", "T1", "cell", 0, desc="环境传闻：普通读取不返回其真实值", owner="T4", writable_by="dev", lo=0, hi=100)

        # Initial ground stock and natural obstacles.  These are ordinary
        # inventories/var cells, not a parallel hidden economy.
        world["inventories"]["cell:2,2"] = {"credit": 200}
        world["inventories"]["cell:12,2"] = {"credit": 200}
        # The core ground bucket IS the production account.  A new world gets
        # the explicitly recorded T4 setup grant of 100; defense is a separate
        # zero-initialised account and is never the player's production cash.
        world["inventories"]["cell:2,4"] = {"credit": 100}
        world["inventories"]["cell:13,4"] = {"credit": 100}
        obstacle_cells = [(4, 3), (4, 4), (5, 5), (10, 5), (9, 3)]
        for ox, oy in obstacle_cells:
            world["var_values"]["var.obstacle.durability"][_cell_key(ox, oy)] = 42
        world["var_values"]["var.world.rumor"][_cell_key(6, 6)] = 3

        eng = cls(world, storage_path=storage_path)
        eng.install_preset_library()
        # Positive-energy players, each with their own T3 and defense account.
        t3_a = {
            "id": "t3.alpha", "name": "炉心本体", "owner": "owner", "x": 2, "y": 4, "hp": 100, "max_hp": 100,
            "vision": 3, "active": True, "disabled": False, "disabled_reason": "",
            "defense_enabled": False, "defense_active": False, "invaded_by": None, "invaded_at": None,
            "control_slot": None, "policy": {"inventory": "open", "whitelist": [], "intercept_enabled": False}, "inventory": "open",
        }
        t3_b = {
            "id": "t3.beta", "name": "回响本体", "owner": "rival", "x": 13, "y": 4, "hp": 100, "max_hp": 100,
            "vision": 3, "active": True, "disabled": False, "disabled_reason": "",
            "defense_enabled": False, "defense_active": False, "invaded_by": None, "invaded_at": None,
            "control_slot": None, "policy": {"inventory": "open", "whitelist": [], "intercept_enabled": False}, "inventory": "open",
        }
        for t in (t3_a, t3_b):
            eng.world["t3s"][t["id"]] = t
            eng.world["t3_accounts"][t["id"]] = {"credit": 0}
            if mode != "tutorial" or t["id"] == "t3.alpha":
                eng._event(
                    "world-grant", f"T4 初始化 {t['id']} 核心地面余额 100（非采集或生产收入）",
                    actor="T4", public=True, recipient=t["owner"], t3=t["id"], resource="credit", amount=100,
                    ground={"before": 0, "after": 100}, origin="t4-initial-setup",
                )
        for src in eng.world["sources"]:
            if mode != "tutorial" or src["id"] == "source.alpha":
                eng._event(
                    "issuance-initial", f"T4 为 {src['id']} 登记初始可采集库存 {src['initial_stock']}；不是周期结算新增",
                    actor="T4", public=True, source=src["id"], amount=src["initial_stock"],
                    balance_after=src["initial_stock"], origin="t4-initial-source-stock",
                )
        if not blank:
            # A pre-installed default collector gives the tutorial a real first
            # delivery without handing it free stock at the core.
            uid = eng._next_id("u")
            d = T2_DEFS["collector"]
            card = eng._default_building_card("collector")
            eng.world["units"][uid] = {
                "id": uid, "owner": "owner", "kind": "collector", "name": d["name"], "x": 2, "y": 4,
                "hp": int(d["hp"]), "max_hp": int(d["hp"]), "alive": True, "wallet": 8,
                "cargo": {}, "capacity": int(d["capacity"]), "vision": int(d["vision"]), "attack": int(d["attack"]),
                "range": int(d["range"]), "movable": True, "intent": "gather", "created_at_tick": 0,
                "produced_price": 0, "book_value": int(d["initial_value"]), "gift": True,
                "card": {
                    "id": card["id"], "version": card["version"], "name": card["name"], "scope": card["scope"],
                    "params": deepcopy(card["params"]), "rules": deepcopy(card["rules"]), "source": card["source"], "loaded_at": 0,
                },
                "card_history": [{"id": card["id"], "version": card["version"], "tick": 0}],
            }
            eng.world["occ"]["2,4"] = uid
            if mode == "formal":
                # Both screens in the LAN practice have an autonomous actor.
                # B's starter is a separate unit with its own wallet/owner; it
                # shares no identity, quota or inventory with A's worker.
                rid = eng._next_id("u")
                eng.world["units"][rid] = {
                    "id": rid, "owner": "rival", "kind": "collector", "name": "回响采集员", "x": 13, "y": 4,
                    "hp": int(d["hp"]), "max_hp": int(d["hp"]), "alive": True, "wallet": 8,
                    "cargo": {}, "capacity": int(d["capacity"]), "vision": int(d["vision"]), "attack": int(d["attack"]),
                    "range": int(d["range"]), "movable": True, "intent": "gather", "created_at_tick": 0,
                    "produced_price": 0, "book_value": int(d["initial_value"]), "gift": True,
                    "card": {"id": card["id"], "version": card["version"], "name": card["name"], "scope": card["scope"],
                             "params": deepcopy(card["params"]), "rules": deepcopy(card["rules"]),
                             "source": card["source"], "loaded_at": 0},
                    "card_history": [{"id": card["id"], "version": card["version"], "tick": 0}],
                }
                eng.world["occ"]["13,4"] = rid
        if mode == "tutorial":
            # The tutorial is a genuinely single-room, single-T3 instance.  No
            # hidden rival room or trial capability is left in the save.
            world["rooms"] = [r for r in world["rooms"] if r["id"] == "room.alpha"]
            world["hosts"].pop("rival", None)
            world["t3s"].pop("t3.beta", None)
            world["t3_accounts"].pop("t3.beta", None)
            world["sources"] = [s for s in world["sources"] if s["id"] == "source.alpha"]
            for layer in ("inventories", "var_values"):
                for layer_key in list(world[layer]):
                    if layer == "inventories":
                        if not str(layer_key).startswith("cell:"):
                            continue
                        sx, sy = _parse_cell_key(str(layer_key)[5:])
                    else:
                        # Non-cell variables keep their unset defaults; cell
                        # overrides outside this single-room scene are removed.
                        if layer_key != "var.world.rumor" and layer_key != "var.obstacle.durability":
                            continue
                        for ck in list(world[layer][layer_key]):
                            cx, cy = _parse_cell_key(ck)
                            if eng.room_at(cx, cy) is None:
                                world[layer][layer_key].pop(ck, None)
                        continue
                    if eng.room_at(sx, sy) is None:
                        world[layer].pop(layer_key, None)
        eng._refresh_source_observers()
        eng._event("world", f"建立 v1.2 场景（{mode}）：" + ("空白练习，无预装工人和已装载卡。" if blank else "预装一名采集员，规则仍由 DSL 执行。"), actor="T4", public=True)
        return eng

    @classmethod
    def load_world(cls, path: str | os.PathLike) -> "WorldEngine":
        p = Path(path)
        if not p.exists():
            raise GameError("no-save", f"存档不存在：{p}")
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise GameError("bad-save", f"存档无法读取：{exc}") from exc
        if not isinstance(raw, dict):
            raise GameError("bad-save", "存档顶层必须是对象")
        if raw.get("rules_version") != RULES_VERSION:
            raise GameError("rules-version", "存档规则版本不是 ordiva-rules-v1.2，拒绝静默迁移")
        # Before world_epoch existed, the tutorial still kept the rival
        # room's ground stock and obstacle overrides after dropping the room
        # itself.  Those records are unreachable, unlike a modern save with an
        # out-of-room record (which must remain a hard corruption error).
        legacy_tutorial = raw.get("mode") == "tutorial" and "world_epoch" not in raw
        # Older drafts of this same v1.2 build may lack additive convenience
        # keys.  They are defaulted, never silently reinterpreted.
        raw.setdefault("t3_accounts", {})
        raw.setdefault("ledger", [])
        raw.setdefault("host_ledger", [])
        raw.setdefault("cache_epoch", 1)
        raw.setdefault("world_epoch", 1)
        raw.setdefault("command_receipts", {})
        raw.setdefault("stats", {"created_tick": raw.get("tick", 0), "actions": 0, "delivered": 0, "destroyed": 0, "produced": 0})
        # Only fill keys whose absence has one unambiguous historical default.
        # Wrong-typed structures are left intact for the integrity validator,
        # so malformed JSON produces GameError instead of AttributeError.
        t3s = raw.get("t3s")
        if isinstance(raw["t3_accounts"], dict) and isinstance(t3s, dict):
            for tid in t3s:
                raw["t3_accounts"].setdefault(tid, {"credit": 0})
        for t in (t3s or {}).values() if isinstance(t3s, dict) else ():
            if not isinstance(t, dict):
                continue
            policy = t.get("policy")
            if "policy" not in t:
                t["policy"] = {"inventory": t.get("inventory", "open"), "whitelist": []}
            elif isinstance(policy, dict):
                policy.setdefault("whitelist", [])
            if "inventory" not in t and isinstance(policy, dict):
                t["inventory"] = policy.get("inventory", "open")
            t.setdefault("defense_enabled", False)
            t.setdefault("defense_active", False)
        eng = cls(raw, storage_path=p)
        if legacy_tutorial:
            removed = eng._prune_legacy_tutorial_remnants()
            if removed["inventory_cells"] or removed["var_cells"]:
                # Prove that the remaining world is fully valid before the
                # migration records its own revision and audit event.
                eng._check_loaded_integrity()
                eng.world["cache_epoch"] = int(eng.world["cache_epoch"]) + 1
                eng.world["world_epoch"] = int(eng.world["world_epoch"]) + 1
                eng.load_migrations.append(removed)
                inv_count = len(removed["inventory_cells"])
                var_count = sum(len(v) for v in removed["var_cells"].values())
                eng._event(
                    "legacy-tutorial-cleanup",
                    f"兼容旧教程存档：移除 {inv_count} 个不可达地面库存格、"
                    f"{var_count} 个房外变量单元覆盖；可达资产未改变",
                    actor="T4", public=True, origin="legacy-tutorial-cleanup",
                    removed_inventories=removed["inventory_cells"],
                    removed_var_cells=removed["var_cells"],
                )
        eng._check_loaded_integrity()
        return eng

    def _prune_legacy_tutorial_remnants(self) -> dict[str, Any]:
        """Drop only the two unreachable layer types left by old tutorials.

        The caller limits this to a pre-epoch tutorial save.  Structural
        checks stay conservative here; malformed containers are left for the
        real integrity validator to reject with a stable GameError.
        """
        empty: dict[str, Any] = {"inventory_cells": [], "var_cells": {}}
        rooms = self.world.get("rooms")
        if not isinstance(rooms, list) or not rooms or any(
            not isinstance(room, dict)
            or any(not _valid_int(room.get(key)) for key in ("x", "y", "w", "h"))
            for room in rooms
        ):
            return empty
        removed_inventories: list[str] = []
        inventories = self.world.get("inventories")
        if isinstance(inventories, dict):
            for key in list(inventories):
                if not isinstance(key, str) or not key.startswith("cell:"):
                    continue
                try:
                    x, y = _parse_cell_key(key[5:])
                except (TypeError, ValueError):
                    continue
                if self.room_at(x, y) is None:
                    removed_inventories.append(key)
                    inventories.pop(key, None)
        removed_cells: dict[str, list[str]] = {}
        var_values = self.world.get("var_values")
        if isinstance(var_values, dict):
            for var_id, cells in var_values.items():
                if not isinstance(cells, dict):
                    continue
                removed: list[str] = []
                for cell in list(cells):
                    if not isinstance(cell, str):
                        continue
                    try:
                        x, y = _parse_cell_key(cell)
                    except (TypeError, ValueError):
                        continue
                    if self.room_at(x, y) is None:
                        removed.append(cell)
                        cells.pop(cell, None)
                if removed:
                    removed_cells[str(var_id)] = sorted(removed)
        return {"inventory_cells": sorted(removed_inventories), "var_cells": removed_cells}

    # ------------------------------------------------------ T3 policies & defense
    def _require_active_t3(self, t3_id: str) -> dict[str, Any]:
        t = self._t3(t3_id)
        if not t.get("active", True) or t.get("disabled"):
            raise GameError("t3-disabled", f"{t3_id} 已失能：{t.get('disabled_reason') or '不能执行本体行动'}")
        return t

    def _t3_account(self, t3_id: str) -> dict[str, Any]:
        return self.world["t3_accounts"].setdefault(t3_id, {"credit": 0})

    def _apply_policy(self, t3: dict[str, Any], mode: str, *, actor: str, public: bool = True) -> dict[str, Any]:
        if mode not in ("open", "blocked"):
            raise GameError("bad-policy", "库存政策只能是 open 或 blocked")
        before = t3.get("policy", {}).get("inventory", "open")
        t3.setdefault("policy", {"inventory": before, "whitelist": []})["inventory"] = mode
        t3["inventory"] = mode
        ev = self._event("inventory-policy", f"{t3['id']} 核心库存政策：{before}→{mode}；白名单按 exact(actor,action,target) 放行",
                         actor=actor, owner=t3["owner"], t3=t3["id"], before=before, after=mode, public=False)
        return {"ok": True, "t3_id": t3["id"], "before": before, "after": mode, "event": ev["seq"]}

    @_atomic
    def set_inventory_policy(self, t3_id: str, mode: str, *, actor: str | None = None) -> dict[str, Any]:
        t = self._require_active_t3(t3_id)
        return self._apply_policy(t, mode, actor=actor or t["owner"])

    @_atomic
    def whitelist_add(self, t3_id: str, actor: str, target: str | None = None, action: str = "deliver", *,
                      operator: str | None = None) -> dict[str, Any]:
        t = self._require_active_t3(t3_id)
        if action != "deliver":
            raise GameError("bad-whitelist", "白名单只放行同格的交付动作 deliver")
        target = target or t3_id
        if target != t3_id:
            raise GameError("bad-whitelist", "白名单放行必须指向当前本体核心")
        wl = t["policy"].setdefault("whitelist", [])
        entry = {"actor": actor, "action": action, "target": target}
        if entry not in wl:
            wl.append(entry)
            self._event("whitelist-add", f"{t3_id} 白名单 + {actor} / {action} / {target}",
                        actor=operator or t["owner"], owner=t["owner"], t3=t3_id, entry=deepcopy(entry))
        return {"ok": True, "t3_id": t3_id, "entry": entry, "whitelist": deepcopy(wl)}

    @_atomic
    def whitelist_remove(self, t3_id: str, actor: str, target: str | None = None, action: str = "deliver", *,
                         operator: str | None = None) -> dict[str, Any]:
        t = self._require_active_t3(t3_id)
        target = target or t3_id
        wl = t["policy"].setdefault("whitelist", [])
        entry = {"actor": actor, "action": action, "target": target}
        if entry not in wl:
            raise GameError("not-whitelisted", "白名单中没有这项放行")
        wl.remove(entry)
        self._event("whitelist-remove", f"{t3_id} 白名单 − {actor} / {action} / {target}",
                    actor=operator or t["owner"], owner=t["owner"], t3=t3_id, entry=entry)
        return {"ok": True, "t3_id": t3_id, "whitelist": deepcopy(wl)}

    @_atomic
    def fund_defense(self, t3_id: str, amount: int, *, operator: str | None = None) -> dict[str, Any]:
        """Top up a T3 defense account from its core ground; never mints."""

        t = self._t3(t3_id)
        if t.get("invaded_by"):
            raise GameError("t3-invaded", "T3 已被攻入；失守本体不能自救、补款或主动重启")
        if not _valid_int(amount) or amount <= 0:
            raise GameError("bad-amount", "防御专户充值必须为正整数")
        g = self._ground(t["x"], t["y"])
        need = amount + PRODUCE_ACTION_FEE
        if int(g.get("credit", 0)) < need:
            raise GameError("insufficient-funds", f"充值 {amount} + 行动费 1 需要 {need}，核心地面只有 {g.get('credit', 0)}；未转账")
        acc = self._t3_account(t3_id)
        before = int(acc.get("credit", 0))
        g["credit"] = int(g.get("credit", 0)) - need
        acc["credit"] = before + amount
        if t.get("defense_enabled") and not t.get("defense_active") and not t.get("invaded_by") and acc["credit"] >= T3_MAINTENANCE:
            t["defense_active"] = True
            t["defense_reason"] = ""
        ev = self._event("defense-fund", f"{t3_id} 防御专户 +{amount}（地面 −{need}：含行动费 1），{before}→{acc['credit']}",
                         actor=operator or t["owner"], owner=t["owner"], t3=t3_id, amount=amount, before=before, after=acc["credit"], ground_after=g["credit"])
        return {"ok": True, "t3_id": t3_id, "account": acc["credit"], "ground": g["credit"], "event": ev["seq"]}

    @_atomic
    def set_defense(self, t3_id: str, *, enabled: bool, intercept: bool | None = None, operator: str | None = None) -> dict[str, Any]:
        t = self._t3(t3_id)
        if t.get("invaded_by"):
            raise GameError("t3-invaded", "被攻入的 T3 无法主动恢复")
        acc = self._t3_account(t3_id)
        t["defense_enabled"] = bool(enabled)
        t["defense_active"] = bool(enabled and int(acc.get("credit", 0)) >= T3_MAINTENANCE and t.get("active", True))
        t["defense_reason"] = "" if t["defense_active"] else ("防御维护费不足，本期防御失效；充值后可恢复" if enabled else "")
        if intercept is not None:
            t.setdefault("policy", {})["intercept_enabled"] = bool(intercept)
        ev = self._event("defense-toggle", f"{t3_id} 防御开关 {'ON' if enabled else 'OFF'}；拦截姿态 {bool(t['policy'].get('intercept_enabled', False))}；专户 {acc.get('credit', 0)}",
                         actor=operator or t["owner"], owner=t["owner"], t3=t3_id, enabled=bool(enabled), intercept=bool(t["policy"].get("intercept_enabled", False)), active=t["defense_active"])
        return {"ok": True, "t3_id": t3_id, "enabled": t["defense_enabled"], "active": t["defense_active"], "account": acc.get("credit", 0), "event": ev["seq"]}

    @_atomic
    def fund_unit(self, unit_id: str, amount: int, *, t3_id: str | None = None) -> dict[str, Any]:
        """R38: replenish a nearby unit from core ground, paying action fee 1."""

        u = self._unit(unit_id)
        t = self._require_active_t3(t3_id or u["owner"] and self._owner_t3(u["owner"], u["x"], u["y"])["id"])
        if t["owner"] != u["owner"]:
            raise GameError("ownership", "只能给自己的 T2 续款")
        d = abs(u["x"] - t["x"]) + abs(u["y"] - t["y"])
        if d > 1:
            raise GameError("too-far", "续款需在核心同格或相邻 1 格内交接")
        if not _valid_int(amount) or amount <= 0:
            raise GameError("bad-amount", "续款额必须为正整数")
        g = self._ground(t["x"], t["y"])
        if int(g.get("credit", 0)) < amount + PRODUCE_ACTION_FEE:
            raise GameError("insufficient-funds", f"续款 {amount} + 行动费 1 需要 {amount + PRODUCE_ACTION_FEE}，核心地面 {g.get('credit', 0)} 不足；钱包未变")
        hi = int(self._resource("credit")["hi"])
        if int(u["wallet"]) + amount >= hi:
            raise GameError("inventory-bounds", "续款后单位钱包越界")
        before = int(u["wallet"])
        g["credit"] = int(g.get("credit", 0)) - amount - PRODUCE_ACTION_FEE
        u["wallet"] = before + amount
        ev = self._event("fund-unit", f"{t['id']} → {unit_id} 续款 {amount}，地面另扣行动费 1；钱包 {before}→{u['wallet']}",
                         actor=t["owner"], owner=t["owner"], unit=unit_id, amount=amount, before=before, after=u["wallet"], ground_after=g["credit"])
        return {"ok": True, "unit_id": unit_id, "wallet_before": before, "wallet_after": u["wallet"], "ground_after": g["credit"], "event": ev["seq"]}

    # -------------------------------------------------- card execution / ticks
    def _unit_action(self, unit: dict[str, Any], then: list[Any], card: dict[str, Any],
                     ctx: dict[str, Any]) -> dict[str, Any]:
        """Execute one already-validated DSL action atomically for a T2."""

        op = then[0]
        try:
            if op == "wait":
                return {"action": "wait", "executed": False, "unit": unit["id"]}
            if op == "gather_once":
                if not T2_DEFS.get(unit["kind"], {}).get("can_gather"):
                    raise GameError("cannot-gather", f"{unit['kind']} 类 T2 没有采集能力；该动作无副作用")
                r = self._gather_once(unit, card)
                self.world["stats"]["actions"] = int(self.world["stats"].get("actions", 0)) + 1
                return r
            if op == "begin_return":
                before = unit.get("intent", "gather")
                unit["intent"] = "return"
                ev = self._event("begin-return", f"{unit['id']} 回运意图 {before}→return；此动作不收费",
                                 actor=unit["owner"], owner=unit["owner"], unit=unit["id"], before=before, after="return")
                return {"action": "begin_return", "executed": True, "unit": unit["id"], "event": ev["seq"]}
            if op == "step_toward":
                target = then[1]
                tgt_obj = None
                if target == "target":
                    tgt_obj, _ = self._choose_target(unit)
                step = self._next_step_toward(unit, target, tgt_obj)
                if step is None:
                    return {"action": "step_toward", "executed": False, "unit": unit["id"], "reason": "no-path"}
                r = self._move_unit(unit, step[0], step[1], reason=f"step-toward-{target}")
                self.world["stats"]["actions"] = int(self.world["stats"].get("actions", 0)) + 1
                return r
            if op == "deliver":
                resource = then[1]
                amount = dsl.evaluate(then[2], ctx)
                if not _valid_int(amount) or amount <= 0:
                    raise GameError("bad-amount", "交付数量必须求值为正整数")
                if resource == "credit":
                    r = self._deliver_from_unit(unit, int(amount))
                else:
                    r = self._deliver_other_from_unit(unit, resource, int(amount))
                self.world["stats"]["actions"] = int(self.world["stats"].get("actions", 0)) + 1
                return r
            if op == "replenish_wallet":
                target_wallet = dsl.evaluate(then[1], ctx)
                if not _valid_int(target_wallet) or target_wallet <= 0:
                    raise GameError("bad-amount", "补给目标钱包余额必须求值为正整数")
                topup = int(target_wallet) - int(unit["wallet"])
                if topup <= 0:
                    return {"action": "replenish_wallet", "executed": False, "unit": unit["id"], "reason": "already-sufficient"}
                core = self._owner_t3(unit["owner"], unit["x"], unit["y"])
                if unit["x"] != core["x"] or unit["y"] != core["y"]:
                    raise GameError("not-at-core", "自动补给只能在本体同格从核心地面余额发起")
                r = self.fund_unit(unit["id"], topup, t3_id=core["id"])
                self.world["stats"]["actions"] = int(self.world["stats"].get("actions", 0)) + 1
                r["action"] = "replenish_wallet"
                return r
            if op == "collect":
                resource = then[1]
                amount = dsl.evaluate(then[2], ctx)
                if resource != "credit":
                    raise GameError("cannot-collect", "本世界只有 credit 可从负熵点地面库存采集")
                if not _valid_int(amount) or amount <= 0:
                    raise GameError("bad-amount", "采集数量必须求值为正整数")
                if not T2_DEFS.get(unit["kind"], {}).get("can_gather"):
                    raise GameError("cannot-gather", f"{unit['kind']} 类 T2 没有采集能力")
                r = self._collect_from_ground(unit, int(amount), reserve_check=int(card.get("params", {}).get("reserve", 0)))
                self.world["stats"]["actions"] = int(self.world["stats"].get("actions", 0)) + 1
                return r
            if op == "attack":
                if then[1] not in ("nearest_hostile", "target"):
                    raise GameError("bad-target", "未知攻击目标")
                try:
                    r = self._use_attack(unit, card=card)
                except GameError as exc:
                    if exc.code == "no-target":
                        return {"action": "attack", "executed": False, "unit": unit["id"], "reason": "no-target"}
                    raise
                self.world["stats"]["actions"] = int(self.world["stats"].get("actions", 0)) + 1
                return r
            if op == "guard":
                try:
                    r = self._use_attack(unit, guard=True, card=card)
                except GameError as exc:
                    if exc.code in ("no-target", "guard-range"):
                        return {"action": "guard", "executed": False, "unit": unit["id"], "reason": exc.code}
                    raise
                self.world["stats"]["actions"] = int(self.world["stats"].get("actions", 0)) + 1
                return r
            if op == "survey":
                val = dsl.evaluate(then[1], ctx)
                ev = self._event("survey", f"{unit['id']} 观察本卡可见字段 → {val}",
                                 actor=unit["owner"], owner=unit["owner"], unit=unit["id"], field=str(then[1]), value=val)
                return {"action": "survey", "executed": True, "unit": unit["id"], "value": val, "event": ev["seq"]}
            if op == "enable_vision":
                radius = int(then[1])
                before = int(unit.get("vision", 3))
                unit["vision"] = max(before, radius)
                ev = self._event("vision", f"{unit['id']} 启用视距 {radius}（{before}→{unit['vision']}）",
                                 actor=unit["owner"], owner=unit["owner"], unit=unit["id"], radius=radius, vision_after=unit["vision"])
                return {"action": "enable_vision", "executed": True, "unit": unit["id"], "vision": unit["vision"], "event": ev["seq"]}
            if op in ("produce", "produce_from_preset"):
                raise GameError("wrong-scope", "T2 不能执行 T3 的生产动作")
            if op == "set_policy":
                raise GameError("wrong-scope", "T2 不能设置 T3 库存政策")
            raise GameError("unknown-action", f"未知动作 {op}")
        except dsl.CardError as exc:
            raise GameError(exc.code if hasattr(exc, "code") else "invalid-card", str(exc)) from exc

    def _deliver_other_from_unit(self, unit: dict[str, Any], resource: str, amount: int) -> dict[str, Any]:
        """Same-cell delivery of a non-credit material to the owner's core."""

        core = self._owner_t3(unit["owner"], unit["x"], unit["y"])
        if unit["x"] != core["x"] or unit["y"] != core["y"]:
            raise GameError("not-at-core", "交付非 credit 货物也必须与己方核心同格")
        r = self._resource(resource)
        if int(unit.get("cargo", {}).get(resource, 0)) < amount:
            raise GameError("insufficient-cargo", f"随身 {resource} 不足 {amount}")
        self._policy_permits_delivery(unit)
        if int(unit["wallet"]) < DELIVER_FEE:
            raise GameError("insufficient-fee", "交付费不足 1；货物和费用未变")
        g = self._ground(core["x"], core["y"])
        after = int(g.get(resource, 0)) + amount
        if not int(r["lo"]) <= after < int(r["hi"]):
            raise GameError("inventory-bounds", f"核心地面 {resource} 交付后越界；未扣费")
        unit["wallet"] -= DELIVER_FEE
        self._cargo_add(unit, resource, -amount)
        g[resource] = after
        unit["intent"] = "gather"
        ev = self._event("deliver", f"{unit['id']} 向 {core['id']} 交付 {amount} {resource}，交付费 1；随身 {unit.get('cargo', {}).get(resource, 0)}",
                         actor=unit["owner"], owner=unit["owner"], unit=unit["id"], resource=resource, amount=amount, fee=DELIVER_FEE, wallet_after=unit["wallet"])
        return {"ok": True, "action": "deliver", "unit": unit["id"], "resource": resource, "amount": amount, "fee": DELIVER_FEE, "event": ev["seq"]}

    def _policy_permits_delivery(self, unit: dict[str, Any]) -> None:
        core = self._owner_t3(unit["owner"], unit["x"], unit["y"])
        pol = core.setdefault("policy", {"inventory": core.get("inventory", "open"), "whitelist": []})
        if pol.get("inventory", "open") == "blocked":
            entry = {"actor": unit["id"], "action": "deliver", "target": core["id"]}
            if entry not in pol.get("whitelist", []):
                raise GameError("inventory-blocked", f"{unit['id']} 不在 {core['id']} 的交付白名单中；库存政策 blocked，deliver 被拒，钱包/货物未变")

    @_atomic
    def execute_unit(self, unit_id: str) -> dict[str, Any]:
        """Run the first matching rule of a unit's loaded card once."""

        unit = self._unit(unit_id)
        card = unit.get("card")
        if not card:
            return {"unit": unit_id, "executed": False, "reason": "no-card"}
        if int(card.get("loaded_at", -1)) >= self.tick and self.tick > 0:
            return {"unit": unit_id, "executed": False, "reason": "loaded-this-tick"}
        try:
            target_obj, target_meta = self._choose_target(unit)
            ctx = self.unit_context(unit, card, target_obj, target_meta)
            for idx, rule in enumerate(card.get("rules", [])):
                if dsl.evaluate(rule["when"], ctx):
                    result = self._unit_action(unit, rule["then"], card, ctx)
                    result.update({"unit": unit_id, "rule": idx, "tick": self.tick})
                    return result
            return {"unit": unit_id, "executed": False, "reason": "no-match"}
        except dsl.CardError as exc:
            raise GameError(getattr(exc, "code", "invalid-card"), str(exc)) from exc

    def _t3_action(self, t3: dict[str, Any], then: list[Any], card: dict[str, Any],
                   ctx: dict[str, Any]) -> dict[str, Any]:
        op = then[0]
        try:
            if op == "wait" or op == "guard":
                return {"action": op, "executed": False, "t3": t3["id"]}
            if op == "set_policy":
                self._apply_policy(t3, str(then[1]), actor=t3["owner"])
                self.world["stats"]["actions"] = int(self.world["stats"].get("actions", 0)) + 1
                return {"action": "set_policy", "executed": True, "t3": t3["id"], "mode": then[1]}
            if op in ("produce", "produce_from_preset"):
                kind = str(then[1])
                if kind not in ("collector", "raider", "guardian"):
                    raise GameError("bad-kind", "T3 自动生产只能选择可移动预设单位")
                cell = self._free_birth_cell(t3)
                if cell is None:
                    raise GameError("no-birth-cell", "房间内没有空出生格，自动生产被拒绝，未扣款")
                r = self.produce_and_load(t3["id"], kind, cell[0], cell[1], start_credit=DEFAULT_START_CREDIT)
                self.world["stats"]["produced"] = int(self.world["stats"].get("produced", 0)) + 1
                return {"action": "produce", "executed": True, "t3": t3["id"], "result": r}
            if op == "survey":
                val = dsl.evaluate(then[1], ctx)
                self._event("survey", f"{t3['id']} 获取信息 → {val}", actor=t3["owner"], owner=t3["owner"], t3=t3["id"], value=val)
                return {"action": "survey", "executed": True, "t3": t3["id"], "value": val}
            if op == "enable_vision":
                t3["vision"] = max(int(t3.get("vision", 3)), int(then[1]))
                return {"action": "enable_vision", "executed": True, "t3": t3["id"], "vision": t3["vision"]}
            raise GameError("wrong-scope", "该动作不能由 T3 本体执行")
        except dsl.CardError as exc:
            raise GameError(getattr(exc, "code", "invalid-card"), str(exc)) from exc

    @_atomic
    def execute_t3(self, t3_id: str) -> dict[str, Any]:
        t3 = self._t3(t3_id)
        if not t3.get("active", True) or t3.get("disabled"):
            return {"t3": t3_id, "executed": False, "reason": "inactive"}
        card = t3.get("card")
        if not card:
            return {"t3": t3_id, "executed": False, "reason": "no-card"}
        if int(card.get("loaded_at", -1)) >= self.tick and self.tick > 0:
            return {"t3": t3_id, "executed": False, "reason": "loaded-this-tick"}
        fake = {
            "id": t3_id, "owner": t3["owner"], "kind": "t3", "x": t3["x"], "y": t3["y"], "hp": int(t3.get("hp", 100)),
            "max_hp": int(t3.get("max_hp", 100)), "wallet": 0, "cargo": {}, "capacity": 0, "vision": int(t3.get("vision", 3)),
            "intent": "wait", "range": 1, "movable": False, "alive": True,
        }
        try:
            ctx = self.unit_context(fake, card)
            ctx["self"]["quota"] = int(self._host(t3["owner"])["quota"])
            for idx, rule in enumerate(card.get("rules", [])):
                if dsl.evaluate(rule["when"], ctx):
                    result = self._t3_action(t3, rule["then"], card, ctx)
                    result.update({"t3": t3_id, "rule": idx, "tick": self.tick})
                    return result
            return {"t3": t3_id, "executed": False, "reason": "no-match"}
        except dsl.CardError as exc:
            raise GameError(getattr(exc, "code", "invalid-card"), str(exc)) from exc

    def _t3_upkeep(self) -> None:
        # Maintenance is the price of an enabled defense, not a tax on simply
        # owning a T3.  Charging every T3 at tick 1 disabled the tutorial core
        # (and therefore the default collector's refill at the core) before its
        # first delivery.  A failed defense payment only makes the defense
        # inactive; the T3 and its installed T2 cards remain available.
        for tid in sorted(self.world["t3s"]):
            t = self.world["t3s"][tid]
            if (not t.get("defense_enabled") or not t.get("active", True)
                    or t.get("disabled") or t.get("invaded_by")):
                t["defense_active"] = False
                continue
            acc = self._t3_account(tid)
            bal = int(acc.get("credit", 0))
            if bal >= T3_MAINTENANCE:
                acc["credit"] = bal - T3_MAINTENANCE
                t["defense_active"] = True
                t["defense_reason"] = ""
                self._event("upkeep", f"{tid} 支付本期防御维护费 {T3_MAINTENANCE}，防御专户 {bal}→{acc['credit']}",
                            actor="T4", owner=t["owner"], public=False, t3=tid, fee=T3_MAINTENANCE, before=bal, after=acc["credit"])
            else:
                was_active = bool(t.get("defense_active"))
                t["defense_active"] = False
                t["defense_reason"] = "防御维护费不足，本期防御失效；T3 与已装 T2 仍可继续行动"
                if was_active:
                    self._event("defense-starved", f"{tid} 未能支付本期防御维护费 {T3_MAINTENANCE}（专户余额 {bal}）；仅防御失效，T3 不失能，已装 T2 继续行动",
                                actor="T4", owner=t["owner"], public=False, t3=tid, before=bal, need=T3_MAINTENANCE)

    @_atomic
    def advance_tick(self, *, persist: bool = True) -> dict[str, Any]:
        """Advance exactly one tick; per-unit failures never block other units.

        ``persist=False`` lets a service include the tick and its receipt in a
        single enclosing save.  Direct callers retain the convenient default.
        """

        self.world["tick"] = int(self.world["tick"]) + 1
        t = self.tick
        self.last_error = None
        self._host_regenerate()
        self._t3_upkeep()
        # Tick-start observation is settled at the tick instant, before any
        # movement of this tick changes the observer union.
        self._refresh_source_observers()
        rejections: list[dict[str, Any]] = []
        for uid in sorted(list(self.world["units"])):
            u = self.world["units"].get(uid)
            if u is None or not u.get("alive"):
                continue
            try:
                self.execute_unit(uid)
            except GameError as exc:
                row = {"tick": t, "entity": uid, **exc.as_dict()}
                rejections.append(row)
                self.last_error = row
                self._event("unit-action-rejected", f"{uid} 本 tick 动作被拒：{exc.message}；余额、库存和位置未产生本次副作用",
                            actor=u.get("owner"), owner=u.get("owner"), unit=uid, code=exc.code)
        for tid in sorted(list(self.world["t3s"])):
            ta = self.world["t3s"].get(tid)
            if ta is None:
                continue
            try:
                self.execute_t3(tid)
            except GameError as exc:
                row = {"tick": t, "entity": tid, **exc.as_dict()}
                rejections.append(row)
                self.last_error = row
                self._event("t3-action-rejected", f"{tid} 本 tick 动作被拒：{exc.message}", actor=ta.get("owner"), owner=ta.get("owner"), t3=tid, code=exc.code)
        # Newly observed sources are issued at the tick that is just ending;
        # observers that left were already counted at tick-start.
        self._refresh_source_observers()
        self._event("tick", f"tick {t} 完成：主机额度恢复、本体维护/失能判定、T2 先行动、T3 后行动；本 tick 拒绝 {len(rejections)} 笔。",
                    actor="T4", public=True, tick_completed=t, rejections=len(rejections))
        self._check_loaded_integrity()
        # The decorator validates once more after return, but a save in this
        # method must already be known to contain legal inventories/accounts.
        self._assert_stock_bounds()
        if persist and self.storage_path is not None:
            self.save()
        return {"ok": True, "tick": t, "rejections": rejections, "hosts": {k: self._host(k)["quota"] for k in self.world["hosts"]},
                "sources": [{"id": s["id"], "observers": list(s.get("observers", [])), "cumulative_issued": int(s.get("cumulative_issued", 0))} for s in self.world["sources"]]}


def create_world(blank: bool = False, path: str | os.PathLike | None = None) -> WorldEngine:
    return WorldEngine.new_world(blank=blank, storage_path=path)


def load_world(path: str | os.PathLike) -> WorldEngine:
    return WorldEngine.load_world(path)


def save_world(engine: WorldEngine, path: str | os.PathLike | None = None) -> str:
    return engine.save(path)
