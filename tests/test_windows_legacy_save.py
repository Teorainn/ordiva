"""Windows acceptance regressions for pre-epoch Ordiva tutorial saves."""

from __future__ import annotations

import json
import shutil
import unittest
import uuid
from copy import deepcopy
from pathlib import Path

from ordiva.game.engine import GameError, WorldEngine
from ordiva.game.service import WorldService


_SCRATCH_ROOT = Path(__file__).resolve().parents[1] / ".test-tmp-audit"


class LegacyWindowsTutorialTests(unittest.TestCase):
    def setUp(self):
        self.root = _SCRATCH_ROOT / f"legacy-win-{uuid.uuid4().hex[:8]}"
        self.root.mkdir(parents=True)
        self.path = self.root / "current.json"

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def legacy_world(self) -> dict:
        """Shape produced by a pre-world_epoch tutorial on disk."""
        world = WorldEngine.new_world(mode="tutorial").to_dict()
        # These are the exact orphan records from the reported Windows save:
        # the rival room is gone, but its two stock buckets and two obstacle
        # overrides survived the old tutorial construction path.
        world["inventories"]["cell:12,2"] = {"credit": 200}
        world["inventories"]["cell:13,4"] = {"credit": 100}
        world["var_values"]["var.obstacle.durability"].update({"10,5": 42, "9,3": 42})
        world.pop("world_epoch")
        world.pop("cache_epoch")
        world.pop("command_receipts")
        return world

    def write_world(self, world: dict) -> None:
        self.path.write_text(json.dumps(world, ensure_ascii=False), encoding="utf-8")

    def test_load_prunes_only_unreachable_old_tutorial_records_and_roundtrips(self):
        before = self.legacy_world()
        self.write_world(before)
        loaded = WorldEngine.load_world(self.path)

        self.assertEqual(sorted(loaded.world["inventories"]), ["cell:2,2", "cell:2,4"])
        self.assertEqual(
            sorted(loaded.world["var_values"]["var.obstacle.durability"]),
            ["4,3", "4,4", "5,5"],
        )
        for key in ("cell:2,2", "cell:2,4"):
            self.assertEqual(loaded.world["inventories"][key], before["inventories"][key])
        for key in ("4,3", "4,4", "5,5"):
            self.assertEqual(
                loaded.world["var_values"]["var.obstacle.durability"][key],
                before["var_values"]["var.obstacle.durability"][key],
            )
        for key in ("hosts", "rooms", "units", "t3s", "sources", "cards", "card_versions"):
            self.assertEqual(loaded.world[key], before[key])

        self.assertEqual(loaded.world["world_epoch"], 2)
        self.assertEqual(loaded.world["cache_epoch"], 2)
        self.assertEqual(
            loaded.load_migrations,
            [{
                "inventory_cells": ["cell:12,2", "cell:13,4"],
                "var_cells": {"var.obstacle.durability": ["10,5", "9,3"]},
            }],
        )
        event = loaded.world["events"][-1]
        self.assertEqual(event["kind"], "legacy-tutorial-cleanup")
        self.assertEqual(event["origin"], "legacy-tutorial-cleanup")
        self.assertEqual(event["removed_inventories"], ["cell:12,2", "cell:13,4"])
        self.assertEqual(event["removed_var_cells"],
                         {"var.obstacle.durability": ["10,5", "9,3"]})

        loaded.save()
        again = WorldEngine.load_world(self.path)
        self.assertEqual(again.world, loaded.world)
        self.assertFalse(again.load_migrations)
        self.assertEqual(
            sum(event["kind"] == "legacy-tutorial-cleanup" for event in again.world["events"]),
            1,
        )
        self.assertEqual(again.world["world_epoch"], 2)

    def test_windows_service_startup_repairs_once_and_keeps_original_backup(self):
        original = self.legacy_world()
        self.write_world(original)
        svc = WorldService(self.root)
        try:
            self.assertEqual(svc.engine.tick, 0)
            self.assertEqual(sorted(svc.engine.world["inventories"]), ["cell:2,2", "cell:2,4"])
            self.assertEqual(svc.world_epoch, 2)
            self.assertEqual(len(svc.engine.load_migrations), 1)
        finally:
            svc.auto = False

        on_disk = WorldEngine.load_world(self.path)
        self.assertFalse(on_disk.load_migrations)
        backups = list((self.root / "archives").glob("before-legacy-tutorial-cleanup-*.json"))
        self.assertEqual(len(backups), 1)
        backup = json.loads(backups[0].read_text(encoding="utf-8"))
        self.assertNotIn("world_epoch", backup)
        self.assertIn("cell:12,2", backup["inventories"])

    def test_current_tutorial_and_legacy_formal_out_of_room_stock_still_fail_closed(self):
        current = WorldEngine.new_world(mode="tutorial").to_dict()
        current["inventories"]["cell:99,99"] = {"credit": 1}
        self.write_world(current)
        with self.assertRaises(GameError) as raised:
            WorldEngine.load_world(self.path)
        self.assertEqual(raised.exception.code, "corrupt-save")
        self.assertIn("未定义房间", raised.exception.message)

        legacy_formal = WorldEngine.new_world(mode="formal").to_dict()
        legacy_formal.pop("world_epoch")
        legacy_formal["inventories"]["cell:99,99"] = {"credit": 1}
        self.write_world(legacy_formal)
        with self.assertRaises(GameError) as raised:
            WorldEngine.load_world(self.path)
        self.assertEqual(raised.exception.code, "corrupt-save")
        self.assertIn("未定义房间", raised.exception.message)

    def test_legacy_tutorial_cleanup_does_not_mask_other_corruption(self):
        world = self.legacy_world()
        world["inventories"]["cell:2,2"]["credit"] = -1
        self.write_world(world)
        with self.assertRaises(GameError) as raised:
            WorldEngine.load_world(self.path)
        self.assertEqual(raised.exception.code, "corrupt-save")
        self.assertIn("cell:2,2", raised.exception.message)

    def test_clean_pre_epoch_tutorial_gets_defaults_without_a_cleanup_event(self):
        world = WorldEngine.new_world(mode="tutorial").to_dict()
        world.pop("world_epoch")
        self.write_world(world)
        loaded = WorldEngine.load_world(self.path)
        self.assertEqual(loaded.world["world_epoch"], 1)
        self.assertFalse(loaded.load_migrations)
        self.assertNotIn("legacy-tutorial-cleanup",
                         [event["kind"] for event in loaded.world["events"]])


if __name__ == "__main__":
    unittest.main()
