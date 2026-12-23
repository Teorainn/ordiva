"""Regression tests for audit DS-2026-12-23-01 (A01--A12).

These tests use the real engine/service rather than mocks for game rules.  The
few deliberate failures are injected at persistence or event boundaries.
"""

from __future__ import annotations

import json
import shutil
import unittest
import uuid
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from starlette.requests import Request

from ordiva.game import dsl
from ordiva.game.engine import (
    ATTACK_FEE,
    INVADE_FEE,
    PRODUCE_ACTION_FEE,
    T3_INTERCEPT_FEE,
    TRANSFER_FEE,
    GameError,
    WorldEngine,
)
from ordiva.game.llm import generate_and_load, model_plan_key
from ordiva.game.server import _version_problem
from ordiva.game.service import WorldService
from ordiva.game.views import player_view


GOAL = "从来源采集，装满 50 后交回核心；来源为空时返回"
_SCRATCH_ROOT = Path(__file__).resolve().parents[1] / ".test-tmp-audit"


@contextmanager
def _scratch(prefix: str):
    """Create a normal workspace directory without tempfile's owner-only ACL.

    The latter cannot be written by the Windows confined test token, even when
    its parent workspace is writable.  Cleanup is best effort for the same
    sandbox restriction; the directory lives only in the ignored build scratch.
    """

    _SCRATCH_ROOT.mkdir(exist_ok=True)
    path = _SCRATCH_ROOT / f"{prefix}{uuid.uuid4().hex[:8]}"
    path.mkdir()
    try:
        yield str(path)
    finally:
        shutil.rmtree(path, ignore_errors=True)


class EconomyAndCombatAuditTests(unittest.TestCase):
    def setUp(self):
        self.e = WorldEngine.new_world(mode="blank")

    def produce(self, t3_id: str = "t3.alpha", kind: str = "collector", **kwargs) -> dict:
        t3 = self.e.world["t3s"][t3_id]
        x, y = self.e._free_birth_cell(t3)
        return self.e.produce_and_load(t3_id, kind, x, y, **kwargs)

    def teleport(self, unit_id: str, x: int, y: int) -> None:
        unit = self.e.world["units"][unit_id]
        old = f"{unit['x']},{unit['y']}"
        if self.e.world["occ"].get(old) == unit_id:
            del self.e.world["occ"][old]
        unit["x"], unit["y"] = x, y
        self.e.world["occ"][f"{x},{y}"] = unit_id

    def test_a01_default_production_debits_once_and_never_double_charges(self):
        before = deepcopy(self.e.world)
        result = self.produce()
        self.assertEqual(result["costs"], {
            "price": 60, "action_fee": PRODUCE_ACTION_FEE, "start_credit": 8, "host_L": 1,
        })
        uid = result["unit_id"]
        unit = self.e.world["units"][uid]
        self.assertEqual((unit["wallet"], unit["owner"], unit["kind"]), (8, "owner", "collector"))
        self.assertEqual(self.e.world["inventories"]["cell:2,4"]["credit"], 100 - 60 - 1 - 8)
        self.assertEqual(self.e.world["hosts"]["owner"]["quota"], 9)
        self.assertEqual(len([x for x in self.e.world["events"] if x["kind"] == "produce"]), 1)
        self.assertLess(before["counter"], self.e.world["counter"])

    def test_a01_failed_event_or_save_rolls_back_every_asset(self):
        original_event = self.e._event
        calls = []

        def fail_production(kind, message, **kwargs):
            calls.append(kind)
            if kind == "produce":
                raise GameError("injected-event-failure", "injected after debit")
            return original_event(kind, message, **kwargs)

        before = deepcopy(self.e.world)
        self.e._event = fail_production  # type: ignore[method-assign]
        with self.assertRaises(GameError):
            self.produce()
        self.assertEqual(self.e.world, before)

        with _scratch("audit-a01-") as tmp:
            svc = WorldService(tmp)
            svc.reset("blank")
            before = deepcopy(svc.engine.world)
            t3 = svc.engine.world["t3s"]["t3.alpha"]
            x, y = svc.engine._free_birth_cell(t3)
            original_save = svc.engine.save

            def fail_save(_path):
                raise OSError("disk full")

            svc.engine.save = fail_save  # type: ignore[method-assign]
            receipt = svc.command("owner", {"action": "produce", "t3_id": "t3.alpha", "kind": "collector",
                                            "x": x, "y": y}, request_id="audit-a01")
            self.assertFalse(receipt["ok"])
            self.assertEqual(receipt["code"], "internal-error")
            self.assertEqual(svc.engine.world, before)
            svc.engine.save = original_save  # type: ignore[method-assign]
            self.assertEqual(WorldEngine.load_world(svc.path).world, before)

    def test_a02_ground_handoff_debits_three_then_refunds_three_with_events(self):
        w = WorldEngine.new_world(mode="tutorial")
        before = deepcopy(w.world)
        up = w.unit_transfer_ground("u.1", "credit", 3, "pickup")
        self.assertEqual(up["wallet"], 8 - TRANSFER_FEE)
        self.assertEqual(w.world["units"]["u.1"]["cargo"], {"credit": 3})
        self.assertEqual(w.world["inventories"]["cell:2,4"]["credit"], 97)
        down = w.unit_transfer_ground("u.1", "credit", 3, "drop")
        self.assertEqual(down["wallet"], 8 - 2 * TRANSFER_FEE)
        self.assertEqual(w.world["units"]["u.1"]["cargo"], {})
        self.assertEqual(w.world["inventories"]["cell:2,4"]["credit"], 100)
        self.assertEqual([x["kind"] for x in w.world["events"][len(before["events"]):]],
                         ["pickup", "ground-drop"])
        self.assertEqual(player_view(w)["inventories"]["cell:2,4"]["credit"], 100)

        # A rejected removal/placement leaves wallet, cargo, and ground intact.
        w.world["units"]["u.1"]["capacity"] = 2
        frozen = deepcopy(w.world)
        with self.assertRaises(GameError) as raised:
            w.unit_transfer_ground("u.1", "credit", 3, "pickup")
        self.assertEqual(raised.exception.code, "capacity")
        self.assertEqual(w.world, frozen)

    def test_a02_noncredit_and_missing_fee_are_atomic(self):
        w = WorldEngine.new_world(mode="tutorial")
        w.world["units"]["u.1"]["cargo"]["wood"] = 2
        w.world["inventories"]["cell:2,4"]["wood"] = 0
        before = deepcopy(w.world)
        w.unit_transfer_ground("u.1", "wood", 2, "drop")
        self.assertEqual(w.world["units"]["u.1"]["cargo"], {})
        self.assertEqual(w.world["inventories"]["cell:2,4"]["wood"], 2)
        self.assertEqual(w.world["units"]["u.1"]["wallet"], 7)
        frozen = deepcopy(w.world)
        with self.assertRaises(GameError) as raised:
            w.unit_transfer_ground("u.1", "wood", 3, "pickup")
        self.assertEqual(raised.exception.code, "insufficient-ground")
        self.assertEqual(w.world, frozen)
        w.world["units"]["u.1"]["wallet"] = 0
        frozen = deepcopy(w.world)
        with self.assertRaises(GameError) as raised:
            w.unit_transfer_ground("u.1", "wood", 2, "pickup")
        self.assertEqual(raised.exception.code, "insufficient-fee")
        self.assertEqual(w.world, frozen)

    def test_a07_invasion_requires_the_core_cell_and_charges_only_on_success(self):
        uid = self.produce()["unit_id"]
        alpha = self.e.world["t3s"]["t3.alpha"]
        beta = self.e.world["t3s"]["t3.beta"]

        self.teleport(uid, beta["x"] - 1, beta["y"])
        before = deepcopy(self.e.world)
        with self.assertRaises(GameError) as raised:
            self.e.attempt_invade(uid, "t3.beta")
        self.assertEqual(raised.exception.code, "out-of-range")
        self.assertEqual(self.e.world, before)

        self.teleport(uid, beta["x"], beta["y"])
        before = deepcopy(self.e.world)
        with self.assertRaises(GameError) as raised:
            self.e.attempt_invade(uid, "t3.alpha")
        self.assertEqual(raised.exception.code, "friendly-target")
        self.assertEqual(self.e.world, before)

        result = self.e.attempt_invade(uid, "t3.beta")
        self.assertEqual(result["fee"], INVADE_FEE)
        self.assertEqual(self.e.world["units"][uid]["wallet"], 8 - INVADE_FEE)
        beta = self.e.world["t3s"]["t3.beta"]
        self.assertEqual(beta["control_slot"], "owner")
        self.assertTrue(beta["disabled"])
        self.assertFalse(beta["active"])
        self.assertEqual(alpha["control_slot"], None)

    def test_a07_failed_invasion_and_paid_interception_keep_distinct_commit_semantics(self):
        uid = self.produce()["unit_id"]
        beta = self.e.world["t3s"]["t3.beta"]
        self.teleport(uid, beta["x"], beta["y"])
        self.e.world["units"][uid]["wallet"] = 0
        before = deepcopy(self.e.world)
        with self.assertRaises(GameError) as raised:
            self.e.attempt_invade(uid, "t3.beta")
        self.assertEqual(raised.exception.code, "insufficient-fee")
        self.assertEqual(self.e.world, before)

        self.e.world["units"][uid]["wallet"] = 8
        beta = self.e.world["t3s"]["t3.beta"]
        beta["defense_enabled"] = True
        beta["defense_active"] = True
        beta["policy"]["intercept_enabled"] = True
        beta["control_slot"] = None
        self.e.world["t3_accounts"]["t3.beta"]["credit"] = T3_INTERCEPT_FEE
        before = deepcopy(self.e.world)
        with self.assertRaises(GameError) as raised:
            self.e.attempt_invade(uid, "t3.beta")
        self.assertTrue(raised.exception.committed)
        self.assertEqual(raised.exception.code, "intercepted")
        self.assertEqual(self.e.world["t3_accounts"]["t3.beta"]["credit"], 0)
        self.assertEqual(self.e.world["units"][uid]["wallet"], before["units"][uid]["wallet"])
        beta = self.e.world["t3s"]["t3.beta"]
        self.assertIsNone(beta["control_slot"])
        self.assertTrue(beta["active"])
        self.assertEqual(self.e.world["events"][-1]["kind"], "intercept")

    def test_a07_event_failure_rolls_back_lethal_damage_and_fee(self):
        attacker_id = self.produce("t3.alpha", "raider")["unit_id"]
        target_id = self.produce("t3.beta", "collector")["unit_id"]
        attacker = self.e.world["units"][attacker_id]
        target = self.e.world["units"][target_id]
        self.teleport(attacker_id, target["x"], target["y"] - 1)
        attacker["attack"] = max(attacker["attack"], target["hp"])
        original_event = self.e._event

        def fail_destroyed(kind, message, **kwargs):
            if kind == "unit-destroyed":
                raise GameError("injected-event-failure", "injected after hp reached zero")
            return original_event(kind, message, **kwargs)

        before = deepcopy(self.e.world)
        self.e._event = fail_destroyed  # type: ignore[method-assign]
        with self.assertRaises(GameError):
            self.e._attack_t2(attacker, target, fee=ATTACK_FEE)
        self.assertEqual(self.e.world, before)

    def test_a12_limits_are_checked_for_all_holders_and_rejected_writes_roll_back(self):
        uid = self.produce()["unit_id"]
        unit = self.e.world["units"][uid]
        ground = self.e.world["inventories"]["cell:2,4"]
        self.assertEqual(ground["credit"], 31)
        self.assertEqual(self.e.world["hosts"]["owner"]["quota"], 9)

        # Missing buckets are real zero balances: a positive lower bound cannot
        # silently create/exempt them, nor may a limit invalidate old stock.
        before = deepcopy(self.e.world)
        with self.assertRaises(GameError) as raised:
            self.e.set_resource_bounds("credit", 1, 100000)
        self.assertEqual(raised.exception.code, "bounds-conflict")
        self.assertEqual(self.e.world, before)
        with self.assertRaises(GameError) as raised:
            self.e.set_resource_bounds("credit", 0, 8)
        self.assertEqual(raised.exception.code, "bounds-conflict")
        self.assertEqual(self.e.world, before)

        # A fee that takes the last unit below the lower bound is rolled back
        # with the whole delivery, including its stock and event.
        self.e.world["resources"]["credit"]["lo"] = 8
        unit["wallet"] = 8
        frozen = deepcopy(self.e.world)
        with self.assertRaises(GameError) as raised:
            self.e.unit_transfer_ground(uid, "credit", 1, "pickup")
        self.assertEqual(raised.exception.code, "inventory-bounds")
        self.assertEqual(self.e.world, frozen)

    def test_a12_bounds_setter_rejects_stale_stock_and_uses_exclusive_upper_bound(self):
        before = deepcopy(self.e.world)
        with self.assertRaises(GameError) as raised:
            self.e.set_resource_bounds("credit", 0, 200)
        self.assertEqual(raised.exception.code, "bounds-conflict")
        self.assertEqual(self.e.world, before)
        ok = self.e.set_resource_bounds("credit", 0, 201)
        self.assertTrue(ok["ok"])
        self.assertEqual((self.e.world["resources"]["credit"]["lo"],
                          self.e.world["resources"]["credit"]["hi"]), (0, 201))


class ServiceAuditTests(unittest.TestCase):
    def setUp(self):
        self.root = _SCRATCH_ROOT / f"audit-service-{uuid.uuid4().hex[:8]}"
        self.root.mkdir(parents=True)
        self.svc = WorldService(self.root)

    def tearDown(self):
        self.svc.auto = False
        shutil.rmtree(self.root, ignore_errors=True)

    def request(self, world: str, epoch: int | None = None) -> Request:
        headers = []
        if world:
            headers.append((b"x-ordiva-world", world.encode()))
        if epoch is not None:
            headers.append((b"x-ordiva-epoch", str(epoch).encode()))
        return Request({
            "type": "http", "method": "POST", "path": "/api/action",
            "query_string": b"", "client": ("127.0.0.1", 12345),
            "server": ("127.0.0.1", 8876), "scheme": "http",
            "headers": headers,
        })

    def test_a03_reset_and_import_invalidate_old_page_epoch_and_tokens(self):
        self.svc.reset("formal")
        old_world = self.svc.sessions["world_id"]
        old_epoch = self.svc.world_epoch
        old_tokens = deepcopy(self.svc.sessions["tokens"])
        self.assertIsNone(_version_problem(self.svc, self.request(old_world, old_epoch)))
        self.svc.reset("tutorial")
        stale = _version_problem(self.svc, self.request(old_world, old_epoch))
        self.assertIsNotNone(stale)
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(json.loads(stale.body)["code"], "world-ended")
        self.assertNotEqual(old_world, self.svc.sessions["world_id"])
        self.assertGreater(self.svc.world_epoch, old_epoch)
        self.assertNotEqual(old_tokens, self.svc.sessions["tokens"])
        self.assertIsNone(self.svc.identity_for_token(old_tokens["owner"]))
        self.assertIsNone(_version_problem(
            self.svc, self.request(self.svc.sessions["world_id"], self.svc.world_epoch)))

        # Importing an archive is another incarnation, not a return to the old
        # epoch that an old page may still be holding.
        name = self.svc.archive_trial()["name"]
        before_epoch = self.svc.world_epoch
        self.svc.import_archive(name)
        self.assertGreater(self.svc.world_epoch, before_epoch)
        self.assertIsNotNone(_version_problem(self.svc, self.request(old_world, old_epoch)))
        self.assertIsNotNone(_version_problem(self.svc, self.request(old_world, before_epoch)))

    def test_a03_version_guard_accepts_body_epoch_and_rejects_a_stale_one(self):
        # The documented JSON field is accepted just like the browser headers,
        # so non-browser write clients do not have to know a private header.
        self.assertIsNone(_version_problem(
            self.svc, self.request(""),
            {"world_id": self.svc.sessions["world_id"],
             "world_epoch": self.svc.world_epoch}))
        stale = _version_problem(
            self.svc, self.request(""),
            {"world_id": self.svc.sessions["world_id"],
             "world_epoch": self.svc.world_epoch - 1})
        self.assertIsNotNone(stale)
        self.assertEqual(stale.status_code, 409)
        missing = _version_problem(self.svc, self.request(""), {})
        self.assertIsNotNone(missing)
        self.assertEqual(missing.status_code, 428)

    def test_a04_request_id_is_scoped_by_seat_replayed_without_dispatch_and_conflict_rejected(self):
        self.svc.reset("formal")
        req = {"action": "step_unit", "unit_id": "u.1"}
        rival_req = {"action": "step_unit", "unit_id": "u.2"}
        first = self.svc.command("owner", req, request_id="same-rid")
        self.assertTrue(first["ok"], first)
        rival = self.svc.command("rival", rival_req, request_id="same-rid")
        self.assertTrue(rival["ok"], rival)
        self.assertFalse(rival.get("replayed"))
        state = deepcopy(self.svc.engine.world)
        replay = self.svc.command("owner", req, request_id="same-rid")
        self.assertTrue(replay["replayed"])
        self.assertEqual({k: v for k, v in replay.items() if k != "replayed"},
                         {k: v for k, v in first.items() if k != "replayed"})
        self.assertEqual(self.svc.engine.world, state)

        conflict = self.svc.command("owner", {"action": "step_unit", "unit_id": "u.9"},
                                    request_id="same-rid")
        self.assertFalse(conflict["ok"])
        self.assertEqual(conflict["code"], "request-id-conflict")
        self.assertEqual(self.svc.engine.world, state)

        # The receipt is in the same durable world replacement as the action;
        # a fresh process can recognise the retry without executing it again.
        restarted = WorldService(self.root)
        replay2 = restarted.command("owner", req, request_id="same-rid")
        self.assertTrue(replay2["replayed"])
        self.assertEqual(restarted.engine.world, state)

    def test_a04_unsaved_or_failed_receipt_does_not_become_a_false_success(self):
        self.svc.reset("formal")
        before = deepcopy(self.svc.engine.world)
        original_stage = self.svc._stage_receipt

        def fail_stage(key, receipt, fingerprint):
            raise RuntimeError("injected receipt staging failure")

        self.svc._stage_receipt = fail_stage  # type: ignore[method-assign]
        result = self.svc.command("owner", {"action": "step_unit", "unit_id": "u.1"},
                                  request_id="not-committed")
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], "internal-error")
        self.assertEqual(self.svc.engine.world, before)
        self.svc._stage_receipt = original_stage  # type: ignore[method-assign]

    def test_auto_tick_failure_rolls_back_world_and_cache_epoch_together(self):
        self.svc.reset("formal")
        before = deepcopy(self.svc.engine.world)
        before_epoch = self.svc.cache_epoch
        self.svc.set_auto(True, 0.4)
        try:
            with patch.object(self.svc.engine, "save", side_effect=OSError("injected auto save failure")):
                with self.assertRaises(OSError):
                    self.svc._auto_step()
            self.assertEqual(self.svc.engine.world, before)
            self.assertEqual(self.svc.cache_epoch, before_epoch)
            self.assertEqual(WorldEngine.load_world(self.svc.path).world, before)
        finally:
            self.svc.set_auto(False)

    def test_tick_command_has_a_single_commit_point(self):
        self.svc.reset("formal")
        before = deepcopy(self.svc.engine.world)
        real_save = self.svc.engine.save
        calls = 0

        def fail_second_save(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("injected second-save failure")
            return real_save(*args, **kwargs)

        # Before the fix advance_tick saved internally and _after_change saved
        # again. Failing only the second write left the disk ahead of the
        # rolled-back world, so the caller saw a failed tick that was committed.
        with patch.object(self.svc.engine, "save", side_effect=fail_second_save):
            receipt = self.svc.command("owner", {"action": "tick", "count": 1}, request_id="one-commit")
        # With one commit point the second call never happens. The old code
        # tried it, and a real failure there left the tick on disk even though
        # the service had rolled its in-memory world back.
        self.assertTrue(receipt["ok"])
        self.assertEqual(calls, 1)
        self.assertEqual(self.svc.engine.tick, before["tick"] + 1)
        self.assertEqual(WorldEngine.load_world(self.svc.path).world, self.svc.engine.world)

    def test_direct_engine_tick_keeps_its_default_save_but_service_can_group_it(self):
        self.svc.reset("formal")
        before = deepcopy(self.svc.engine.world)
        self.svc.engine.advance_tick(persist=False)
        self.assertEqual(self.svc.engine.tick, before["tick"] + 1)
        self.assertEqual(WorldEngine.load_world(self.svc.path).world, before)
        self.svc.engine.save(self.svc.path)
        self.assertEqual(WorldEngine.load_world(self.svc.path).tick, before["tick"] + 1)

    def test_a05_bad_version_bad_json_and_failed_session_preserve_the_old_world(self):
        self.svc.reset("formal")
        world_bytes = self.svc.path.read_bytes()
        raw = json.loads(world_bytes.decode("utf-8"))
        raw["rules_version"] = "tampered"
        self.svc.path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        tampered_bytes = self.svc.path.read_bytes()
        with self.assertRaises(GameError):
            WorldService(self.root)
        self.assertEqual(self.svc.path.read_bytes(), tampered_bytes)

        self.svc.path.write_text("{broken json", encoding="utf-8")
        broken_bytes = self.svc.path.read_bytes()
        with self.assertRaises(Exception):
            WorldService(self.root)
        self.assertEqual(self.svc.path.read_bytes(), broken_bytes)

        # Restore a valid world, then make session persistence fail during reset.
        self.svc.path.write_bytes(world_bytes)
        svc = WorldService(self.root)
        old_world = svc.sessions["world_id"]
        old_tokens = deepcopy(svc.sessions["tokens"])
        old_state = deepcopy(svc.engine.world)
        old_epoch = svc.world_epoch
        original_save = svc._save_sessions

        def fail_save():
            raise OSError("read-only session directory")

        svc._save_sessions = fail_save  # type: ignore[method-assign]
        with self.assertRaises(OSError):
            svc.reset("tutorial")
        self.assertEqual(svc.sessions["world_id"], old_world)
        self.assertEqual(svc.sessions["tokens"], old_tokens)
        self.assertEqual(svc.engine.world, old_state)
        self.assertEqual(svc.world_epoch, old_epoch)
        self.assertEqual(WorldEngine.load_world(svc.path).world, old_state)
        svc._save_sessions = original_save  # type: ignore[method-assign]

    def test_a05_backup_failure_never_reaches_world_replace(self):
        self.svc.reset("formal")
        before = deepcopy(self.svc.engine.world)
        old_id = self.svc.sessions["world_id"]
        with patch("ordiva.game.service.shutil.copy2", side_effect=OSError("backup denied")):
            with self.assertRaises(OSError):
                self.svc.reset("tutorial")
        self.assertEqual(self.svc.engine.world, before)
        self.assertEqual(self.svc.sessions["world_id"], old_id)
        self.assertEqual(WorldEngine.load_world(self.svc.path).world, before)


class PrivacyAndDefaultsAuditTests(unittest.TestCase):
    def test_a06_public_event_never_carries_a_private_ledger_view(self):
        e = WorldEngine.new_world(mode="formal")
        private = e._event("audit-secret", "owner-only amount 37", actor="owner", owner="owner", public=False,
                           balance=37)
        public = e._event("audit-public", "public result 3", actor="T4", public=True, result=3)
        own = player_view(e, "owner")
        other = player_view(e, "rival")
        own_ids = {x["seq"] for x in own["events"]}
        other_ids = {x["seq"] for x in other["events"]}
        self.assertIn(private["seq"], own_ids)
        self.assertNotIn(private["seq"], other_ids)
        self.assertIn(public["seq"], own_ids)
        self.assertIn(public["seq"], other_ids)
        self.assertNotIn("private", other)
        self.assertNotIn("37", json.dumps(other["events"], ensure_ascii=False))

    def test_a06_hidden_clock_removes_structural_and_prose_ticks_but_world_advances(self):
        e = WorldEngine.new_world(mode="formal")
        e.advance_tick()
        e._event("clock-prose", "事件发生于 tick 9，下一 tick 为 10", actor="owner", owner="owner")
        hidden = player_view(e, "owner", hide_tick=True)
        text = json.dumps(hidden, ensure_ascii=False)
        self.assertNotIn('"tick": 10', text)
        self.assertNotIn('"tick": 9', text)
        self.assertNotIn("发生于 tick 9", text)
        self.assertNotIn("下一 tick 为 10", text)
        self.assertNotIn("var.tick", [v.get("id") for v in hidden.get("vars", [])])
        cards = hidden.get("cards", [])
        if isinstance(cards, dict):
            cards = list(cards.values())
        for card in cards:
            versions = card.get("versions", [])
            for version in versions if isinstance(versions, list) else []:
                self.assertNotIn("tick", json.dumps(version, ensure_ascii=False).lower())
        visible = player_view(e, "owner")
        self.assertEqual(visible["tick"], e.tick)
        self.assertEqual(e.advance_tick()["tick"], e.tick)

    def test_a06_export_and_source_observer_are_scoped(self):
        with _scratch("ordiva-audit-view-") as tmp:
            svc = WorldService(tmp)
            try:
                svc.reset("formal")
                e = svc.engine
                e.advance_tick()
                export = svc.export(admin=False, player="owner")
                encoded = json.dumps(export, ensure_ascii=False)
                self.assertNotIn(svc.sessions["tokens"]["rival"], encoded)
                self.assertNotIn("host_settings", encoded)
                for player in ("owner", "rival"):
                    view = player_view(e, player)
                    for src in view.get("sources", {}).values() if isinstance(view.get("sources"), dict) else []:
                        if isinstance(src, dict) and "observers" in src:
                            self.assertTrue(set(src["observers"]) <= {player})
            finally:
                svc.auto = False

    def test_a09_model_cache_is_scoped_to_seat_endpoint_model_and_capability(self):
        e = WorldEngine.new_world(mode="blank")
        owner_id = e.produce_and_load("t3.alpha", "collector", *e._free_birth_cell(e.world["t3s"]["t3.alpha"]))["unit_id"]
        rival_id = e.produce_and_load("t3.beta", "collector", *e._free_birth_cell(e.world["t3s"]["t3.beta"]))["unit_id"]
        started = e.world["hosts"]["owner"]["quota"]
        first = generate_and_load(e, goal=GOAL, mode="sim", player="owner", entity_id=owner_id)
        self.assertFalse(first["cached"])
        self.assertEqual(first["card"]["owner"], "owner")
        self.assertEqual(e.world["hosts"]["owner"]["quota"], started - 2)
        replay = generate_and_load(e, goal=GOAL, mode="sim", player="owner", entity_id=owner_id)
        self.assertTrue(replay["cached"])
        # A cache hit avoids generation, but loading the cached programme is
        # still a paid execution with its own Host fee.
        self.assertEqual(e.world["hosts"]["owner"]["quota"], started - 3)

        rival_first = generate_and_load(e, goal=GOAL, mode="sim", player="rival", entity_id=rival_id)
        self.assertFalse(rival_first["cached"])
        self.assertEqual(rival_first["card"]["owner"], "rival")
        self.assertEqual(e.world["hosts"]["rival"]["quota"], 7)
        rival_replay = generate_and_load(e, goal=GOAL, mode="sim", player="rival", entity_id=rival_id)
        self.assertTrue(rival_replay["cached"])
        self.assertEqual(e.world["hosts"]["rival"]["quota"], 6)

        # This unit is a capability probe, not a test of production funding.
        t3 = e.world["t3s"]["t3.alpha"]
        e._ground(t3["x"], t3["y"])["credit"] = 200
        raider_id = e.produce_and_load("t3.alpha", "raider", *e._free_birth_cell(e.world["t3s"]["t3.alpha"]))["unit_id"]
        before = deepcopy(e.world)
        with self.assertRaises(GameError) as raised:
            generate_and_load(e, goal=GOAL, mode="sim", player="owner", entity_id=raider_id)
        self.assertEqual(raised.exception.code, "model-no-gather")
        self.assertEqual(e.world["hosts"]["owner"]["quota"], before["hosts"]["owner"]["quota"])

        base = model_plan_key("sim", "m", GOAL, endpoint="http://a/v1", player="owner", capability="gather")
        self.assertNotEqual(base, model_plan_key("sim", "m", GOAL, endpoint="http://b/v1", player="owner", capability="gather"))
        self.assertNotEqual(base, model_plan_key("sim", "m2", GOAL, endpoint="http://a/v1", player="owner", capability="gather"))
        self.assertNotEqual(base, model_plan_key("sim", "m", GOAL, endpoint="http://a/v1", player="rival", capability="gather"))
        self.assertNotEqual(base, model_plan_key("sim", "m", GOAL, endpoint="http://a/v1", player="owner", capability="build"))

    def test_a08_client_accepts_v1_base_and_does_not_double_the_chat_path(self):
        from ordiva.game.llm import HostModelClient
        client = HostModelClient(endpoint="http://127.0.0.1:8000/v1", api_key="test", model="m")
        seen = []
        response = {"model": "m", "choices": [{"message": {"content": "{}"}}],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 2}}
        from ordiva.game import llm as llm_module

        class FakeResponse:
            def __init__(self, payload):
                self.payload = payload
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self, *args):
                return json.dumps(self.payload).encode("utf-8")

        def fake_urlopen(req, timeout=0):
            seen.append(req.full_url)
            if req.full_url.endswith("/models"):
                return FakeResponse({"data": [{"id": "m"}]})
            return FakeResponse(response)

        with patch.object(llm_module.urlrequest, "urlopen", fake_urlopen):
            checked = client.check()
            completed = client.complete("collect")
        self.assertTrue(checked["connected"])
        self.assertTrue(checked["configured_model_listed"])
        self.assertEqual(seen, ["http://127.0.0.1:8000/v1/models",
                                "http://127.0.0.1:8000/v1/chat/completions"])
        self.assertEqual(completed["response_model"], "m")

    def test_a08_failed_load_rolls_back_generation_charge_cache_and_card(self):
        e = WorldEngine.new_world(mode="formal")
        before = deepcopy(e.world)
        with patch.object(e, "load_card", side_effect=GameError("injected", "load failed")):
            with self.assertRaises(GameError) as raised:
                generate_and_load(e, goal=GOAL, mode="sim")
        self.assertEqual(raised.exception.code, "injected")
        for field in ("hosts", "cards", "llm_cache", "llm_generated", "units", "inventories"):
            self.assertEqual(e.world.get(field), before.get(field), field)

    def test_hidden_tick_view_removes_chinese_clock_prose_and_source_schedules(self):
        e = WorldEngine.new_world(mode="blank")
        e.advance_tick()
        e.world["title"] = "第 3 轮观察室"
        e.world.setdefault("events", []).append({
            "id": "audit-clock-note", "kind": "note", "public": True,
            "message": "第 3 轮到访，当前时点：3，轮次 3",
        })
        visible = player_view(e, "rival")
        self.assertIn("source_schedules", visible)
        hidden = player_view(e, "rival", hide_tick=True)
        self.assertNotIn("source_schedules", hidden)
        self.assertNotIn("created_at", hidden)
        self.assertFalse(any(ev.get("id") == "audit-clock-note" for ev in hidden["events"]))
        self.assertNotIn("第 3 轮", hidden["title"])
        self.assertIn("观察室", hidden["title"])

    def test_a10_local_write_is_bound_to_live_unit_seat_and_credentials(self):
        e = WorldEngine.new_world(mode="formal")
        unit = e.world["units"]["u.1"]
        e.register_cell_variable("audit.meter", default=0, lo=0, hi=10, owner="T1",
                                 writable_by="local_t1", actor="T4")
        var_id = e.world["vars"][-1]["id"]
        written = e.write_local_t1(unit["id"], var_id, unit["x"], unit["y"], 4, request_owner="owner")
        self.assertTrue(written["ok"])
        self.assertEqual(e._get_cell_var_by_name("audit.meter", unit["x"], unit["y"]), 4)
        before = deepcopy(e.world)
        for coords in ((unit["x"] + 1, unit["y"]), (unit["x"], unit["y"] + 1)):
            with self.assertRaises(GameError) as raised:
                e.write_local_t1(unit["id"], var_id, coords[0], coords[1], 5, request_owner="owner")
            self.assertEqual(raised.exception.code, "remote-write")
        self.assertEqual(e.world, before)
        with self.assertRaises(GameError) as raised:
            e.write_local_t1(unit["id"], var_id, unit["x"], unit["y"], 5, request_owner="rival")
        self.assertEqual(raised.exception.code, "ownership")
        unit = e.world["units"][unit["id"]]
        unit["alive"] = False
        before = deepcopy(e.world)
        with self.assertRaises(GameError) as raised:
            e.write_local_t1(unit["id"], var_id, unit["x"], unit["y"], 5, request_owner="owner")
        self.assertEqual(raised.exception.code, "inactive-unit")
        self.assertEqual(e.world, before)

    def test_a10_tick_is_readonly_and_normal_t4_defenses_still_block(self):
        e = WorldEngine.new_world(mode="formal")
        unit = e.world["units"]["u.1"]
        before = deepcopy(e.world)
        with self.assertRaises(GameError) as raised:
            e.write_local_t1(unit["id"], "var.tick", unit["x"], unit["y"], 7, request_owner="owner")
        self.assertEqual(raised.exception.code, "readonly-tick")
        self.assertEqual(e.world, before)
        body = next(v for v in e.world["vars"] if v["name"] == "t4.body_active")
        # In an ordinary formal game the T4 layer is still defended.
        unit = e.world["units"]["u.1"]
        old = f"{unit['x']},{unit['y']}"
        e.world["occ"].pop(old, None)
        unit["x"], unit["y"] = e.world["t4"]["x"], e.world["t4"]["y"]
        e.world["occ"][f"{unit['x']},{unit['y']}"] = unit["id"]
        before = deepcopy(e.world)
        with self.assertRaises(GameError) as raised:
            e.write_local_t1(unit["id"], body["id"], e.world["t4"]["x"], e.world["t4"]["y"], 2,
                             request_owner="owner")
        self.assertIn(raised.exception.code, ("t4-defense", "forbidden-field"))
        self.assertEqual(e.world, before)

    def test_a11_default_start_wallet_is_eight_everywhere(self):
        self.assertEqual(self.produce_default_for_test(), 8)
        with _scratch("ordiva-audit-default-") as tmp:
            svc = WorldService(tmp)
            try:
                svc.reset("blank")
                t3 = svc.engine.world["t3s"]["t3.alpha"]
                x, y = svc.engine._free_birth_cell(t3)
                receipt = svc.command("owner", {"action": "produce", "t3_id": "t3.alpha",
                                                "kind": "collector", "x": x, "y": y})
                self.assertTrue(receipt["ok"], receipt)
                self.assertEqual(svc.engine.world["units"][receipt["result"]["unit_id"]]["wallet"], 8)
                self.assertEqual(svc.engine.world["inventories"]["cell:2,4"]["credit"], 31)
            finally:
                svc.auto = False

    def produce_default_for_test(self) -> int:
        e = WorldEngine.new_world(mode="blank")
        t3 = e.world["t3s"]["t3.alpha"]
        x, y = e._free_birth_cell(t3)
        result = e.produce_and_load("t3.alpha", "collector", x, y)
        return e.world["units"][result["unit_id"]]["wallet"]


if __name__ == "__main__":
    unittest.main()
