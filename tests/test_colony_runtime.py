"""Behavioral tests for the separate Credit Colony simulation.

These tests exercise the public world boundary rather than advancing private
phase methods.  The monkeypatches inject a storage failure or an unavailable
birth tile to prove rollback; one failure-recovery test exhausts a Node as a
test fixture.
"""

from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import uuid

from tests import workspace_tmpdir
from ordiva.core.template import template_from_dict
from ordiva.sim import (
    RESOURCE_POSITIONS,
    RESOURCE_STOCKS,
    STATE_LABELS,
    ColonyRuntime,
    SimulationError,
    colony_template,
    create_colony,
    load_colony,
)


class ColonyRuntimeTests(unittest.TestCase):
    def make_colony(self, name="Test Colony"):
        return create_colony(name)

    @staticmethod
    def kind_events(colony, kind, limit=1000):
        return [event for event in colony.events(limit) if event["kind"] == kind]

    def assertEconomy(self, snapshot):
        economy = snapshot["economy"]
        controller = snapshot["controller"]
        self.assertEqual(economy["global_credit"], economy["issued_credit"] - economy["burned"])
        self.assertEqual(economy["burned"], economy["spawned_total"] * controller["spawn_cost"])
        self.assertEqual(controller["creep_count"], len(snapshot["creeps"]))
        self.assertEqual(snapshot["base"]["credit"] >= 0, True)
        self.assertEqual(controller["credit"] >= 0, True)
        for node in snapshot["resources"]:
            self.assertGreaterEqual(node["credit"], 0)
        for creep in snapshot["creeps"]:
            self.assertGreaterEqual(creep["inventory"], 0)
            self.assertLessEqual(creep["inventory"], creep["capacity"])
            self.assertIn(creep["state_label"], STATE_LABELS.values())
            self.assertTrue(0 <= creep["x"] < snapshot["map_width"])
            self.assertTrue(0 <= creep["y"] < snapshot["map_height"])

    # ------------------------------------------------------- templates/entities

    def test_template_materializes_real_named_entities_and_initial_accounts(self):
        template = colony_template()
        self.assertEqual(template.id, "credit-colony")
        self.assertEqual(template.root.type, "colony")
        self.assertEqual(template.root.controller, "controller")
        self.assertEqual(template.entity_types["colony"].rules["charge_spawn"].params, ())
        self.assertIn("harvest_once", template.entity_types["colony"].rules)
        self.assertEqual(template_from_dict(deepcopy(template.raw)).digest, template.digest)

        colony = self.make_colony()
        data = colony.data
        self.assertEqual(len(data.entities), 7)
        self.assertEqual(colony.name, "Test Colony")
        self.assertEqual(colony.tick, 0)
        self.assertEqual(colony.creeps, [])
        self.assertEqual(colony.controller.name, "controller:controller")
        self.assertEqual(colony.controller.type, "controller")
        self.assertEqual(colony.controller.parent_id, None)
        self.assertEqual(colony.controller.controller_id, None)
        self.assertEqual(colony.controller.vars, {"credit": 24, "creep_count": 0})
        self.assertEqual(colony.base.name, "colony_0/base")
        self.assertEqual(colony.base.controller_id, colony.controller.id)
        self.assertEqual(colony.base.parent_id, data.root_id)
        self.assertEqual(colony.base.vars["credit"], 0)
        self.assertEqual((colony.base.vars["x"], colony.base.vars["y"]), (8, 8))
        self.assertEqual([n.name for n in colony.resources], [
            "colony_0/node-1", "colony_0/node-2", "colony_0/node-3", "colony_0/node-4"
        ])
        self.assertEqual(
            [(n.vars["x"], n.vars["y"], n.vars["credit"]) for n in colony.resources],
            [(*position, stock) for position, stock in zip(RESOURCE_POSITIONS, RESOURCE_STOCKS)],
        )
        for node in colony.resources:
            self.assertEqual(node.controller_id, colony.controller.id)
            self.assertEqual(node.parent_id, data.root_id)
        self.assertEqual(len(set(data.entities)), len(data.entities))
        for identifier in data.entities:
            self.assertEqual(uuid.UUID(identifier).hex, identifier.replace("-", ""))

        snapshot = colony.snapshot()
        self.assertEqual(snapshot["economy"], {
            "global_credit": 126,
            "issued_credit": 126,
            "burned": 0,
            "spawned_total": 0,
            "harvested_total": 0,
            "delivered_total": 0,
        })
        self.assertEqual(snapshot["map_width"], 16)
        self.assertEqual(snapshot["map_height"], 16)
        self.assertEqual(sum(n["credit"] for n in snapshot["resources"]), 102)
        self.assertEconomy(snapshot)

    def test_spawn_information_is_detached_from_world_state(self):
        colony = self.make_colony()
        snapshot = colony.snapshot()
        snapshot["controller"]["credit"] = -100
        snapshot["resources"][0]["credit"] = 99999
        snapshot["creeps"].append({"name": "fake"})
        fresh = colony.snapshot()
        self.assertEqual(fresh["controller"]["credit"], 24)
        self.assertEqual(fresh["resources"][0]["credit"], 30)
        self.assertEqual(fresh["creeps"], [])
        colony.advance(1)
        events = colony.events()
        self.assertTrue(events)
        # Events carry nested lists for movement.  A dashboard may edit its
        # copy freely without corrupting the runtime's audit feed.
        events[0]["tick"] = 9999
        move = next(e for e in events if e["kind"] == "move")
        move["to_xy"][0] = -1
        self.assertEqual(next(e for e in colony.events() if e["kind"] == "move")["to_xy"][0] >= 0, True)
        self.assertNotEqual(colony.events()[0]["tick"], 9999)

    # ------------------------------------------------------ production/authority

    def test_first_tick_pays_for_a_unique_legal_creep_and_moves_it(self):
        colony = self.make_colony("First Tick")
        layout_ids = set(colony.data.entities)
        self.assertEqual(colony.tick, 0)
        self.assertEqual(colony.advance(1), 1)
        self.assertEqual(colony.tick, 1)
        self.assertEqual(len(colony.creeps), 1)
        creep = colony.creeps[0]
        self.assertNotIn(creep.id, layout_ids)
        self.assertEqual(str(uuid.UUID(creep.id)), creep.id)
        self.assertEqual(creep.name, "creep-001")
        self.assertEqual(creep.type, "creep")
        self.assertEqual(creep.controller_id, colony.controller.id)
        self.assertEqual(creep.parent_id, colony.data.root_id)
        self.assertEqual(creep.vars["inventory"], 0)
        self.assertEqual(creep.vars["capacity"], 6)
        self.assertEqual(creep.vars["creation_tick"], 0)
        self.assertIn(creep.vars["state"], (1,))
        self.assertNotEqual((creep.vars["x"], creep.vars["y"]), (8, 8))
        self.assertEqual(colony.controller.vars, {"credit": 16, "creep_count": 1})

        snapshot = colony.snapshot()
        self.assertEconomy(snapshot)
        self.assertEqual(snapshot["economy"]["burned"], 8)
        self.assertEqual(snapshot["economy"]["spawned_total"], 1)
        self.assertEqual(snapshot["economy"]["global_credit"], 118)
        self.assertEqual(snapshot["creeps"][0]["state_label"], "moving_to_resource")
        self.assertEqual(snapshot["creeps"][0]["current_task"]["kind"], "resource")
        events = colony.events()
        self.assertEqual([event["kind"] for event in events], ["move", "assign", "spawn"])
        spawn = next(event for event in events if event["kind"] == "spawn")
        self.assertEqual(spawn["tick"], 0)
        self.assertEqual(spawn["cost"], 8)
        self.assertEqual(spawn["entity_id"], creep.id)
        move = next(event for event in events if event["kind"] == "move")
        self.assertEqual(move["entity_id"], creep.id)
        self.assertEqual(move["from_xy"], [spawn["x"], spawn["y"]])
        self.assertEqual(move["to_xy"], [creep.vars["x"], creep.vars["y"]])
        self.assertEqual(sum(abs(a - b) for a, b in zip(move["from_xy"], move["to_xy"])), 1)

        # A successful host command uses the same guarded, paying operation.
        self.assertEqual(colony.request_spawn(colony.controller.id), True)
        self.assertEqual(colony.tick, 1)
        self.assertEqual(len(colony.creeps), 2)
        self.assertEqual(len({c.id for c in colony.creeps}), 2)
        self.assertEqual([c.name for c in colony.creeps], ["creep-001", "creep-002"])
        self.assertEqual(colony.controller.vars["credit"], 8)
        self.assertEqual(colony.events()[0]["kind"], "spawn")
        self.assertEqual(colony.events()[0]["entity_id"], colony.creeps[1].id)

    def test_only_the_controller_identity_can_command_a_birth(self):
        colony = self.make_colony()
        colony.advance(1)
        creep = colony.creeps[0]
        before = colony.data.to_dict()
        trace_length = len(colony.trace)
        events = colony.events()
        for actor in (creep.id, colony.base.id, colony.data.root_id, "missing-actor"):
            with self.subTest(actor=actor):
                with self.assertRaisesRegex(SimulationError, "authorization denied"):
                    colony.request_spawn(actor)
                self.assertEqual(colony.data.to_dict(), before)
                self.assertEqual(len(colony.trace), trace_length)
                self.assertEqual(colony.events(), events)
        self.assertEqual(colony.controller.vars["creep_count"], 1)

    def test_unaffordable_and_at_limit_births_leave_no_partial_state(self):
        colony = self.make_colony()
        colony.advance(3)
        # Three initial births spend the whole 24 Credit treasury.  Base has not
        # received a delivery yet, so a fourth request cannot be funded.
        self.assertEqual(colony.controller.vars["credit"], 0)
        self.assertEqual(colony.base.vars["credit"], 0)
        self.assertEqual(len(colony.creeps), 3)
        before = colony.data.to_dict()
        trace_length = len(colony.trace)
        events = colony.events()
        self.assertFalse(colony.request_spawn(colony.controller.id))
        self.assertEqual(colony.last_error, "condition was false")
        self.assertEqual(colony.data.to_dict(), before)
        self.assertEqual(len(colony.trace), trace_length)
        self.assertEqual(colony.events(), events)
        self.assertEqual(len(colony.creeps), 3)

        # Once a delivery funds a fourth birth the quota of four is reached;
        # further requests are refused before any Base→Controller transfer.
        for _ in range(100):
            if len(colony.creeps) == 4:
                break
            colony.advance(1)
        self.assertEqual(len(colony.creeps), 4)
        self.assertEqual(colony.controller.vars["creep_count"], 4)
        before = colony.data.to_dict()
        trace_length = len(colony.trace)
        events = colony.events()
        self.assertFalse(colony.request_spawn(colony.controller.id))
        self.assertEqual(colony.last_error, "creep limit reached")
        self.assertEqual(colony.data.to_dict(), before)
        self.assertEqual(len(colony.trace), trace_length)
        self.assertEqual(colony.events(), events)
        self.assertEconomy(colony.snapshot())

    def test_failure_after_payment_rolls_back_money_count_trace_and_entity_insertion(self):
        colony = self.make_colony()
        before = colony.data.to_dict()
        with patch.object(colony, "_create_creep", side_effect=RuntimeError("injected storage failure")):
            with self.assertRaisesRegex(SimulationError, "rolled back.*injected storage failure"):
                colony.request_spawn(colony.controller.id)
        self.assertEqual(colony.data.to_dict(), before)
        self.assertEqual(colony.tick, 0)
        self.assertEqual(colony.creeps, [])
        self.assertEqual(colony.controller.vars, {"credit": 24, "creep_count": 0})
        self.assertEqual(colony.trace, [])
        self.assertEqual(colony.events(), [])
        self.assertIsNone(colony.last_error)
        # The rolled-back ordinal/id can be used by a real birth without a
        # collision or a ghost duplicate.
        self.assertTrue(colony.request_spawn(colony.controller.id))
        self.assertEqual([c.name for c in colony.creeps], ["creep-001"])
        self.assertEqual(len(colony.data.entities), 8)
        self.assertEqual(colony.snapshot()["economy"]["spawned_total"], 1)

    def test_an_injected_failure_during_a_tick_restores_the_whole_previous_tick(self):
        colony = self.make_colony()
        colony.advance(2)
        before = colony.data.to_dict()
        trace_length = len(colony.trace)
        events = colony.events()
        with patch.object(colony, "_phase_work", side_effect=RuntimeError("injected work failure")):
            with self.assertRaisesRegex(SimulationError, r"Tick 2 failed and was rolled back"):
                colony.advance(1)
        self.assertEqual(colony.tick, 2)
        self.assertEqual(colony.data.to_dict(), before)
        self.assertEqual(len(colony.trace), trace_length)
        self.assertEqual(colony.events(), events)
        self.assertIsNone(colony.last_error)
        self.assertEqual(colony.advance(1), 3)
        self.assertEqual(len(colony.creeps), 3)
        self.assertEqual(colony.controller.vars["credit"], 0)

    def test_a_refill_rolled_back_with_its_spawn_leaves_no_ghost_funding_event(self):
        colony = self.make_colony("Funding Rollback")
        colony.advance(24)
        self.assertEqual(colony.base.vars["credit"], 12)
        self.assertEqual(colony.controller.vars["credit"], 0)
        self.assertEqual(colony.controller.vars["creep_count"], 3)
        events_before = colony.events(1000)

        # The treasury refill succeeds first, then the birth cannot find a
        # tile.  The money must return to Base and the funding event must not
        # appear in the committed Tick's feed.
        with patch.object(colony, "_free_birth_position", return_value=None):
            self.assertEqual(colony.advance(1), 25)

        self.assertEqual(colony.controller.vars["credit"], 0)
        self.assertEqual(colony.controller.vars["creep_count"], 3)
        self.assertGreaterEqual(colony.base.vars["credit"], 12)
        self.assertEqual([creep.name for creep in colony.creeps], ["creep-001", "creep-002", "creep-003"])
        new_events = colony.events(1000)[: len(colony.events(1000)) - len(events_before)]
        self.assertNotIn("funding", [event["kind"] for event in new_events])
        self.assertNotIn("spawn", [event["kind"] for event in new_events])
        self.assertFalse(any("funded Controller treasury" in str(entry) for entry in colony.trace))
        self.assertIn("deliver", [event["kind"] for event in new_events])
        self.assertEconomy(colony.snapshot())

    # ---------------------------------------------- harvest/transport/delivery

    def test_real_transfers_match_each_harvest_and_delivery_event(self):
        colony = self.make_colony("Accounting")
        total_harvested = 0
        total_delivered = 0
        for _ in range(100):
            before = colony.snapshot()
            colony.advance(1)
            after = colony.snapshot()
            tick = colony.tick - 1
            events = [event for event in colony.events(100) if event["tick"] == tick]
            harvested_by_node = {}
            for event in events:
                if event["kind"] == "move":
                    creep = next(c for c in after["creeps"] if c["id"] == event["entity_id"])
                    old = next((c for c in before["creeps"] if c["id"] == event["entity_id"]), None)
                    if old is None:
                        # A birth and its first step can share this Tick.  The
                        # move still starts at the position published by spawn.
                        born = next(e for e in events if e["kind"] == "spawn" and e["entity_id"] == creep["id"])
                        self.assertEqual([born["x"], born["y"]], event["from_xy"])
                        self.assertEqual(creep["creation_tick"], tick)
                    else:
                        self.assertEqual(event["from_xy"], [old["x"], old["y"]])
                    self.assertEqual(event["to_xy"], [creep["x"], creep["y"]])
                    self.assertEqual(
                        abs(event["to_xy"][0] - event["from_xy"][0])
                        + abs(event["to_xy"][1] - event["from_xy"][1]),
                        1,
                    )
                elif event["kind"] == "harvest":
                    node_before = next(n for n in before["resources"] if n["id"] == event["node_id"])
                    node_after = next(n for n in after["resources"] if n["id"] == event["node_id"])
                    creep_before = next(c for c in before["creeps"] if c["id"] == event["entity_id"])
                    creep_after = next(c for c in after["creeps"] if c["id"] == event["entity_id"])
                    self.assertEqual(creep_after["inventory"] - creep_before["inventory"], event["amount"])
                    self.assertEqual(creep_after["inventory"], event["inventory"])
                    self.assertEqual(event["amount"], 1)
                    self.assertGreater(event["amount"], 0)
                    harvested_by_node[event["node_id"]] = (
                        harvested_by_node.get(event["node_id"], 0) + event["amount"]
                    )
                    total_harvested += event["amount"]
                elif event["kind"] == "deliver":
                    creep_before = next(c for c in before["creeps"] if c["id"] == event["entity_id"])
                    creep_after = next(c for c in after["creeps"] if c["id"] == event["entity_id"])
                    self.assertEqual(event["amount"], creep_before["inventory"])
                    self.assertEqual(creep_after["inventory"], 0)
                    self.assertEqual(creep_after["state_label"], "idle")
                    self.assertGreater(event["amount"], 0)
                    total_delivered += event["amount"]
            # Several Creeps can harvest the same Node during one Tick.  The
            # event amounts must add up to that Node's balance delta.
            for node_id, amount in harvested_by_node.items():
                node_before = next(n for n in before["resources"] if n["id"] == node_id)
                node_after = next(n for n in after["resources"] if n["id"] == node_id)
                self.assertEqual(node_before["credit"] - node_after["credit"], amount)
                harvest_events = [e for e in events if e["kind"] == "harvest" and e["node_id"] == node_id]
                self.assertEqual(len(harvest_events), amount)
                # Newest first: each successive record exposes the balance
                # left by one more harvest.
                self.assertEqual(
                    [e["node_credit"] for e in harvest_events],
                    list(range(node_after["credit"], node_before["credit"])),
                )
            # Credit never appears or disappears silently: a successful birth
            # burns exactly spawn_cost; harvest/delivery only move it.
            burned_delta = after["economy"]["burned"] - before["economy"]["burned"]
            self.assertEqual(
                before["economy"]["global_credit"] - after["economy"]["global_credit"],
                burned_delta,
            )
            self.assertEqual(
                after["economy"]["harvested_total"] - before["economy"]["harvested_total"],
                sum(e["amount"] for e in events if e["kind"] == "harvest"),
            )
            self.assertEqual(
                after["economy"]["delivered_total"] - before["economy"]["delivered_total"],
                sum(e["amount"] for e in events if e["kind"] == "deliver"),
            )
            # Controller refill happens earlier in the same Tick and therefore
            # changes the Base balance too.  Reconstruct that Base→Controller
            # transfer from the Controller's balance and the burned spawn cost.
            delivered_this_tick = sum(e["amount"] for e in events if e["kind"] == "deliver")
            refilled_this_tick = (
                after["controller"]["credit"] - before["controller"]["credit"] + burned_delta
            )
            self.assertEqual(
                after["base"]["credit"],
                before["base"]["credit"] + delivered_this_tick - refilled_this_tick,
            )
            # Delivery is the last Base write in a Tick.  Events are newest
            # first, so unwind each amount to recover the earlier balances.
            expected_credit = after["base"]["credit"]
            for event in (e for e in events if e["kind"] == "deliver"):
                self.assertEqual(event["base_credit"], expected_credit)
                expected_credit -= event["amount"]
            self.assertEqual(expected_credit, before["base"]["credit"] - refilled_this_tick)
            self.assertEconomy(after)
        final = colony.snapshot()
        self.assertGreater(total_delivered, 0)
        self.assertEqual(final["economy"]["harvested_total"], total_harvested)
        self.assertEqual(final["economy"]["delivered_total"], total_delivered)
        self.assertEqual(total_harvested, sum(RESOURCE_STOCKS) - sum(n["credit"] for n in final["resources"]))

    def test_creep_completes_multiple_rounds_and_logs_the_lifecycle_in_order(self):
        colony = self.make_colony("Round Trips")
        spawn = None
        lifecycle = []
        states_seen = set()
        for _ in range(150):
            colony.advance(1)
            for creep in colony.creeps:
                if creep.name == "creep-001":
                    states_seen.add(STATE_LABELS[creep.vars["state"]])
            events = [event for event in colony.events(100) if event["tick"] == colony.tick - 1]
            for event in reversed(events):
                if event.get("entity_id") != colony.creeps[0].id:
                    continue
                if spawn is None and event["kind"] == "spawn":
                    spawn = event
                if event["kind"] in {"harvest", "return", "arrive", "deliver"}:
                    lifecycle.append(event["kind"])
            if lifecycle.count("deliver") >= 2:
                break
        self.assertIsNotNone(spawn)
        self.assertLessEqual(colony.tick, 60)
        self.assertEqual(lifecycle.count("harvest") >= 12, True)
        self.assertEqual(lifecycle.count("deliver"), 2)
        self.assertEqual(lifecycle.count("return"), 2)
        self.assertEqual(lifecycle.count("arrive"), 2)
        for round_number in range(2):
            begin = round_number * len(lifecycle) // 2
            chunk = lifecycle[begin:begin + len(lifecycle) // 2]
            self.assertEqual(chunk[0], "harvest")
            self.assertEqual(chunk[-1], "deliver")
            self.assertEqual(chunk.count("harvest"), 6)
            self.assertEqual(chunk.count("return"), 1)
            self.assertEqual(chunk.count("arrive"), 1)
            self.assertLess(chunk.index("return"), chunk.index("arrive"))
            self.assertLess(chunk.index("arrive"), chunk.index("deliver"))
        self.assertTrue({"moving_to_resource", "harvesting", "returning", "idle"} <= states_seen)
        self.assertEqual(len(colony.creeps), 4)
        snapshot = colony.snapshot()
        self.assertEqual(snapshot["economy"]["spawned_total"], 4)
        self.assertEqual(snapshot["economy"]["burned"], 32)
        self.assertEconomy(snapshot)
        # Events are newest first and retained independently of the persisted
        # state (the state reload below carries no in-memory event history).
        ticks = [event["tick"] for event in colony.events(1000)]
        self.assertEqual(ticks, sorted(ticks, reverse=True))
        self.assertLess(spawn["tick"], 1)

    def test_depleted_node_blocks_then_controller_reassigns_creep(self):
        colony = self.make_colony()
        colony.advance(1)
        creep = colony.creeps[0]
        creep_id = creep.id
        target = next(n for n in colony.resources if n.vars["ordinal"] == creep.vars["target_node"])
        # Simulate the Node having been exhausted while the Creep was already
        # in transit.  This is test setup only; the runtime discovers it via
        # the ordinary arrival rules.
        target.vars["credit"] = 0
        for _ in range(40):
            colony.advance(1)
            if any(e["entity_id"] == creep_id for e in self.kind_events(colony, "blocked")):
                break
        # Each committed Tick is reloaded into fresh domain objects, exactly
        # like a caller inspecting a world after advance(); refresh the view.
        creep = next(c for c in colony.creeps if c.id == creep_id)
        self.assertEqual(creep.vars["state"], 5)
        blocked = [e for e in colony.events(1000) if e["kind"] == "blocked"]
        self.assertEqual(len(blocked), 1)
        self.assertIn("exhausted", blocked[0]["text"])
        self.assertEqual(blocked[0]["entity_id"], creep.id)
        self.assertEqual(creep.vars["target_node"], 0)
        previous_tick = colony.tick
        colony.advance(1)
        creep = next(c for c in colony.creeps if c.id == creep_id)
        self.assertEqual(colony.tick, previous_tick + 1)
        self.assertEqual(creep.vars["state"], 1)
        self.assertNotEqual(creep.vars["target_node"], target.vars["ordinal"])

    def test_finite_nodes_run_out_and_workers_return_to_idle_without_inventing_credit(self):
        colony = self.make_colony("Finite")
        for _ in range(400):
            colony.advance(1)
        snapshot = colony.snapshot()
        self.assertEqual(sum(node["credit"] for node in snapshot["resources"]), 0)
        self.assertEqual(snapshot["controller"]["creep_count"], 4)
        self.assertEqual(len(snapshot["creeps"]), 4)
        for creep in snapshot["creeps"]:
            self.assertEqual(creep["inventory"], 0)
            self.assertEqual(creep["state_label"], "idle")
        self.assertEqual(snapshot["economy"]["burned"], 32)
        self.assertEqual(snapshot["economy"]["spawned_total"], 4)
        self.assertEqual(snapshot["economy"]["harvested_total"], 102)
        self.assertEqual(snapshot["economy"]["delivered_total"], 102)
        self.assertEqual(snapshot["economy"]["global_credit"], 94)
        self.assertEqual(snapshot["base"]["credit"] + snapshot["controller"]["credit"], 94)
        self.assertEconomy(snapshot)
        idle_tick = colony.tick
        colony.advance(3)
        self.assertEqual(colony.tick, idle_tick + 3)
        self.assertEqual(colony.snapshot(), {**snapshot, "tick": idle_tick + 3})

    # --------------------------------------------------------- clock/determinism

    def test_batch_advance_equals_individual_ticks_for_independent_runs(self):
        first = self.make_colony("Deterministic")
        second = self.make_colony("Deterministic")
        self.assertEqual(first.data.to_dict(), second.data.to_dict())
        self.assertEqual(first.advance(20), 20)
        for _ in range(20):
            self.assertEqual(second.advance(1), second.tick)
        self.assertEqual(first.tick, second.tick)
        self.assertEqual(first.data.to_dict(), second.data.to_dict())
        self.assertEqual(first.snapshot(), second.snapshot())
        self.assertEqual(first.events(1000), second.events(1000))
        self.assertEqual(first.trace, second.trace)
        self.assertEqual(len({c.id for c in first.creeps}), len(first.creeps))

    def test_invalid_tick_counts_change_nothing(self):
        colony = self.make_colony()
        colony.advance(1)
        before = colony.data.to_dict()
        events = colony.events()
        for count in (0, -1, True, False, 1.5, "1", None):
            with self.subTest(count=count):
                with self.assertRaisesRegex(SimulationError, "positive integer"):
                    colony.advance(count)
                self.assertEqual(colony.tick, 1)
                self.assertEqual(colony.data.to_dict(), before)
                self.assertEqual(colony.events(), events)

    # -------------------------------------------------------------- persistence

    def test_save_reload_preserves_uuid_state_accounts_and_continues_identically(self):
        colony = self.make_colony("Saved Colony")
        for _ in range(24):
            colony.advance(1)
        self.assertGreaterEqual(len(colony.creeps), 2)
        self.assertGreater(colony.snapshot()["base"]["credit"], 0)
        self.assertGreater(colony.snapshot()["economy"]["harvested_total"], 0)
        moving = [c for c in colony.creeps if c.vars["state"] in (1, 2, 3)]
        self.assertTrue(moving, "snapshot should contain an in-progress task")
        saved_state = colony.data.to_dict()
        saved_snapshot = colony.snapshot()
        with workspace_tmpdir() as folder:
            path = folder / "saved-colony.data.json"
            colony.save(path)
            self.assertEqual([item.name for item in folder.iterdir()], [path.name])
            raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(raw, saved_state)
            restored = load_colony(path)
            self.assertIsInstance(restored, ColonyRuntime)
            self.assertEqual(restored.tick, colony.tick)
            self.assertEqual(restored.name, colony.name)
            self.assertEqual(restored.data.to_dict(), saved_state)
            self.assertEqual(restored.snapshot(), saved_snapshot)
            self.assertEqual(restored.events(), [])
            for original, loaded in zip(colony.creeps, restored.creeps, strict=True):
                self.assertEqual(json.dumps(original.to_dict(), sort_keys=True), json.dumps(loaded.to_dict(), sort_keys=True))
                self.assertEqual((loaded.id, loaded.name), (original.id, original.name))
                self.assertEqual(loaded.vars, original.vars)
            # The restored runtime and the uninterrupted original see exactly
            # the same future, with no re-issued ordinals or duplicate UUIDs.
            colony.advance(30)
            restored.advance(30)
            self.assertEqual(restored.data.to_dict(), colony.data.to_dict())
            self.assertEqual(restored.snapshot(), colony.snapshot())
            future_original = [
                event for event in colony.events(1000) if event["tick"] >= 24
            ]
            self.assertEqual(restored.events(1000), future_original)
            self.assertEqual(len({c.id for c in restored.creeps}), len(restored.creeps))
            self.assertEqual(restored.snapshot()["economy"]["spawned_total"], 4)

            again = folder / "again.data.json"
            restored.save(again)
            third = load_colony(again)
            self.assertEqual(third.data.to_dict(), restored.data.to_dict())
            self.assertEqual(third.snapshot(), restored.snapshot())

    def test_invalid_save_is_reported_as_simulation_error(self):
        with workspace_tmpdir() as folder:
            path = folder / "missing.data.json"
            with self.assertRaisesRegex(SimulationError, "could not load colony"):
                load_colony(path)
            path.write_text("{broken", encoding="utf-8")
            with self.assertRaisesRegex(SimulationError, "could not load colony"):
                load_colony(path)
            valid = self.make_colony()
            valid.advance(1)
            valid.save(path)
            raw = json.loads(path.read_text(encoding="utf-8"))
            creep = next(e for e in raw["entities"] if e["type"] == "creep")
            creep["controller_id"] = raw["root_id"]
            path.write_text(json.dumps(raw), encoding="utf-8")
            with self.assertRaisesRegex(SimulationError, "not controlled by a controller"):
                load_colony(path)


if __name__ == "__main__":
    unittest.main()
