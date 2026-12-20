import copy
import itertools
import json
from pathlib import Path
import unittest
import uuid

from tests import workspace_tmpdir
from ordiva.core.errors import RuleCallError, WorldDataError
from ordiva.core.template import load_template_file, template_from_dict
from ordiva.core.world import (
    WorldData,
    WorldRuntime,
    initialize_world,
    load_runtime,
    load_world_data,
    save_world_data,
)


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "tests" / "fixtures"


class WorldRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = json.loads((EXAMPLES / "defense.template.json").read_text(encoding="utf-8"))
        cls.template = template_from_dict(copy.deepcopy(cls.raw))

    def make_runtime(self, raw=None):
        template = self.template if raw is None else template_from_dict(raw)
        counter = itertools.count()
        data = initialize_world(
            template,
            name="unit-test world",
            id_factory=lambda: f"e{next(counter):03d}",
        )
        return WorldRuntime(template, data)

    @staticmethod
    def child(runtime, short="t3_0"):
        return next(e for e in runtime.data.entities.values() if e.name == f"test_env/{short}")

    @staticmethod
    def lattice_cell(runtime, index=0):
        parent = WorldRuntimeTests.child(runtime)
        return next(
            e for e in runtime.data.entities.values()
            if e.parent_id == parent.id and e.name.endswith(f"/t3v_{index}")
        )

    def setUp(self):
        self.runtime = self.make_runtime()
        self.leaf = self.lattice_cell(self.runtime)
        self.root_id = self.runtime.data.root_id

    def enable_and_fund(self, amount=100):
        self.assertTrue(self.runtime.invoke("set_negentropy", params={"value": True}))
        self.assertTrue(self.runtime.invoke("set_credit", params={"x": amount}))
        self.assertEqual(self.runtime.root.vars["credit"], amount)

    # --------------------------------------------------------------- materialize

    def test_template_materializes_into_distinct_entities_and_real_bindings(self):
        runtime = self.runtime
        data = runtime.data
        self.assertEqual(data.template_id, self.template.id)
        self.assertEqual(data.template_digest, self.template.digest)
        self.assertEqual(data.tick, 0)
        self.assertEqual(len(data.entities), 268)
        self.assertEqual(len(set(data.entities)), 268)
        self.assertEqual(len({entity.name for entity in data.entities.values()}), 268)
        counts = {}
        for entity in data.entities.values():
            counts[entity.type] = counts.get(entity.type, 0) + 1
        self.assertEqual(counts, {"t4v": 1, "t4": 1, "t3": 1, "t3v": 265})

        root = runtime.root
        self.assertEqual(root.id, data.root_id)
        self.assertEqual((root.name, root.type, root.parent_id), ("test_env", "t4v", None))
        self.assertEqual(root.vars, {"negentropy": False, "credit": 0})
        controller4 = data.entities[root.controller_id]
        self.assertEqual((controller4.name, controller4.type, controller4.parent_id), ("controller:t4", "t4", None))
        self.assertEqual(controller4.controller_id, None)

        top_children = [e for e in data.entities.values() if e.parent_id == root.id]
        self.assertEqual(len(top_children), 9)
        first = self.child(runtime)
        self.assertEqual(first.controller_id, next(e.id for e in data.entities.values() if e.name == "controller:t3"))
        self.assertEqual(data.entities[first.controller_id].type, "t3")
        for index in range(1, 9):
            sibling = self.child(runtime, f"t3_{index}")
            self.assertIsNone(sibling.controller_id)
            self.assertEqual(sibling.vars, {"credit": 0})

        cells = [e for e in data.entities.values() if e.parent_id == first.id]
        self.assertEqual(len(cells), 256)
        self.assertEqual(cells[0].name, "test_env/t3_0/t3v_0")
        self.assertEqual(cells[-1].name, "test_env/t3_0/t3v_255")
        self.assertTrue(all(e.type == "t3v" and e.parent_id == first.id for e in cells))
        self.assertTrue(all(e.controller_id is None for e in cells))
        self.assertTrue(all(e.vars == {"credit": 0} for e in cells))
        # The template is immutable input data: no ids or initialized values leaked into it.
        self.assertEqual(self.template.raw, self.raw)

    def test_shipped_data_is_a_real_initialized_world_with_uuid_entities(self):
        template = load_template_file(EXAMPLES / "defense.template.json")
        data = load_world_data(EXAMPLES / "defense.data.json")
        runtime = WorldRuntime(template, data)
        self.assertEqual(len(data.entities), 268)
        for entity_id in data.entities:
            self.assertEqual(uuid.UUID(entity_id).hex, entity_id.replace("-", ""))
        self.assertEqual(data.tick, 0)
        self.assertEqual(data.template_digest, template.digest)
        self.assertEqual(runtime.root.name, "test_env")
        self.assertEqual(runtime.root.vars, {"negentropy": False, "credit": 0})
        self.assertTrue(all(entity.vars in ({"credit": 0}, {"negentropy": False, "credit": 0}, {}) for entity in data.entities.values()))
        self.assertEqual(runtime.entity_type(runtime.entity(runtime.root.controller_id)).tier, 4)
        first = self.child(runtime)
        self.assertEqual(runtime.entity_type(runtime.entity(first.controller_id)).tier, 3)
        self.assertEqual(len([e for e in data.entities.values() if e.parent_id == first.id]), 256)

    def test_initialize_world_rejects_bad_name_or_duplicate_id_factory(self):
        with self.assertRaises(WorldDataError):
            initialize_world(self.template, name="  ")
        with self.assertRaisesRegex(WorldDataError, "duplicate id"):
            initialize_world(self.template, name="dup", id_factory=lambda: "same")

    # --------------------------------------------------------------- persistence

    def test_persistence_round_trip_preserves_ids_bindings_values_and_tick(self):
        runtime = self.runtime
        self.enable_and_fund(100)
        self.assertTrue(runtime.invoke(
            "transfer_credit",
            params={"x": 20},
            scopes={"source": self.root_id, "target": self.leaf.id},
            caller_tier=1,
        ))
        runtime.advance(3)
        self.assertEqual(runtime.root.vars["credit"], 80)
        self.assertEqual(self.leaf.vars["credit"], 20)
        expected = runtime.data.to_dict()
        with workspace_tmpdir() as folder:
            path = folder / "world.data.json"
            save_world_data(path, runtime.data)
            self.assertEqual([item.name for item in folder.iterdir()], [path.name])
            loaded = load_runtime(EXAMPLES / "defense.template.json", path)
            self.assertEqual(loaded.data.to_dict(), expected)
            self.assertEqual(loaded.data.tick, 3)
            self.assertEqual(loaded.root.id, self.root_id)
            self.assertEqual(loaded.root.controller_id, runtime.root.controller_id)
            self.assertEqual(loaded.data.entities[self.leaf.id].vars, {"credit": 20})
            self.assertFalse((folder / "template.json").exists())
            # Saving the reloaded state produces the same JSON; loading never mutates files.
            path.write_text(loaded.data.to_json(), encoding="utf-8")
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), expected)

    def test_rejected_call_does_not_change_state_or_trace_and_callers_can_skip_save(self):
        runtime = self.runtime
        self.enable_and_fund(100)
        before = runtime.data.to_dict()
        runtime.trace.clear()
        self.assertFalse(runtime.invoke("add_credit", params={"x": 900}))
        self.assertIn("false", runtime.last_error)
        self.assertEqual(runtime.data.to_dict(), before)
        self.assertEqual(runtime.trace, [])

    def test_data_from_another_template_revision_is_rejected(self):
        changed = copy.deepcopy(self.raw)
        changed["description"] += " changed after initialization"
        with self.assertRaisesRegex(WorldDataError, "different revision"):
            WorldRuntime(template_from_dict(changed), self.runtime.data)

    def test_malformed_or_inconsistent_data_is_rejected_at_binding(self):
        def raw():
            return copy.deepcopy(base)

        base = self.runtime.data.to_dict()
        cases = {}
        item = raw()
        item["version"] = 99
        cases["bad version"] = item
        item = raw()
        item["entities"].append(copy.deepcopy(item["entities"][0]))
        cases["duplicate id"] = item
        item = raw()
        item["root_id"] = "missing"
        cases["root missing"] = item
        item = raw()
        next(e for e in item["entities"] if e["id"] == item["root_id"])["vars"].pop("credit")
        cases["missing variable"] = item
        item = raw()
        next(e for e in item["entities"] if e["id"] == item["root_id"])["vars"]["extra"] = 1
        cases["extra variable"] = item
        item = raw()
        next(e for e in item["entities"] if e["id"] == item["root_id"])["vars"]["credit"] = True
        cases["wrong variable type"] = item
        item = raw()
        next(e for e in item["entities"] if e["id"] == item["root_id"])["vars"]["credit"] = 1000
        cases["out of bounds"] = item
        item = raw()
        next(e for e in item["entities"] if e["id"] in {self.leaf.id})["controller_id"] = "missing"
        cases["missing controller"] = item
        item = raw()
        next(e for e in item["entities"] if e["id"] == self.leaf.id)["parent_id"] = "missing"
        cases["missing parent"] = item
        item = raw()
        next(e for e in item["entities"] if e["id"] == self.root_id)["controller_id"] = self.root_id
        cases["self controlled"] = item
        for label, payload in cases.items():
            with self.subTest(label=label):
                with self.assertRaises(WorldDataError):
                    WorldRuntime(self.template, WorldData.from_dict(payload))
        for payload in ([], {"format": "x"}, {**base, "extra": 1}):
            with self.subTest(payload=type(payload).__name__):
                with self.assertRaises(WorldDataError):
                    WorldData.from_dict(payload)

    def test_binding_checks_layout_identity_tree_and_controller_type(self):
        base = self.runtime.data.to_dict()
        controller_name = "controller:t4"

        def entity(payload, name):
            return next(e for e in payload["entities"] if e["name"] == name)

        def changed(label, mutate, message):
            payload = copy.deepcopy(base)
            mutate(payload)
            with self.subTest(label=label):
                with self.assertRaisesRegex(WorldDataError, message):
                    WorldRuntime(self.template, WorldData.from_dict(payload))

        changed(
            "controller entity is itself controlled",
            lambda p: entity(p, controller_name).update(controller_id=self.root_id),
            "wrong controller",
        )
        changed(
            "controller_id points at a non-controller type",
            lambda p: entity(p, "test_env/t3_0").update(
                controller_id=entity(p, "test_env")["id"]
            ),
            "wrong controller",
        )
        def reparent(payload):
            child = entity(payload, "test_env/t3_0")
            cell = next(e for e in payload["entities"] if e["parent_id"] == child["id"])
            child["parent_id"] = cell["id"]

        changed("parent cycle", reparent, "wrong parent")

        def detach(payload):
            entity(payload, "test_env/t3_1")["parent_id"] = None

        changed("non-root detached from its parent", detach, "wrong parent")

        def omit(payload):
            payload["entities"].remove(entity(payload, "test_env/t3_8"))

        changed("blueprint entity omitted", omit, "is missing")

        def extra(payload):
            payload["entities"].append({
                "id": "extra-layout-row",
                "name": "test_env/t3_extra",
                "type": "t3v",
                "vars": {"credit": 0},
                "parent_id": self.root_id,
                "controller_id": None,
            })

        changed("undeclared extra entity", extra, "not a declared extension")

        raw_with_worker = copy.deepcopy(self.raw)
        raw_with_worker["entity_types"]["worker"] = {"tier": 1, "vars": {}}
        extended_template = template_from_dict(raw_with_worker)
        payload = initialize_world(
            extended_template, name="extensions", id_factory=lambda: str(uuid.uuid4())
        ).to_dict()
        root = next(e for e in payload["entities"] if e["id"] == payload["root_id"])
        controller_id = root["controller_id"]
        payload["entities"].append({
            "id": "dynamic-entity",
            "name": "worker-1",
            "type": "worker",
            "vars": {},
            "parent_id": payload["root_id"],
            "controller_id": controller_id,
        })
        runtime = WorldRuntime(
            extended_template,
            WorldData.from_dict(payload),
            extension_types=("worker",),
        )
        self.assertEqual(runtime.entity("dynamic-entity").name, "worker-1")

        payload["entities"][-1]["controller_id"] = None
        payload["entities"][-1]["parent_id"] = None
        WorldRuntime(
            extended_template, WorldData.from_dict(payload), extension_types=("worker",)
        )
        payload["entities"][-1]["controller_id"] = payload["root_id"]
        with self.assertRaisesRegex(WorldDataError, "not controlled by a controller"):
            WorldRuntime(
                extended_template,
                WorldData.from_dict(payload),
                extension_types=("worker",),
            )
        # A declared extension type cannot quietly double as blueprint data.
        with self.assertRaisesRegex(WorldDataError, "extension types cannot also"):
            WorldRuntime(self.template, self.runtime.data, extension_types=("t3v",))
        with self.assertRaisesRegex(WorldDataError, "unknown extension"):
            WorldRuntime(self.template, self.runtime.data, extension_types=("ghost",))

    def test_malformed_data_file_is_reported_with_its_path(self):
        with workspace_tmpdir() as folder:
            path = folder / "broken.data.json"
            path.write_text("{not json", encoding="utf-8")
            with self.assertRaisesRegex(WorldDataError, r"broken\.data\.json.*invalid JSON"):
                load_world_data(path)

    # -------------------------------------------------------------------- rules

    def test_rule_arguments_unknown_rule_tiers_and_types_are_checked(self):
        with self.assertRaisesRegex(RuleCallError, "unknown rule"):
            self.runtime.invoke("does_not_exist")
        with self.assertRaisesRegex(RuleCallError, "missing parameter"):
            self.runtime.invoke("set_negentropy", params={})
        with self.assertRaisesRegex(RuleCallError, "unknown parameter"):
            self.runtime.invoke("set_negentropy", params={"value": True, "extra": 1})
        with self.assertRaisesRegex(RuleCallError, "must be int or bool"):
            self.runtime.invoke("set_negentropy", params={"value": "true"})
        with self.assertRaisesRegex(RuleCallError, "requires a bool"):
            self.runtime.invoke("set_negentropy", params={"value": 1})
        with self.assertRaisesRegex(RuleCallError, "requires tier 4"):
            self.runtime.invoke("set_negentropy", params={"value": True}, actor_id=self.leaf.id)
        with self.assertRaisesRegex(RuleCallError, "authorization denied"):
            self.runtime.invoke("add_credit", params={"x": 1}, caller_tier=1)
        self.assertEqual(self.runtime.root.vars["negentropy"], False)
        self.assertEqual(self.runtime.root.vars["credit"], 0)
        self.assertEqual(self.runtime.trace, [])
        self.assertTrue(self.runtime.last_error)

        with self.assertRaisesRegex(RuleCallError, "missing scope"):
            self.runtime.invoke("transfer_credit", params={"x": 1}, scopes={"source": self.root_id})
        with self.assertRaisesRegex(RuleCallError, "unknown scope"):
            self.runtime.invoke(
                "transfer_credit",
                params={"x": 1},
                scopes={"source": self.root_id, "target": self.root_id, "ghost": self.root_id},
            )
        with self.assertRaisesRegex(RuleCallError, "unknown entity"):
            self.runtime.invoke(
                "transfer_credit",
                params={"x": 1},
                scopes={"source": self.root_id, "target": "ghost"},
            )
        with self.assertRaisesRegex(RuleCallError, "must evaluate to int"):
            self.runtime.invoke("add_credit", params={"x": True})
        self.assertEqual(self.runtime.root.vars["credit"], 0)

    def test_mint_switch_gates_positive_generation_but_not_spending_or_admin_set(self):
        runtime = self.runtime
        self.assertFalse(runtime.invoke("add_credit", params={"x": 10}))
        self.assertFalse(runtime.invoke("spend_credit", params={"x": 1}))
        self.assertFalse(runtime.invoke("set_credit", params={"x": 50}))
        self.assertEqual(runtime.root.vars["credit"], 0)
        self.assertFalse(runtime.invoke("add_credit", params={"x": -1}))
        self.assertEqual(runtime.root.vars["credit"], 0)

        self.assertTrue(runtime.invoke("set_negentropy", params={"value": True}))
        self.assertTrue(runtime.invoke("set_credit", params={"x": 100}))
        self.assertFalse(runtime.invoke("set_credit", params={"x": 1000}))
        self.assertTrue(runtime.invoke("add_credit", params={"x": 250}))
        self.assertEqual(runtime.root.vars["credit"], 350)
        self.assertFalse(runtime.invoke("add_credit", params={"x": 650}))
        self.assertFalse(runtime.invoke("add_credit", params={"x": -351}))
        self.assertTrue(runtime.invoke("add_credit", params={"x": -50}))
        self.assertEqual(runtime.root.vars["credit"], 300)

        self.assertTrue(runtime.invoke("set_negentropy", params={"value": False}))
        self.assertFalse(runtime.invoke("add_credit", params={"x": 1}))
        self.assertFalse(runtime.invoke("set_credit", params={"x": 1}))
        self.assertTrue(runtime.invoke("add_credit", params={"x": -25}))
        self.assertEqual(runtime.root.vars["credit"], 275)
        self.assertTrue(runtime.invoke("spend_credit", params={"x": 25}))
        self.assertEqual(runtime.root.vars["credit"], 250)
        self.assertFalse(runtime.invoke("spend_credit", params={"x": 251}))
        self.assertEqual(runtime.root.vars["credit"], 250)

    def test_transfer_and_spend_nested_calls_are_atomic_for_tier_one_callers(self):
        runtime = self.runtime
        self.enable_and_fund(100)
        runtime.trace.clear()
        self.assertTrue(runtime.invoke(
            "transfer_credit",
            params={"x": 40},
            scopes={"source": self.root_id, "target": self.leaf.id},
            caller_tier=1,
        ))
        self.assertEqual((runtime.root.vars["credit"], self.leaf.vars["credit"]), (60, 40))
        self.assertEqual(
            [event["event"] for event in runtime.trace],
            ["call", "write", "call", "write", "applied"],
        )
        self.assertEqual([event.get("callee") for event in runtime.trace if event["event"] == "call"], ["add_credit", "add_credit"])
        self.assertEqual([event.get("value") for event in runtime.trace if event["event"] == "write"], [60, 40])

        self.assertFalse(runtime.invoke("transfer_credit", params={"x": -1}, scopes={"source": self.root_id, "target": self.leaf.id}, caller_tier=1))
        self.assertTrue(runtime.invoke("spend_credit", params={"x": 10}, caller_tier=1))
        self.assertTrue(runtime.invoke("spend_credit", params={"x": 15}, caller_tier=1, target_id=self.leaf.id))
        self.assertEqual((runtime.root.vars["credit"], self.leaf.vars["credit"]), (50, 25))
        self.assertFalse(runtime.invoke("spend_credit", params={"x": 51}, caller_tier=1))
        self.assertFalse(runtime.invoke("spend_credit", params={"x": 26}, caller_tier=1, target_id=self.leaf.id))
        self.assertEqual((runtime.root.vars["credit"], self.leaf.vars["credit"]), (50, 25))

        self.assertTrue(runtime.invoke(
            "transfer_credit",
            params={"x": 20},
            scopes={"source": self.leaf.id, "target": self.root_id},
            caller_tier=1,
        ))
        self.assertEqual((runtime.root.vars["credit"], self.leaf.vars["credit"]), (70, 5))

    def test_second_nested_effect_failure_rolls_back_first_effect_and_trace(self):
        runtime = self.runtime
        self.enable_and_fund(100)
        self.assertTrue(runtime.invoke("set_credit", params={"x": 950}, target_id=self.leaf.id))
        self.assertEqual((runtime.root.vars["credit"], self.leaf.vars["credit"]), (100, 950))
        before = runtime.data.to_dict()
        runtime.trace.clear()
        self.assertFalse(runtime.invoke(
            "transfer_credit",
            params={"x": 60},
            scopes={"source": self.root_id, "target": self.leaf.id},
            caller_tier=1,
        ))
        self.assertIn("add_credit", runtime.last_error)
        self.assertIn("false", runtime.last_error)
        self.assertEqual((runtime.root.vars["credit"], self.leaf.vars["credit"]), (100, 950))
        self.assertEqual(runtime.data.to_dict(), before)
        self.assertEqual(runtime.trace, [])

    def test_tier_one_rule_cannot_directly_write_tier_four_variable(self):
        raw = copy.deepcopy(self.raw)
        raw["entity_types"]["t4v"]["rules"]["spend_credit"]["effects"] = [
            [{"var": "credit"}, "-=", "x"]
        ]
        runtime = self.make_runtime(raw)
        self.leaf = self.lattice_cell(runtime)
        self.runtime = runtime
        self.root_id = runtime.data.root_id
        self.enable_and_fund(100)
        runtime.trace.clear()
        with self.assertRaisesRegex(RuleCallError, r"write denied:.*tier 1.*tier 4"):
            runtime.invoke("spend_credit", params={"x": 10}, caller_tier=1)
        self.assertEqual(runtime.root.vars["credit"], 100)
        self.assertEqual(runtime.trace, [])

    def test_runtime_type_error_rolls_back_earlier_direct_effect(self):
        raw = copy.deepcopy(self.raw)
        raw["entity_types"]["t4v"]["rules"]["broken_chain"] = {
            "tier": 4,
            "scopes": [],
            "params": [],
            "when": [],
            "effects": [
                [{"var": "credit"}, "+=", 1],
                [{"var": "negentropy"}, "=", 5],
            ],
        }
        runtime = self.make_runtime(raw)
        with self.assertRaisesRegex(RuleCallError, "requires a bool"):
            runtime.invoke("broken_chain")
        self.assertEqual(runtime.root.vars, {"negentropy": False, "credit": 0})
        self.assertEqual(runtime.trace, [])
        self.assertIn("requires a bool", runtime.last_error)

    def test_arithmetic_expression_evaluation_and_type_checking(self):
        raw = copy.deepcopy(self.raw)
        raw["entity_types"]["t4v"]["rules"]["computed_credit"] = {
            "tier": 4,
            "scopes": [],
            "params": ["a", "b", "c"],
            "when": [],
            "effects": [
                [{"var": "credit"}, "=", ["-", ["*", "a", "b"], "c"]]
            ],
        }
        runtime = self.make_runtime(raw)
        self.assertTrue(runtime.invoke("computed_credit", params={"a": 3, "b": 7, "c": 4}))
        self.assertEqual(runtime.root.vars["credit"], 17)
        # 3*7 - 20 = 1; 3*7 - 22 = -1, below credit's minimum, so that call is rejected.
        self.assertTrue(runtime.invoke("computed_credit", params={"a": 3, "b": 7, "c": 20}))
        self.assertEqual(runtime.root.vars["credit"], 1)
        self.assertFalse(runtime.invoke("computed_credit", params={"a": 3, "b": 7, "c": 22}))
        self.assertEqual(runtime.root.vars["credit"], 1)
        with self.assertRaisesRegex(RuleCallError, "must evaluate to int"):
            runtime.invoke("computed_credit", params={"a": True, "b": 7, "c": 20})
        self.assertEqual(runtime.root.vars["credit"], 1)

    # -------------------------------------------------------------------- clock

    def test_tick_is_persistent_clock_only_and_rejects_bad_delta(self):
        runtime = self.runtime
        before = runtime.data.to_dict()
        self.assertEqual(runtime.advance(1), 1)
        self.assertEqual(runtime.advance(5), 6)
        self.assertEqual(runtime.root.vars, {"negentropy": False, "credit": 0})
        for invalid in (0, -1, True, 1.5):
            with self.subTest(invalid=invalid):
                with self.assertRaises(RuleCallError):
                    runtime.advance(invalid)
        self.assertEqual(runtime.data.tick, 6)
        self.assertEqual(runtime.data.to_dict()["entities"], before["entities"])


if __name__ == "__main__":
    unittest.main()
