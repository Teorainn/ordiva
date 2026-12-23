"""NiceGUI/FastAPI host for the Ordiva v1.2 world console."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from nicegui import app, ui
import nicegui.run as _nicegui_run

from .engine import GameError
from .service import WorldService


_ASSETS = Path(__file__).resolve().parent / "web"
_SERVICE: WorldService | None = None
_REGISTERED = False


def default_data_dir() -> Path:
    """Choose a writable world directory, including for the frozen Windows app."""

    override = os.environ.get("ORDIVA_DATA_DIR")
    if override:
        return Path(override).expanduser().resolve()
    if getattr(sys, "frozen", False):
        # A released executable can be extracted anywhere and launched with an
        # arbitrary working directory.  Per-user application data is writable
        # and survives upgrades/re-extraction of the release folder.
        local = os.environ.get("LOCALAPPDATA")
        return ((Path(local) if local else Path.home() / ".ordiva") / "Ordiva" / "worlds").resolve()
    return (Path.cwd() / "data" / "worlds").resolve()


def get_service() -> WorldService:
    global _SERVICE
    if _SERVICE is None:
        _SERVICE = WorldService(default_data_dir())
    return _SERVICE


def _is_loopback(request: Request) -> bool:
    host = request.client.host if request.client else ""
    return host in ("127.0.0.1", "::1", "localhost", "testclient")


def _token(request: Request) -> str:
    return request.headers.get("x-ordiva-token", "") or request.query_params.get("token", "")


def _auth(request: Request, *, allow_local: bool = False) -> tuple[WorldService, str | None, bool, JSONResponse | None]:
    svc = get_service()
    token = _token(request)
    player = svc.identity_for_token(token)
    local = _is_loopback(request)
    if player is None and allow_local and local:
        player = "owner"
    if player is not None and player not in svc.engine.world["hosts"]:
        return svc, player, player == "owner", JSONResponse(
            {"ok": False, "code": "identity-unavailable", "error": "当前场景只有一个玩家；请 Host 切回正式局。"}, status_code=409)
    if player is None:
        return svc, None, False, JSONResponse(
            {"ok": False, "code": "unauthorized", "error": "缺少有效会话；请从 Host 的分享链接进入。"}, status_code=401)
    want = request.query_params.get("world_id", "")
    if want and want != svc.sessions["world_id"]:
        return svc, player, player == "owner", JSONResponse(
            {"ok": False, "code": "world-ended", "error": "Host 已重置或切换存档，这个旧世界不再接受操作。请重新载入 Host 的新链接。"}, status_code=409)
    return svc, player, player == "owner", None


async def _json_body(request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except Exception:
        return {}
    return body if isinstance(body, dict) else {}


def _error(exc: Exception) -> dict[str, Any]:
    if isinstance(exc, GameError):
        return {"ok": False, "code": exc.code, "error": exc.message, "details": exc.details}
    return {"ok": False, "code": "server-error", "error": "Host 操作未完成。查看终端日志；没有静默更改或重复扣款。"}


def _version_problem(svc: WorldService, request: Request, body: dict[str, Any] | None = None) -> JSONResponse | None:
    """Check a client's read version at the commit boundary, under svc.lock.

    A token proves who the caller was.  It does not prove which incarnation of
    the world they last saw.  The epoch also catches an imported save that has
    deliberately been assigned a new identity.
    """
    body = body or {}
    world_id = (request.headers.get("x-ordiva-world", "")
                or request.query_params.get("world_id", "")
                or str(body.get("world_id", "")))
    raw_epoch = (request.headers.get("x-ordiva-epoch", "")
                 or request.query_params.get("cache_epoch", "")
                 or str(body.get("world_epoch", "")))
    if not world_id or not raw_epoch:
        return JSONResponse({"ok": False, "code": "version-required",
                             "error": "写请求必须携带所依据的 world_id 与 world_epoch；未执行。"}, status_code=428)
    try:
        epoch = int(raw_epoch)
    except (TypeError, ValueError):
        epoch = -1
    if (world_id != svc.sessions["world_id"] or epoch != svc.world_epoch):
        return JSONResponse({"ok": False, "code": "world-ended",
                             "error": "Host 已重置或切换存档，这个旧页面不能再写入新世界。请重新载入当前邀请。"},
                            status_code=409)
    return None


def register_world_pages() -> None:
    global _REGISTERED
    if _REGISTERED:
        return
    _REGISTERED = True
    get_service()

    def page() -> HTMLResponse:
        html = (_ASSETS / "index.html").read_text(encoding="utf-8")
        return HTMLResponse(html)

    ui.page("/")(page)
    ui.page("/world")(page)

    @app.get("/world-assets/{name}")
    async def world_asset(name: str) -> Response:
        safe = Path(name).name
        if safe != name or Path(name).suffix.lower() not in (".js", ".css", ".svg", ".png", ".ico"):
            return JSONResponse({"error": "not found"}, status_code=404)
        target = _ASSETS / safe
        if not target.is_file():
            return JSONResponse({"error": "not found"}, status_code=404)
        media = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
                 ".svg": "image/svg+xml", ".png": "image/png"}.get(target.suffix.lower(), "application/octet-stream")
        return FileResponse(target, media_type=media, headers={"Cache-Control": "no-cache"})

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        svc = get_service()
        return {"ok": True, "service": "ordiva-v1.2", "world_id": svc.sessions["world_id"],
                "world_epoch": svc.world_epoch,
                "rules_version": svc.engine.world["rules_version"], "tick": svc.engine.tick}

    @app.get("/api/bootstrap")
    async def bootstrap(request: Request) -> JSONResponse:
        svc = get_service()
        try:
            return JSONResponse(svc.bootstrap(token=_token(request) or None, loopback=_is_loopback(request)))
        except Exception as exc:
            return JSONResponse(_error(exc), status_code=500)

    @app.get("/api/state")
    async def state(request: Request) -> JSONResponse:
        svc, player, admin, problem = _auth(request, allow_local=True)
        if problem:
            return problem
        q = request.query_params
        def flag(name: str) -> bool:
            return q.get(name, "").lower() in ("1", "true", "yes", "on")
        want_debug = flag("debug")
        if want_debug and not admin:
            return JSONResponse({"ok": False, "code": "debug-unauthorized", "error": "此会话不是获授权的 Host 调试者。"}, status_code=403)
        try:
            svc.touch(player)
            view = svc.view(player, debug=want_debug and admin, observer=q.get("observer") or None,
                            full_vision=flag("full_vision"), full_intel=flag("full_intel"), hide_tick=flag("hide_tick"))
            return JSONResponse({"ok": True, "view": view, "admin": admin,
                                 "world_epoch": svc.world_epoch,
                                 "model": svc.model_status() if admin and want_debug else None,
                                 "archives": svc.list_archives() if admin and want_debug else None})
        except Exception as exc:
            return JSONResponse(_error(exc), status_code=400)

    @app.get("/api/admin_debug")
    async def admin_debug(request: Request) -> JSONResponse:
        svc, player, admin, problem = _auth(request)
        if problem:
            return problem
        if not admin:
            return JSONResponse({"ok": False, "code": "debug-unauthorized", "error": "其他玩家会话不能访问调试状态。"}, status_code=403)
        try:
            return JSONResponse({"ok": True, "world": svc.admin_debug(), "model": svc.model_status()})
        except Exception as exc:
            return JSONResponse(_error(exc), status_code=400)

    @app.post("/api/action")
    async def action(request: Request) -> JSONResponse:
        svc, player, admin, problem = _auth(request)
        if problem:
            return problem
        body = await _json_body(request)
        rid = str(request.headers.get("x-request-id", "") or body.get("request_id", ""))
        try:
            with svc.lock:
                stale = _version_problem(svc, request, body)
                if stale:
                    return stale
                receipt = svc.command(player, body, request_id=rid)
            return JSONResponse(receipt, status_code=200 if receipt.get("ok") else 422)
        except Exception as exc:
            return JSONResponse(_error(exc), status_code=500)

    @app.post("/api/tick")
    async def tick(request: Request) -> JSONResponse:
        svc, player, admin, problem = _auth(request)
        if problem:
            return problem
        if not admin:
            return JSONResponse({"ok": False, "code": "host-only", "error": "只有 Host 能推进世界时间。"}, status_code=403)
        body = await _json_body(request)
        with svc.lock:
            stale = _version_problem(svc, request, body)
            if stale:
                return stale
            rid = str(request.headers.get("x-request-id", "") or body.get("request_id", ""))
            result = svc.command("owner", {"action": "tick", "count": int(body.get("count", 1))}, request_id=rid)
        return JSONResponse(result, status_code=200 if result.get("ok") else 422)

    @app.post("/api/auto")
    async def auto(request: Request) -> JSONResponse:
        svc, player, admin, problem = _auth(request)
        if problem:
            return problem
        if not admin:
            return JSONResponse({"ok": False, "code": "host-only", "error": "只有 Host 能控制自动演化。"}, status_code=403)
        body = await _json_body(request)
        with svc.lock:
            stale = _version_problem(svc, request, body)
            if stale:
                return stale
            out = svc.set_auto(bool(body.get("enabled")), body.get("interval"))
        return JSONResponse({"ok": True, **out})

    @app.post("/api/reset")
    async def reset(request: Request) -> JSONResponse:
        svc, player, admin, problem = _auth(request)
        if problem:
            return problem
        if not admin:
            return JSONResponse({"ok": False, "code": "host-only", "error": "只有 Host 能建立或重置世界。"}, status_code=403)
        body = await _json_body(request)
        try:
            with svc.lock:
                stale = _version_problem(svc, request, body)
                if stale:
                    return stale
                return JSONResponse(svc.reset(str(body.get("mode", "tutorial"))))
        except Exception as exc:
            return JSONResponse(_error(exc), status_code=422)

    @app.post("/api/archive")
    async def archive(request: Request) -> JSONResponse:
        svc, player, admin, problem = _auth(request)
        if problem:
            return problem
        if not admin:
            return JSONResponse(_error(GameError("host-only", "只有 Host 能复制试验存档。")), status_code=403)
        with svc.lock:
            stale = _version_problem(svc, request)
            if stale:
                return stale
            return JSONResponse(svc.archive_trial())

    @app.post("/api/import_archive")
    async def import_archive(request: Request) -> JSONResponse:
        svc, player, admin, problem = _auth(request)
        if problem:
            return problem
        if not admin:
            return JSONResponse(_error(GameError("host-only", "只有 Host 能恢复试验存档。")), status_code=403)
        body = await _json_body(request)
        try:
            with svc.lock:
                stale = _version_problem(svc, request, body)
                if stale:
                    return stale
                return JSONResponse(svc.import_archive(str(body.get("name", ""))))
        except Exception as exc:
            return JSONResponse(_error(exc), status_code=422)

    @app.get("/api/archives")
    async def archives(request: Request) -> JSONResponse:
        svc, player, admin, problem = _auth(request)
        if problem:
            return problem
        if not admin:
            return JSONResponse({"ok": False, "error": "仅 Host 可查看存档。"}, status_code=403)
        return JSONResponse({"ok": True, "archives": svc.list_archives()})

    @app.get("/api/model/status")
    async def model_status(request: Request) -> JSONResponse:
        svc, player, admin, problem = _auth(request)
        if problem:
            return problem
        if not admin:
            return JSONResponse({"ok": False, "error": "模型配置与用量只对 Host 可见。"}, status_code=403)
        return JSONResponse({"ok": True, **svc.model_status()})

    @app.post("/api/model/config")
    async def model_config(request: Request) -> JSONResponse:
        svc, player, admin, problem = _auth(request)
        if problem:
            return problem
        if not admin:
            return JSONResponse({"ok": False, "error": "只有 Host 能配置端点；玩家不能切换模型来源。"}, status_code=403)
        body = await _json_body(request)
        try:
            status = svc.configure_model(body)
            return JSONResponse({"ok": True, "status": status})
        except Exception as exc:
            out = _error(exc)
            out["status"] = svc.model_status()
            return JSONResponse(out, status_code=422)

    @app.post("/api/model/test")
    async def model_test(request: Request) -> JSONResponse:
        svc, player, admin, problem = _auth(request)
        if problem:
            return problem
        if not admin:
            return JSONResponse({"ok": False, "error": "只有 Host 能验证连接。"}, status_code=403)
        return JSONResponse(svc.test_model())

    @app.get("/api/export")
    async def export(request: Request) -> Response:
        svc, player, admin, problem = _auth(request, allow_local=True)
        if problem:
            return problem
        try:
            doc = svc.export(admin=admin, player=player)
            payload = json.dumps(doc["document"], ensure_ascii=False, indent=2)
            return Response(payload, media_type="application/json; charset=utf-8",
                            headers={"Content-Disposition": 'attachment; filename="' + doc["filename"] + '"'})
        except Exception as exc:
            return JSONResponse(_error(exc), status_code=500)

    @app.api_route("/api/selftest", methods=["GET", "POST"])
    async def selftest(request: Request) -> JSONResponse:
        svc, player, admin, problem = _auth(request)
        if problem:
            return problem
        if not admin:
            return JSONResponse({"ok": False, "error": "自动测试只能由 Host DEBUG 运行。"}, status_code=403)
        from .selfcheck import run_checks
        return JSONResponse({"ok": True, **run_checks(base_dir=svc.root)})


def launch(*, host: str = "0.0.0.0", port: int = 8787, show: bool = True, reload: bool = False,
           data_dir: str | None = None, assets_dir: str | None = None) -> None:
    global _ASSETS
    if assets_dir:
        _ASSETS = Path(assets_dir).resolve()
    if data_dir:
        global _SERVICE
        _SERVICE = WorldService(Path(data_dir).resolve())
    svc = get_service()
    svc.host_settings["_port"] = int(port)
    register_world_pages()
    svc.start_auto_thread()
    print(f"[Ordiva] v0.2.0-alpha.3 Host console: http://127.0.0.1:{port}/world")
    print(f"[Ordiva] LAN share becomes available from the Debug → 会话与网络 tab (port {port}).")
    print("[Ordiva] Host credentials live only in this terminal/browser memory, never in exports or saves.")
    # NiceGUI 4 creates a multiprocessing pool even though this console uses
    # only HTTP routes and its own service thread (never run.cpu_bound).
    # Some managed Windows desktop sessions deny multiprocessing named pipes;
    # leaving that unused pool unset keeps the GUI entry usable there, while
    # all gameplay still runs in this one authoritative Host process.
    _nicegui_run.setup = lambda: None
    ui.run(host=host, port=port, title="Ordiva v0.2.0-alpha.3 · 炉心与回响", dark=True,
           show=show, reload=reload, language="zh-CN", favicon="⚙")


__all__ = ["launch", "register_world_pages", "get_service", "default_data_dir"]
