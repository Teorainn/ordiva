"""Application service behind the Ordiva v1.2 GUI and LAN endpoints.

One Host process owns one authoritative world.  Browsers are thin clients:
every action goes through this lock, is attributed to a player token, is saved
atomically and receives an idempotent receipt for retries after a disconnect.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import threading
import time
import traceback
from typing import Any

from .defs import RULES_VERSION
from .engine import DEFAULT_START_CREDIT, GameError, WorldEngine
from .llm import HostModelClient, compile_simulated, generate_and_load
from .views import debug_view, player_view


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class WorldService:
    def __init__(self, data_dir: str | os.PathLike[str]):
        self.root = Path(data_dir).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / "archives").mkdir(exist_ok=True)
        self.lock = threading.RLock()
        self.path = self.root / "current.json"
        self.session_path = self.root / "sessions.json"
        self.receipt_path = self.root / "receipts.json"
        self.receipt_log_path = self.root / "receipts.ndjson"
        self.sessions = self._load_json(self.session_path)
        if not (isinstance(self.sessions.get("tokens"), dict) and self.sessions["tokens"].get("owner")
                and self.sessions["tokens"].get("rival") and self.sessions.get("world_id")):
            self.sessions = {"world_id": "", "tokens": {"owner": secrets.token_urlsafe(24),
                                                        "rival": secrets.token_urlsafe(24)},
                             "presence": {}}
        self.receipts: dict[str, Any] = {}
        self.receipt_fingerprints: dict[str, str] = {}
        self._receipts_hash = "0" * 64
        self._legacy_receipts_loaded = False
        self.last_internal: str = ""
        self.last_auto_error: str | None = None
        self._load_receipt_journal()
        self.host_settings: dict[str, Any] = {}
        self.auto = False
        self.interval = 1.2
        self.isolated = False
        self.cache_epoch = 0
        self.world_epoch = 1
        self.thread: threading.Thread | None = None
        self._load_or_create("tutorial")
        self.cache_epoch = max(1, int(self.engine.world.get("cache_epoch", 1)))
        self.world_epoch = max(1, int(self.engine.world.get("world_epoch", 1)))
        self._merge_world_receipts()
        if self._legacy_receipts_loaded:
            # v1.1 receipts.json used to be read only on the first start.  A
            # subsequent journal write made it invisible to the next process.
            # Materialize the merged records once in the current journal so
            # retry identity survives both restart and compaction.
            self._rewrite_receipt_journal()

    @staticmethod
    def _load_json(path: Path) -> dict[str, Any]:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            return raw if isinstance(raw, dict) else {}
        except (OSError, ValueError):
            return {}

    @staticmethod
    def _write_json(path: Path, value: Any) -> None:
        tmp = path.with_suffix(path.suffix + ".tmp-" + secrets.token_hex(3))
        tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)

    def _load_or_create(self, mode: str) -> None:
        if self.path.exists():
            # Same-version corruption is a hard error: do not replace the
            # Host's only authoritative world with a fresh one on startup.
            self.engine = WorldEngine.load_world(self.path)
            if self.engine.load_migrations:
                # Keep the original bytes for inspection/rollback, then make
                # the bounded compatibility cleanup durable immediately so a
                # launch-and-close does not have to repeat it next time.
                stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
                shutil.copy2(
                    self.path,
                    self.root / "archives"
                    / f"before-legacy-tutorial-cleanup-{stamp}-{secrets.token_hex(2)}.json",
                )
                self.engine.save(self.path)
            if self.engine.world.get("mode") not in ("tutorial", "formal", "blank"):
                self.engine.world["mode"] = "formal"
            self.sessions["world_id"] = self.engine.world_id
            self._save_sessions()
            return
        self._create(mode, archive_current=False)

    def _create(self, mode: str, *, archive_current: bool) -> None:
        if mode not in ("tutorial", "formal", "blank"):
            raise GameError("bad-mode", "场景只能是 tutorial / formal / blank。")
        old_engine = getattr(self, "engine", None)
        old_sessions = deepcopy(self.sessions)
        old_cache_epoch = self.cache_epoch
        old_world_epoch = self.world_epoch
        old_auto = self.auto
        old_current = self.path.read_bytes() if self.path.exists() else None
        if archive_current and self.path.exists():
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            shutil.copy2(self.path, self.root / "archives" / f"before-reset-{stamp}-{secrets.token_hex(2)}.json")
        try:
            self.auto = False
            self.engine = WorldEngine.new_world(mode=mode)
            self.cache_epoch += 1
            self.engine.world["cache_epoch"] = self.cache_epoch
            self.world_epoch = max(old_world_epoch + 1, int(self.engine.world.get("world_epoch", 0)) + 1)
            self.engine.world["world_epoch"] = self.world_epoch
            self.engine.save(self.path)
            self.sessions["world_id"] = self.engine.world_id
            # Invitations belong to one incarnation of a world.  Rotating both
            # capabilities together with the write epoch prevents a stale page
            # (not just its world_id check) from authenticating in the new game.
            self.sessions["tokens"] = {
                "owner": secrets.token_urlsafe(24),
                "rival": secrets.token_urlsafe(24),
            }
            self.sessions["presence"] = {}
            self._save_sessions()
        except Exception:
            # A failed session write must not leave the newly-created world
            # installed under the old credentials.  The pre-reset archive is
            # still retained; restore the exact previous bytes as well.
            self.sessions = old_sessions
            self.cache_epoch = old_cache_epoch
            self.world_epoch = old_world_epoch
            self.auto = old_auto
            if old_engine is not None:
                self.engine = old_engine
            if old_current is None:
                try:
                    self.path.unlink(missing_ok=True)
                except OSError:
                    pass
            else:
                try:
                    tmp = self.path.with_suffix(".json.restore-" + secrets.token_hex(3))
                    tmp.write_bytes(old_current)
                    os.replace(tmp, self.path)
                except OSError as restore_exc:
                    self.last_internal = f"reset-restore: {type(restore_exc).__name__}: {restore_exc}"
            raise

    def _new_session_fields(self) -> dict[str, Any]:
        """Owner credentials returned only to an already-authorised resetter."""
        fields = {"session_token": self.sessions["tokens"]["owner"]}
        if "rival" in self.engine.world.get("hosts", {}):
            fields["join_url"] = self.join_url(token=self.sessions["tokens"]["rival"])
        return fields

    def _save_sessions(self) -> None:
        self._write_json(self.session_path, self.sessions)

    def _load_receipt_journal(self) -> None:
        """Recover the append-only retry journal up to its first broken record."""
        if not self.receipt_log_path.exists():
            # One-time migration of pre-v1.2 service drafts.  Never write the
            # legacy file again; the world and append-only journal are the
            # two authorities for successful receipts.
            legacy = self._load_json(self.receipt_path)
            for key, receipt in legacy.items():
                if isinstance(receipt, dict):
                    self.receipts[str(key)] = deepcopy(receipt)
            self._legacy_receipts_loaded = bool(legacy)
            return
        last = "0" * 64
        try:
            lines = self.receipt_log_path.read_text(encoding="utf-8").splitlines()
        except OSError as exc:
            self.last_internal = f"receipt-journal-read: {type(exc).__name__}: {exc}"
            return
        for line in lines:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                payload = {"key": row["key"], "fingerprint": row.get("fingerprint", ""),
                           "receipt": row["receipt"]}
                digest = hashlib.sha256((last + json.dumps(payload, ensure_ascii=False, sort_keys=True,
                                                           separators=(",", ":"))).encode("utf-8")).hexdigest()
                if row.get("prev") != last or row.get("hash") != digest or not isinstance(row["receipt"], dict):
                    break
                self.receipts[str(row["key"])] = deepcopy(row["receipt"])
                self.receipt_fingerprints[str(row["key"])] = str(row.get("fingerprint", ""))
                last = digest
            except (KeyError, TypeError, ValueError):
                break
        self._receipts_hash = last

    def _merge_world_receipts(self) -> None:
        for key, record in self.engine.world.setdefault("command_receipts", {}).items():
            if isinstance(record, dict) and isinstance(record.get("receipt"), dict):
                # Successful receipts travel in the same atomic file replacement
                # as the mutation they confirm.
                self.receipts[str(key)] = deepcopy(record["receipt"])
                self.receipt_fingerprints[str(key)] = str(record.get("fingerprint", ""))

    def _append_receipt_journal(self, key: str, receipt: dict[str, Any], fingerprint: str) -> None:
        payload = {"key": key, "fingerprint": fingerprint, "receipt": deepcopy(receipt)}
        digest = hashlib.sha256((self._receipts_hash + json.dumps(payload, ensure_ascii=False, sort_keys=True,
                                                                 separators=(",", ":"))).encode("utf-8")).hexdigest()
        row = {**payload, "prev": self._receipts_hash, "hash": digest}
        try:
            with self.receipt_log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
                fh.flush()
                os.fsync(fh.fileno())
        except OSError as exc:
            self.last_internal = f"receipt-journal-write: {type(exc).__name__}: {exc}"
            return
        self._receipts_hash = digest
        if len(self.receipts) > 1000:
            # Bound retry memory without making a successful command depend on
            # journal housekeeping.  The saved world still has current receipts.
            for old in list(self.receipts)[:-800]:
                self.receipts.pop(old, None)
                self.receipt_fingerprints.pop(old, None)
            self._rewrite_receipt_journal()

    def _rewrite_receipt_journal(self) -> None:
        tmp = self.receipt_log_path.with_suffix(".json.tmp-" + secrets.token_hex(3))
        last = "0" * 64
        try:
            with tmp.open("w", encoding="utf-8") as fh:
                for key, receipt in self.receipts.items():
                    fp = self.receipt_fingerprints.get(key, "")
                    payload = {"key": key, "fingerprint": fp, "receipt": receipt}
                    digest = hashlib.sha256((last + json.dumps(payload, ensure_ascii=False, sort_keys=True,
                                                               separators=(",", ":"))).encode("utf-8")).hexdigest()
                    fh.write(json.dumps({**payload, "prev": last, "hash": digest}, ensure_ascii=False,
                                        separators=(",", ":")) + "\n")
                    last = digest
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, self.receipt_log_path)
            self._receipts_hash = last
        except OSError as exc:
            self.last_internal = f"receipt-journal-compact: {type(exc).__name__}: {exc}"
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass

    # ----- identity / presence -------------------------------------------
    def identity_for_token(self, token: str | None) -> str | None:
        if not token:
            return None
        for player, expected in self.sessions["tokens"].items():
            if secrets.compare_digest(str(token), str(expected)):
                return player
        return None

    def bootstrap(self, *, token: str | None, loopback: bool) -> dict[str, Any]:
        with self.lock:
            player = self.identity_for_token(token)
            if player is None and loopback:
                player = "owner"
            if player is None:
                return {"ok": False, "code": "join-required", "error": "需要 Host 分享的加入链接；不能仅凭 URL 参数选择身份。"}
            if player not in self.engine.world["hosts"]:
                return {"ok": False, "code": "identity-unavailable", "error": "此场景只有玩家 A；多人模拟请由 Host 切换到正式局。"}
            admin = player == "owner"
            self.touch(player)
            return {"ok": True, "player": player, "name": self.engine.world["hosts"][player]["name"],
                    "color": self.engine.world["hosts"][player]["color"], "admin": admin,
                    "token": self.sessions["tokens"][player], "world_id": self.sessions["world_id"],
                    "rules_version": RULES_VERSION, "mode": self.engine.world.get("mode"),
                    "host": self.engine.world["hosts"][player],
                    "session": {"local": bool(loopback), "server_time": _now(), "auto": self.auto,
                                "interval": self.interval, "cache_epoch": self.cache_epoch,
                                "world_epoch": self.world_epoch},
                    "players": [{"id": k, "name": h["name"], "title": h["title"], "color": h["color"],
                                 "joined": bool(self.sessions.get("presence", {}).get(k, {}).get("seen"))}
                                for k, h in self.engine.world["hosts"].items()],
                    "join_url": self.join_url(token=self.sessions["tokens"]["rival"]) if admin and "rival" in self.engine.world["hosts"] else None}

    @staticmethod
    def _lan_address() -> str:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.connect(("192.0.2.1", 9))
            ip = sock.getsockname()[0]
            sock.close()
            return ip
        except OSError:
            return "127.0.0.1"

    def join_url(self, *, token: str, port: int | None = None) -> str:
        p = port or int(self.host_settings.get("_port", 8787))
        return f"http://{self._lan_address()}:{p}/world?join={token}"

    def touch(self, player: str) -> None:
        self.sessions.setdefault("presence", {})[player] = {"seen": _now(), "epoch": time.time()}
        self._save_sessions()

    def presence(self) -> dict[str, Any]:
        now = time.time()
        return {k: {"online": now - float(v.get("epoch", 0)) < 8, "seen": v.get("seen")}
                for k, v in self.sessions.get("presence", {}).items()}

    # ----- reads ----------------------------------------------------------
    def view(self, player: str, *, debug: bool = False, observer: str | None = None,
             full_vision: bool = False, full_intel: bool = False, hide_tick: bool = False) -> dict[str, Any]:
        with self.lock:
            if debug and player == "owner":
                who = observer if observer in self.engine.world["hosts"] else "owner"
                out = player_view(self.engine, who, full_vision=full_vision, full_intel=full_intel, hide_tick=hide_tick)
                out["debug_observer"] = who
                out["debug"] = True
            else:
                out = player_view(self.engine, player)
                out["debug"] = False
            out["server"] = {"now": _now(), "auto": self.auto, "interval": self.interval,
                             "world_id": self.sessions["world_id"], "cache_epoch": self.cache_epoch,
                             "world_epoch": self.world_epoch,
                             "presence": self.presence(), "players": [
                                 {"id": k, "name": h.get("name"), "color": h.get("color"), "title": h.get("title")}
                                 for k, h in self.engine.world["hosts"].items()]}
            return out

    def admin_debug(self) -> dict[str, Any]:
        with self.lock:
            out = debug_view(self.engine)
            out["presence"] = self.presence()
            return out

    # ----- retry-safe command gateway ------------------------------------
    @staticmethod
    def _fingerprint(player: str, kind: str, payload: dict[str, Any]) -> str:
        return hashlib.sha256(json.dumps({"player": player, "action": kind, "payload": payload}, ensure_ascii=False,
                                         sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")).hexdigest()

    def _known_receipt(self, key: str) -> tuple[dict[str, Any], str] | None:
        # The world and the receipt have one atomic commit point.  The journal
        # additionally preserves rejected attempts across process restarts.
        saved = self.engine.world.setdefault("command_receipts", {}).get(key)
        if isinstance(saved, dict) and isinstance(saved.get("receipt"), dict):
            return deepcopy(saved["receipt"]), str(saved.get("fingerprint", ""))
        if key in self.receipts:
            return deepcopy(self.receipts[key]), self.receipt_fingerprints.get(key, "")
        return None

    def _remember_receipt(self, key: str, receipt: dict[str, Any], fingerprint: str,
                           *, in_world: bool) -> None:
        self.receipts[key] = deepcopy(receipt)
        self.receipt_fingerprints[key] = fingerprint
        if in_world:
            self._stage_receipt(key, receipt, fingerprint)

    def _stage_receipt(self, key: str, receipt: dict[str, Any], fingerprint: str) -> None:
        """Stage a receipt for the one save that commits it with the world."""
        self.engine.world.setdefault("command_receipts", {})[key] = {
            "fingerprint": fingerprint, "receipt": deepcopy(receipt), "saved_at": _now(),
        }

    def _append_receipt_journal_best_effort(self, key: str, receipt: dict[str, Any],
                                             fingerprint: str) -> None:
        """A rejection journal is recovery evidence, not a second commit point.

        The API still returns its structured rejection if the auxiliary
        journal is unwritable.  Success receipts are already in the saved
        world, so they never depend on this append succeeding.
        """
        try:
            self._append_receipt_journal(key, receipt, fingerprint)
        except OSError as exc:
            self.last_internal = f"receipt-journal: {type(exc).__name__}: {exc}"

    def command(self, player: str, payload: dict[str, Any], *, request_id: str = "") -> dict[str, Any]:
        with self.lock:
            rid = str(request_id or payload.get("request_id") or "").strip()
            if len(rid) > 200:
                return {"ok": False, "action": str(payload.get("action", "")), "request_id": rid[:200],
                        "tick": self.engine.tick, "code": "bad-request-id", "error": "请求标识过长。",
                        "replayed": False}
            kind = str(payload.get("action", "")).strip()
            fingerprint = self._fingerprint(player, kind, payload)
            key = ""
            if rid:
                # A request id is chosen by a client, not allocated by the
                # world.  Two seats may independently pick the same value, so
                # the seat is part of the identity of a receipt.
                key = self.sessions["world_id"] + ":" + player + ":" + rid
                known = self._known_receipt(key)
                if known is not None:
                    prior, prior_fingerprint = known
                    if prior_fingerprint != fingerprint:
                        return {"ok": False, "action": kind, "request_id": rid, "tick": self.engine.tick,
                                "code": "request-id-conflict", "replayed": False,
                                "error": "该请求标识已用于另一条命令；未执行，请换新的请求标识。"}
                    prior["replayed"] = True
                    return prior
            before = deepcopy(self.engine.world)
            before_cache_epoch = self.cache_epoch
            try:
                result = self._dispatch(player, kind, payload)
                receipt = {"ok": True, "action": kind, "request_id": rid, "tick": self.engine.tick,
                           "result": deepcopy(result), "replayed": False}
                if rid:
                    # Stage inside the world before the save, but keep the
                    # process cache untouched until that save succeeds.
                    self._stage_receipt(key, receipt, fingerprint)
                self._after_change()
            except GameError as exc:
                if not exc.committed:
                    self.engine.world = before
                    self.cache_epoch = before_cache_epoch
                receipt = {"ok": False, "action": kind, "request_id": rid, "tick": self.engine.tick,
                           "code": exc.code, "error": exc.message, "details": deepcopy(exc.details), "replayed": False}
                if exc.committed:
                    # A paid pre-interception is an independent successful
                    # defence whose attack is still reported as rejected.
                    if rid:
                        self._stage_receipt(key, receipt, fingerprint)
                    try:
                        self._after_change()
                    except OSError as save_exc:
                        self.engine.world = before
                        self.cache_epoch = before_cache_epoch
                        self.last_internal = f"{type(save_exc).__name__}: {save_exc}"
                        failed = {"ok": False, "action": kind, "request_id": rid, "tick": self.engine.tick,
                                  "code": "persistence-error", "error": "操作未持久化，不能确认成功。", "replayed": False}
                        if rid:
                            self._remember_receipt(key, failed, fingerprint, in_world=False)
                            # Keep the ambiguous id closed even if the process
                            # restarts after a failed commit; it must not turn
                            # into a second, silently successful charge.
                            self._append_receipt_journal_best_effort(key, failed, fingerprint)
                        return failed
                if rid:
                    self._append_receipt_journal_best_effort(key, receipt, fingerprint)
            except Exception as exc:  # defensive boundary: don't take down LAN server
                self.engine.world = before
                self.cache_epoch = before_cache_epoch
                self.last_internal = f"{type(exc).__name__}: {exc}"
                traceback.print_exc()
                receipt = {"ok": False, "action": kind, "request_id": rid, "tick": self.engine.tick,
                           "code": "internal-error", "error": "操作未完成：服务内部错误。请查看 Host 终端；不会扣除额度。",
                           "replayed": False}
                if rid:
                    self._append_receipt_journal_best_effort(key, receipt, fingerprint)
            if rid:
                self._remember_receipt(key, receipt, fingerprint, in_world=False)
            return receipt

    def _after_change(self, *, save_receipt: bool = True) -> None:
        self.cache_epoch = max(self.cache_epoch + 1, int(self.engine.world.get("cache_epoch", 0)) + 1)
        self.engine.world["cache_epoch"] = self.cache_epoch
        self.engine.save(self.path)

    def _auto_step(self) -> bool:
        """Commit one scheduled tick, restoring both world and cache version on failure."""

        with self.lock:
            if not self.auto:
                return False
            before = deepcopy(self.engine.world)
            before_cache_epoch = self.cache_epoch
            try:
                # The enclosing _after_change below is the sole commit point:
                # saving inside advance_tick would leave the file ahead of a
                # rolled-back in-memory world if the second save failed.
                self.engine.advance_tick(persist=False)
                self._after_change()
            except Exception:
                self.engine.world = before
                self.cache_epoch = before_cache_epoch
                raise
            return True

    def _owner_unit(self, player: str, unit_id: str) -> dict[str, Any]:
        u = self.engine.world.get("units", {}).get(unit_id)
        if not u:
            raise GameError("unknown-unit", f"未找到单位 {unit_id}。")
        if u["owner"] != player:
            raise GameError("ownership", "只能操作自己的单位。")
        return u

    def _owner_t3(self, player: str, t3_id: str) -> dict[str, Any]:
        t = self.engine.world.get("t3s", {}).get(t3_id)
        if not t:
            raise GameError("unknown-t3", f"未找到 T3 {t3_id}。")
        if t["owner"] != player:
            raise GameError("ownership", "只能操作自己的生产点。")
        return t

    def _dispatch(self, player: str, kind: str, p: dict[str, Any]) -> Any:
        admin = player == "owner"
        actor = player
        e = self.engine
        if kind == "tick":
            if not admin:
                raise GameError("host-only", "只有 Host 可以推进世界时间。")
            n = int(p.get("count", 1))
            if not 1 <= n <= 50:
                raise GameError("bad-count", "每次可推进 1–50 tick。")
            last = None
            for _ in range(n):
                last = e.advance_tick(persist=False)
            return {"advanced": n, "tick": e.tick, "last": last}
        if kind == "fund_unit":
            self._owner_unit(player, str(p.get("unit_id", "")))
            return e.fund_unit(str(p["unit_id"]), int(p.get("amount", 1)), t3_id=p.get("t3_id") or None)
        if kind == "step_unit":
            self._owner_unit(player, str(p.get("unit_id", "")))
            return e.execute_unit(str(p["unit_id"]))
        if kind == "step_t3":
            self._owner_t3(player, str(p.get("t3_id", "")))
            return e.execute_t3(str(p["t3_id"]))
        if kind == "transfer_ground":
            self._owner_unit(player, str(p.get("unit_id", "")))
            return e.unit_transfer_ground(str(p["unit_id"]), str(p.get("resource", "credit")), int(p.get("amount", 0)), str(p.get("direction", "deposit")))
        if kind == "handoff":
            self._owner_unit(player, str(p.get("unit_id", "")))
            return e.handoff_to_tower(str(p["unit_id"]), str(p["tower_id"]), int(p.get("amount", 0)))
        if kind == "vault_deposit" or kind == "vault_withdraw":
            self._owner_unit(player, str(p.get("unit_id", "")))
            fn = e.vault_deposit if kind == "vault_deposit" else e.vault_withdraw
            return fn(str(p["unit_id"]), str(p["vault_id"]), int(p.get("amount", 0)))
        if kind == "break":
            self._owner_unit(player, str(p.get("unit_id", "")))
            return e.break_obstacle(str(p["unit_id"]), int(p["x"]), int(p["y"]), request_id=str(p.get("request_id", "")))
        if kind == "invade":
            self._owner_unit(player, str(p.get("unit_id", "")))
            return e.attempt_invade(str(p["unit_id"]), str(p["t3_id"]))
        if kind == "produce":
            self._owner_t3(player, str(p.get("t3_id", "")))
            return e.produce_and_load(str(p["t3_id"]), str(p.get("kind", "collector")), int(p["x"]), int(p["y"]),
                                      card_id=p.get("card_id") or None,
                                      card_version=(int(p["card_version"]) if p.get("card_version") not in (None, "") else None),
                                      start_credit=int(p.get("start_credit", DEFAULT_START_CREDIT)),
                                      request_id=str(p.get("request_id", "")))
        if kind == "load":
            eid = str(p.get("entity_id", ""))
            if eid in e.world["units"]:
                self._owner_unit(player, eid)
            else:
                self._owner_t3(player, eid)
            return e.load_card(eid, str(p.get("card_id", "")),
                               None if p.get("version") in (None, "") else int(p["version"]),
                               replace=bool(p.get("replace", True)), request_id=str(p.get("request_id", "")))
        if kind == "fund_defense":
            self._owner_t3(player, str(p.get("t3_id", "")))
            return e.fund_defense(str(p["t3_id"]), int(p.get("amount", 1)), operator=actor)
        if kind == "set_defense":
            self._owner_t3(player, str(p.get("t3_id", "")))
            return e.set_defense(str(p["t3_id"]), enabled=bool(p.get("enabled")),
                                 intercept=(bool(p["intercept"]) if p.get("intercept") is not None else None), operator=actor)
        if kind == "inventory_policy":
            self._owner_t3(player, str(p.get("t3_id", "")))
            return e.set_inventory_policy(str(p["t3_id"]), str(p.get("mode", "open")), actor=actor)
        if kind == "whitelist_add" or kind == "whitelist_remove":
            self._owner_t3(player, str(p.get("t3_id", "")))
            fn = e.whitelist_add if kind == "whitelist_add" else e.whitelist_remove
            return fn(str(p["t3_id"]), str(p.get("target", "")), p.get("entry") or None,
                      str(p.get("entry_action", "deliver")), operator=actor)
        if kind == "manufacture" or kind == "recycle":
            self._owner_t3(player, str(p.get("t3_id", "")))
            fn = e.manufacture if kind == "manufacture" else e.recycle
            return fn(str(p.get("recipe_id", "")), str(p["t3_id"]), int(p.get("count", 1)))
        if kind == "compose":
            raw_ids = p.get("card_ids") or []
            pairs: list[tuple[str, int | None]] = []
            for x in raw_ids:
                if isinstance(x, str) and "@" in x:
                    cid, ver = x.rsplit("@", 1)
                    pairs.append((cid, int(ver)))
                else:
                    pairs.append((str(x), None))
            return e.compose_new_card(str(p.get("name", "")), pairs, owner=player, card_id=p.get("card_id") or None)
        if kind == "patch":
            if not admin:
                raise GameError("debug-unauthorized", "只有获授权的 Host DEBUG 可以复制修改预设。")
            changes = p.get("changes")
            if isinstance(changes, str):
                try:
                    changes = json.loads(changes)
                except ValueError:
                    raise GameError("bad-json", "修改内容不是合法 JSON。") from None
            if not isinstance(changes, dict):
                raise GameError("bad-patch", "修改内容必须是 JSON 对象。")
            return e.patch_card(str(p.get("card_id", "")), int(p.get("base_version", 1)), changes, editor="dev", owner=player)
        if kind == "restore_card":
            if not admin:
                raise GameError("debug-unauthorized", "只有获授权的 Host DEBUG 可以恢复旧版。")
            return e.restore_card(str(p.get("card_id", "")), int(p.get("version", 1)), actor="dev")
        if kind == "register_variable":
            if not admin:
                raise GameError("debug-unauthorized", "只有 T4 授权的 Host DEBUG 可以注册逐格变量。")
            default = p.get("default", 0)
            vkind = str(p.get("value_kind", "int"))
            if vkind == "int":
                default = int(default)
                lo, hi = int(p.get("lo", 0)), int(p.get("hi", 100))
            elif vkind == "bool":
                default = bool(default)
                lo, hi = 0, 2
            else:
                default = str(default)
                lo, hi = 0, 100
            return e.register_cell_variable(str(p.get("name", "")), default=default, lo=lo, hi=hi,
                                            value_kind=vkind, owner="T4", description=str(p.get("description", "")),
                                            writable_by=str(p.get("writable_by", "local_t1")), actor="T4")
        if kind == "register_resource":
            if not admin:
                raise GameError("debug-unauthorized", "只有 T4 授权的 Host DEBUG 可以登记资源。")
            return e.register_resource(str(p.get("name", "")), str(p.get("display", "")), p.get("unit_value", "1"),
                                       str(p.get("usage", "")), lo=int(p.get("lo", 0)), hi=int(p.get("hi", 100000)), actor="T4")
        if kind == "register_recipe":
            if not admin:
                raise GameError("debug-unauthorized", "只有 T4 授权的 Host DEBUG 可以登记配方。")
            return e.register_recipe(str(p.get("recipe_id", "")), str(p.get("name", "")),
                                     p.get("inputs", {}), p.get("outputs", {}), extra_loss=p.get("extra_loss", "0"),
                                     fee=int(p.get("fee", 1)), description=str(p.get("description", "")),
                                     recovery=bool(p.get("recovery", False)), actor="T4")
        if kind == "preview_recipe":
            return e.preview_recipe({"inputs": p.get("inputs", {}), "outputs": p.get("outputs", {}),
                                     "extra_loss": p.get("extra_loss", "0"), "fee": int(p.get("fee", 1))})
        if kind == "set_bounds":
            if not admin:
                raise GameError("debug-unauthorized", "只有 T4 授权的 Host DEBUG 可以修改范围。")
            return e.set_resource_bounds(str(p.get("name", "")), int(p.get("lo", 0)), int(p.get("hi", 100)), actor="T4")
        if kind == "t4_set_variable":
            if not admin:
                raise GameError("debug-unauthorized", "只有 T4 授权的 Host DEBUG 可以写入逐格变量。")
            return e.t4_set_cell_variable(str(p.get("var_id", "")), int(p["x"]), int(p["y"]), p.get("value"), actor="T4")
        if kind == "t1_write":
            unit = self._owner_unit(player, str(p.get("unit_id", "")))
            return e.write_local_t1(str(p["unit_id"]), str(p.get("var_id", "")), int(unit["x"]),
                                    int(unit["y"]), p.get("value"), request_owner=player)
        if kind == "wake_source":
            if not admin:
                raise GameError("debug-unauthorized", "只有 T4 授权的 Host DEBUG 可以唤醒来源。")
            return e.wake_source(str(p.get("source_id", "")))
        if kind == "set_schedule":
            if not admin:
                raise GameError("debug-unauthorized", "只有 Host DEBUG 可以调整来源发放周期。")
            e.set_source_schedule(str(p.get("source_id", "")), int(p.get("issue_amount", 2)), int(p.get("period", 10)))
            return {"ok": True}
        if kind == "generate":
            mode = str(p.get("mode", "sim"))
            if mode == "real" and not admin:
                raise GameError("host-only", "只有 Host 可以发起真实模型请求。")
            entity_id = str(p.get("entity_id", "u.1"))
            self._owner_unit(player, entity_id)
            client = self._client_for_request() if mode == "real" else None
            return generate_and_load(e, goal=str(p.get("goal", "")), mode=mode, client=client, player=player,
                                     entity_id=entity_id, authorize_real=bool(p.get("authorize_real")), actor=actor)
        if kind == "parse_goal":
            return compile_simulated(e, str(p.get("goal", "")), player=player)["plan"]
        raise GameError("unknown-action", f"未知操作 {kind}。")

    # ----- lifecycle controls (Host authorised in the HTTP layer) --------
    def tick(self, count: int = 1) -> dict[str, Any]:
        return self.command("owner", {"action": "tick", "count": count})

    def set_auto(self, enabled: bool, interval: float | None = None) -> dict[str, Any]:
        with self.lock:
            self.auto = bool(enabled)
            if interval is not None:
                self.interval = max(0.4, min(5.0, float(interval)))
            self.last_auto_error = None
            return {"auto": self.auto, "interval": self.interval}

    def start_auto_thread(self) -> None:
        if self.thread and self.thread.is_alive():
            return
        def run() -> None:
            last = time.monotonic()
            while True:
                time.sleep(0.1)
                try:
                    if self.auto and time.monotonic() - last >= self.interval:
                        last = time.monotonic()
                        self._auto_step()
                except Exception as exc:  # keep UI alive, surface reason
                    self.last_auto_error = f"{type(exc).__name__}: {exc}"
                    self.auto = False
        self.thread = threading.Thread(target=run, name="ordiva-auto-tick", daemon=True)
        self.thread.start()

    def reset(self, mode: str) -> dict[str, Any]:
        with self.lock:
            self._create(str(mode), archive_current=True)
            self.host_settings.pop("_connected", None)
            return {"ok": True, "mode": self.engine.world["mode"], "world_id": self.sessions["world_id"],
                    "tick": self.engine.tick, "world_epoch": self.world_epoch, **self._new_session_fields()}

    def archive_trial(self) -> dict[str, Any]:
        with self.lock:
            self.engine.save(self.path)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            dest = self.root / "archives" / f"trial-{self.engine.tick}-{stamp}-{secrets.token_hex(2)}.json"
            shutil.copy2(self.path, dest)
            return {"ok": True, "name": dest.name, "tick": self.engine.tick}

    def import_archive(self, name: str) -> dict[str, Any]:
        with self.lock:
            # Basename only: cannot traverse from a browser string.
            base = Path(str(name)).name
            src = (self.root / "archives" / base).resolve()
            if src.parent != (self.root / "archives").resolve() or src.suffix != ".json" or not src.exists():
                raise GameError("no-archive", "找不到这个试验存档。")
            loaded = WorldEngine.load_world(src)
            if loaded.world.get("rules_version") != RULES_VERSION:
                raise GameError("rules-version", "试验存档规则版本不符。")
            shutil.copy2(self.path, self.root / "archives" /
                         f"before-import-{int(time.time())}-{secrets.token_hex(2)}.json")
            old_engine = self.engine
            old_sessions = deepcopy(self.sessions)
            old_cache_epoch = self.cache_epoch
            old_world_epoch = self.world_epoch
            old_auto = self.auto
            old_current = self.path.read_bytes()
            try:
                self.engine = loaded
                # A restored attempt gets its own epoch.  Pages opened for the
                # world that was replaced must not silently resume writing into
                # the imported copy, even though the old file happens to carry
                # the same historical world identifier.
                self.engine.world["world_id"] = "world." + secrets.token_hex(5)
                self.cache_epoch = max(self.cache_epoch + 1, int(self.engine.world.get("cache_epoch", 0)) + 1)
                self.engine.world["cache_epoch"] = self.cache_epoch
                self.world_epoch = max(self.world_epoch + 1, int(self.engine.world.get("world_epoch", 0)) + 1)
                self.engine.world["world_epoch"] = self.world_epoch
                self.engine.save(self.path)
                self.sessions["world_id"] = self.engine.world_id
                self.sessions["tokens"] = {
                    "owner": secrets.token_urlsafe(24),
                    "rival": secrets.token_urlsafe(24),
                }
                self.sessions["presence"] = {}
                self._save_sessions()
                self.auto = False
            except Exception:
                self.engine = old_engine
                self.sessions = old_sessions
                self.cache_epoch = old_cache_epoch
                self.world_epoch = old_world_epoch
                self.auto = old_auto
                try:
                    tmp = self.path.with_suffix(".json.restore-" + secrets.token_hex(3))
                    tmp.write_bytes(old_current)
                    os.replace(tmp, self.path)
                except OSError as restore_exc:
                    self.last_internal = f"import-restore: {type(restore_exc).__name__}: {restore_exc}"
                raise
            return {"ok": True, "tick": self.engine.tick, "world_id": self.sessions["world_id"],
                    "world_epoch": self.world_epoch,
                    **self._new_session_fields()}

    def list_archives(self) -> list[dict[str, Any]]:
        with self.lock:
            out = []
            for p in sorted((self.root / "archives").glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True)[:50]:
                try:
                    raw = json.loads(p.read_text(encoding="utf-8"))
                    out.append({"name": p.name, "tick": raw.get("tick"), "mode": raw.get("mode"),
                                "world_id": raw.get("world_id"), "rules_version": raw.get("rules_version")})
                except Exception:
                    continue
            return out

    # ----- Host-only model controls --------------------------------------
    def configure_model(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            endpoint = str(payload.get("endpoint", "")).strip()
            model = str(payload.get("model", "")).strip()
            api_key = str(payload.get("api_key", "") or "")
            timeout = float(payload.get("timeout", 15.0))
            if endpoint:
                try:
                    HostModelClient(endpoint=endpoint, api_key=api_key or self.host_settings.get("api_key", "placeholder"),
                                    model=model or self.host_settings.get("model", "placeholder"), timeout=timeout)
                except GameError as exc:
                    raise
            self.host_settings.update({"endpoint": endpoint, "model": model, "timeout": timeout})
            if api_key:
                self.host_settings["api_key"] = api_key
            for key in ("_connected", "_endpoint_reachable", "_model_listed", "_checked"):
                self.host_settings.pop(key, None)
            return self.model_status()

    def model_status(self) -> dict[str, Any]:
        s = self.host_settings
        endpoint = str(s.get("endpoint", ""))
        selected_model = str(s.get("model", ""))
        endpoint_id = hashlib.sha256(endpoint.encode("utf-8")).hexdigest()[:16] if endpoint else ""
        generation_verified = any(
            rec.get("mode") == "host-llm"
            and rec.get("status") == "generated"
            and rec.get("model") == selected_model
            and rec.get("endpoint_sha256") == endpoint_id
            for rec in self.engine.world.get("llm_records", [])
            if isinstance(rec, dict)
        )
        return {"endpoint": s.get("endpoint", ""), "model": s.get("model", ""),
                "api_key_configured": bool(s.get("api_key")), "timeout": s.get("timeout", 15.0),
                "checked": bool(s.get("_checked")), "connected": bool(s.get("_connected")),
                "endpoint_reachable": bool(s.get("_endpoint_reachable")),
                "model_listed": bool(s.get("_model_listed")),
                "generation_verified": generation_verified,
                "last_check": s.get("_last_check", ""), "last_error": s.get("_last_error", ""),
                "generation_fee_L": 1, "load_fee_L": int(self.engine.world.get("load_fee", 1)),
                "ledger": [deepcopy(x) for x in self.engine.world.get("host_ledger", []) if x.get("player") == "owner"][-40:],
                "records": [self._public_llm_record(r) for r in self.engine.world.get("llm_records", [])][-40:]}

    def _client_for_request(self) -> HostModelClient:
        s = self.host_settings
        return HostModelClient(endpoint=s.get("endpoint", ""), api_key=s.get("api_key", ""),
                               model=s.get("model", ""), timeout=float(s.get("timeout", 15.0)))

    @staticmethod
    def _public_llm_record(rec: dict[str, Any]) -> dict[str, Any]:
        r = deepcopy(rec)
        # Raw output can contain injected prose; the GUI shows bounded text.
        if r.get("raw_response"):
            r["raw_response"] = str(r["raw_response"])[:2000]
        return r

    def test_model(self) -> dict[str, Any]:
        with self.lock:
            try:
                result = self._client_for_request().check()
                self.host_settings.update({
                    "_checked": True, "_connected": bool(result.get("connected")),
                    "_endpoint_reachable": bool(result.get("endpoint_reachable")),
                    "_model_listed": bool(result.get("model_listed")),
                    "_last_check": _now(),
                    "_last_error": "" if result.get("connected") else "端点可达，但配置的模型未出现在 /models 列表中。",
                })
                return {"ok": True, **result}
            except GameError as exc:
                self.host_settings.update({"_checked": True, "_connected": False, "_endpoint_reachable": False,
                                           "_model_listed": False, "_last_check": _now(), "_last_error": exc.message})
                return {"ok": False, "code": exc.code, "error": exc.message}
            except Exception as exc:
                # No exception string may echo an Authorization header; the
                # client only raises sanitized GameError for network failures.
                self.host_settings.update({"_checked": True, "_connected": False, "_endpoint_reachable": False,
                                           "_model_listed": False, "_last_check": _now(), "_last_error": "连接检查失败"})
                return {"ok": False, "code": "model-check-failed", "error": "连接检查失败；未保存或显示密钥。"}

    # ----- exports and maintenance ---------------------------------------
    def export(self, *, admin: bool, player: str) -> dict[str, Any]:
        with self.lock:
            env: dict[str, Any] = {"exported_at": _now(), "rules_version": RULES_VERSION,
                                   "world_id": self.sessions["world_id"], "player": player, "admin": admin,
                                   "tick": self.engine.tick, "mode": self.engine.world.get("mode")}
            if admin:
                env["world"] = self.admin_debug()
                env["player_view"] = self.view("owner")
            else:
                env["player_view"] = self.view(player)
            # Never export the runtime Host settings: even a redacted key
            # field is unnecessary evidence.
            return {"format": "ordiva.evidence-export.v1", "generated_at": _now(),
                    "filename": f"ordiva-evidence-{self.engine.tick}-{secrets.token_hex(3)}.json",
                    "document": env}

    def export_text(self, *, admin: bool, player: str) -> str:
        return json.dumps(self.export(admin=admin, player=player)["document"], ensure_ascii=False, indent=2)


__all__ = ["WorldService"]
