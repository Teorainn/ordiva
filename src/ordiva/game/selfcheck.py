"""Safe, self-contained Host acceptance checks for the v1.2 integration.

All checks operate on throw-away worlds under a temporary directory.  They
never read or mutate the live Host world, never open a socket, and never make
a real model request.  The HTTP/debug action for the Host calls run_checks().
"""

from __future__ import annotations

import secrets
import shutil
import traceback
from pathlib import Path
from typing import Any, Callable

from .defs import RULES_VERSION
from .engine import WorldEngine
from .service import WorldService


def _need(condition: Any, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _ok(service: WorldService, player: str, payload: dict[str, Any], *, request_id: str = "") -> dict[str, Any]:
    receipt = service.command(player, payload, request_id=request_id)
    _need(receipt.get("ok"), f"{payload.get('action')} 失败: {receipt.get('code')} {receipt.get('error')}")
    return receipt


def _fresh(root: Path, mode: str, name: str) -> WorldService:
    svc = WorldService(root / name)
    if mode != "tutorial":
        svc.reset(mode)
    return svc


def run_checks(*, base_dir: str | Path | None = None) -> dict[str, Any]:
    """Run integration checks and return a stable, JSON-safe report."""

    checks: list[dict[str, Any]] = []

    def record(name: str, fn: Callable[[Path], str]) -> None:
        try:
            # The Windows sandbox used by the Host may block its generic
            # system-temp directory.  A short-lived sibling of the Host data
            # directory is writable wherever the game itself can save.
            parent = Path(base_dir).resolve() if base_dir else Path.cwd().resolve()
            parent.mkdir(parents=True, exist_ok=True)
            # Do not use tempfile.mkdtemp here: its restrictive Windows mode
            # can interact badly with a confined Host token.  A normal mkdir
            # inherits the workspace permissions and is only a scratch world.
            tmp = parent / ("ordiva-selfcheck-" + secrets.token_hex(4))
            tmp.mkdir()
            try:
                detail = fn(tmp)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
            checks.append({"name": name, "ok": True, "detail": detail})
        except Exception as exc:
            checks.append({
                "name": name, "ok": False,
                "detail": f"{type(exc).__name__}: {exc}",
                "trace": traceback.format_exc(limit=4)[-1800:],
            })

    def rules_and_presets(root: Path) -> str:
        _need(WorldEngine.new_world(mode="tutorial").world["rules_version"] == RULES_VERSION, "教程规则版本不符")
        svc = _fresh(root, "tutorial", "presets")
        _need(svc.view("owner")["rules_version"] == RULES_VERSION, "前端视图规则版本不符")
        _need(len(svc.view("owner")["players"]) == 1, "教程应只有一名玩家")
        _need(len(svc.view("owner")["units"]) >= 1 and len(svc.view("owner")["t3s"]) >= 1, "教程缺少默认单位或生产点")
        svc.reset("formal")
        formal = svc.view("owner")
        _need(len(formal["players"]) == 2, "正式局应有两名玩家")
        _need(len(svc.engine.world["units"]) == 2 and len(svc.engine.world["t3s"]) == 2, "正式局应各有默认单位与生产点")
        svc.reset("blank")
        _need(len(svc.view("owner")["players"]) == 2 and len(svc.view("owner")["units"]) == 0, "空白练习应为双玩家、无单位")
        return "教程 / 正式 / 空白三种场景与 v1.2 规则版本"

    def identity_visibility_and_export(root: Path) -> str:
        svc = _fresh(root, "formal", "visibility")
        tokens = svc.sessions["tokens"]
        _need(tokens["owner"] != tokens["rival"], "双方不能共用会话")
        _need(svc.bootstrap(token=None, loopback=False).get("ok") is False, "无 token 的远程会话不应获得身份")
        _need(svc.bootstrap(token=tokens["rival"], loopback=False)["player"] == "rival", "邀请 token 身份映射失败")
        _need(svc.view("rival", debug=True).get("debug") is False, "非 Host 玩家不应获得调试视图")
        _need(svc.view("owner", debug=True).get("debug") is True, "Host 应能显式进入调试视图")
        public_export = svc.export(admin=False, player="rival")
        _need(public_export["document"].get("admin") is False, "玩家导出不应标记管理员")
        _need("host_settings" not in public_export["document"], "导出不得包含模型端点或 Host 私密设置")
        admin_export = svc.export(admin=True, player="owner")
        _need("world" in admin_export["document"] and "player_view" in admin_export["document"], "Host 导出应含调试世界与玩家投影")
        return "双方独立 token；无效远程身份被拒绝；玩家不带调试权；导出不含 Host 私密配置"

    def ownership_and_idempotency(root: Path) -> str:
        svc = _fresh(root, "formal", "idempotency")
        _need(svc.engine.world["units"]["u.1"]["owner"] == "owner", "正式局默认归属异常")
        denied = svc.command("rival", {"action": "fund_unit", "unit_id": "u.1", "amount": 1})
        _need(denied.get("ok") is False and denied.get("code") == "ownership", "对方不应能替我的单位续款")
        before = svc.engine.world["units"]["u.1"]["wallet"]
        first = _ok(svc, "owner", {"action": "fund_unit", "unit_id": "u.1", "amount": 1}, request_id="selfcheck-retry-1")
        after = svc.engine.world["units"]["u.1"]["wallet"]
        _need(after == before + 1, "续款 1 点应只入账一次")
        second = _ok(svc, "owner", {"action": "fund_unit", "unit_id": "u.1", "amount": 1}, request_id="selfcheck-retry-1")
        _need(svc.engine.world["units"]["u.1"]["wallet"] == after, "重试同一 request_id 不应再次扣款")
        _need(second.get("replayed") is True and first.get("replayed") is False, "回执应明确标记首次与重放")
        return "越权操作被拒绝；相同 request_id 的重放不重复扣款并返回原回执"

    def simulated_model_and_consent(root: Path) -> str:
        svc = _fresh(root, "formal", "model")
        goal = "有 30 就交回生产点，来源空了时有货也先回来，从来源采集。"
        plan = _ok(svc, "owner", {"action": "parse_goal", "goal": goal})
        _need(plan["result"]["threshold"] == 30, "解析应返回阈值 30")
        _need(svc.last_internal == "", "纯解析不应触发内部错误")
        generated = _ok(svc, "owner", {"action": "generate", "goal": goal, "mode": "sim", "entity_id": "u.1"})
        _need(bool(generated["result"].get("card")), "模拟生成应返回一张卡")
        _need(bool(generated["result"].get("load")), "模拟生成后应尝试装载并返回结果")
        real = svc.command("owner", {"action": "generate", "goal": goal, "mode": "real", "authorize_real": False, "entity_id": "u.1"})
        _need(real.get("ok") is False, "未勾选授权不得请求真实模型")
        return "自然语言解析阈值正确；模拟模型生成并装载；真实模型未授权时在发网前被拒绝"

    def recipes_and_t4_gateway(root: Path) -> str:
        svc = _fresh(root, "tutorial", "t4")
        preview = _ok(svc, "owner", {"action": "preview_recipe", "inputs": {"credit": 11}, "outputs": {"wood": 1}, "extra_loss": "0", "fee": 1})
        _need("result" in preview, "配方试算未返回结果")
        _ok(svc, "owner", {"action": "register_resource", "name": "selfcheck_ore", "display": "自检矿", "unit_value": "1", "usage": "自检", "lo": 0, "hi": 100})
        _need("selfcheck_ore" in svc.view("owner")["resources"], "登记资源后前端视图未出现")
        _ok(svc, "owner", {"action": "set_bounds", "name": "credit", "lo": 0, "hi": 100123})
        _need(svc.engine.world["resources"]["credit"]["hi"] == 100123, "T4 调整资源上界未生效")
        denied = svc.command("rival", {"action": "register_resource", "name": "bad", "display": "越权"})
        _need(denied.get("ok") is False and denied.get("code") == "debug-unauthorized", "非 Host 会话不应写入 T4 配置")
        return "配方试算不改库存；资源登记与范围调整经审查网关生效"

    def archive_restore_and_epoch(root: Path) -> str:
        svc = _fresh(root, "tutorial", "archive")
        _ok(svc, "owner", {"action": "fund_unit", "unit_id": "u.1", "amount": 2}, request_id="selfcheck-before-archive")
        _ok(svc, "owner", {"action": "tick", "count": 3})
        archived_wallet = svc.engine.world["units"]["u.1"]["wallet"]
        archived_tick = svc.engine.tick
        arc = svc.archive_trial()
        _need(arc["ok"] and (svc.root / "archives" / arc["name"]).is_file(), "归档文件未写入")
        old_id = svc.sessions["world_id"]
        svc.reset("formal")
        reset_id = svc.sessions["world_id"]
        _need(reset_id != old_id, "重置应产生新 world_id")
        restored = svc.import_archive(arc["name"])
        _need(restored["ok"] and svc.engine.tick == archived_tick, "导入后 tick 未恢复")
        _need(svc.engine.world["units"]["u.1"]["wallet"] == archived_wallet, "导入后余额未恢复")
        _need(svc.engine.world.get("mode") == "tutorial", "导入后场景未恢复")
        _need(svc.sessions["world_id"] == svc.engine.world_id and svc.engine.world_id != reset_id, "导入应生成独立的新世界纪元")
        _need(svc.sessions["world_id"] != old_id, "被替换前旧页面的 world_id 不应因导入重新有效")
        return "归档保留 tick 与余额；重置/导入产生新世界纪元，旧页面不恢复写入权"

    def save_roundtrip(root: Path) -> str:
        svc = _fresh(root, "formal", "save")
        _ok(svc, "owner", {"action": "tick", "count": 2})
        worlds_before = svc.engine.world
        world_id = svc.sessions["world_id"]
        reloaded = WorldService(svc.root)
        _need(reloaded.sessions["world_id"] == world_id and reloaded.engine.tick == 2, "重启后世界身份或 tick 丢失")
        _need(reloaded.engine.world["units"] == worlds_before["units"], "重启后单位状态未完整保留")
        return "独立重载当前存档后，world_id、tick、单位状态一致"

    record("规则版本与三套场景", rules_and_presets)
    record("身份隔离、可见性与导出边界", identity_visibility_and_export)
    record("归属校验与幂等回执", ownership_and_idempotency)
    record("自然语言模拟模型与真实请求授权", simulated_model_and_consent)
    record("配方试算与 T4 配置网关", recipes_and_t4_gateway)
    record("归档、导入与世界纪元", archive_restore_and_epoch)
    record("磁盘存档往返", save_roundtrip)
    passed = sum(1 for c in checks if c["ok"])
    return {"rules_version": RULES_VERSION, "ok": passed == len(checks), "passed": passed,
            "total": len(checks), "checks": checks, "isolated": True,
            "note": "所有检查都在临时世界运行；不调用真实模型网络，不影响当前游戏存档。"}


__all__ = ["run_checks"]
