import copy
import json
from pathlib import Path
import unittest

from tests import workspace_tmpdir  # noqa: F401  (also puts src on sys.path)
from ordiva.core.errors import TemplateError
from ordiva.core.template import (
    Arithmetic,
    Boolean,
    Comparison,
    load_template_file,
    template_from_dict,
)


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class WorldTemplateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = json.loads((EXAMPLES / "defense.template.json").read_text(encoding="utf-8"))

    def raw_copy(self):
        return copy.deepcopy(self.raw)

    def test_example_is_a_valid_static_prototype_without_instances(self):
        template = load_template_file(EXAMPLES / "defense.template.json")
        self.assertEqual(template.id, "frontier-v1")
        self.assertEqual(template.defaults, {"ticks": 1})
        self.assertEqual(list(template.entity_types), ["t4v", "t3v", "t4", "t3"])
        self.assertEqual(template.root.type, "t4v")
        self.assertEqual(template.root.name, "test_env")
        self.assertEqual(template.root.controller, "t4")
        self.assertEqual(len(template.root.children), 9)
        self.assertEqual(template.root.children[0].controller, "t3")
        self.assertEqual(template.root.children[0].lattice, (16, 16))
        self.assertEqual(len(template.rules), 5)
        self.assertEqual(template.entity_types["t4v"].vars["negentropy"].initial, False)
        self.assertEqual(template.entity_types["t4v"].vars["credit"].tier, 4)
        self.assertEqual(template.entity_types["t3v"].vars["credit"].tier, 4)
        self.assertNotIn("entities", json.loads(json.dumps(template.raw)))
        self.assertNotIn("root_id", template.raw)
        self.assertEqual(len(template.digest), 64)

    def test_rules_are_parsed_as_expression_trees_with_expected_tiers(self):
        template = load_template_file(EXAMPLES / "defense.template.json")
        rules = template.rules
        self.assertEqual(
            {name: rule.tier for name, rule in rules.items()},
            {
                "set_negentropy": 4,
                "set_credit": 4,
                "add_credit": 4,
                "transfer_credit": 1,
                "spend_credit": 1,
            },
        )
        self.assertIsInstance(rules["set_credit"].when, Boolean)
        self.assertEqual(rules["transfer_credit"].scopes, ("source", "target"))
        self.assertEqual(rules["transfer_credit"].params, ("x",))
        self.assertTrue(rules["transfer_credit"].explicit_all)
        self.assertTrue(rules["transfer_credit"].effects[0].is_call)
        self.assertEqual(rules["transfer_credit"].effects[0].op, "add_credit")
        self.assertEqual(rules["transfer_credit"].effects[0].target_scope, "source")
        arithmetic = rules["add_credit"].when.args[0]
        self.assertIsInstance(arithmetic, Comparison)
        self.assertIsInstance(arithmetic.left, Arithmetic)
        self.assertEqual(rules["set_negentropy"].effects[0].op, "=")
        self.assertEqual(rules["add_credit"].effects[0].op, "+=")
        self.assertIsInstance(template.rules["transfer_credit"].when, Comparison)

    def test_digest_is_canonical_and_changes_when_definition_changes(self):
        first = template_from_dict(self.raw_copy())
        second = template_from_dict(self.raw_copy())
        self.assertEqual(first.digest, second.digest)
        changed = self.raw_copy()
        changed["description"] += " (changed)"
        self.assertNotEqual(first.digest, template_from_dict(changed).digest)
        # Formatting/key order is not semantic, so the canonical digest ignores it.
        reparsed = json.loads(json.dumps(self.raw, sort_keys=True))
        self.assertEqual(first.digest, template_from_dict(reparsed).digest)

    def test_rejects_wrong_format_and_unknown_top_level_or_type_fields(self):
        cases = []
        wrong_format = self.raw_copy()
        wrong_format["format"] = "something-else"
        cases.append(wrong_format)
        wrong_version = self.raw_copy()
        wrong_version["version"] = 2
        cases.append(wrong_version)
        unknown_top = self.raw_copy()
        unknown_top["instances"] = []
        cases.append(unknown_top)
        unknown_type = self.raw_copy()
        unknown_type["entity_types"]["t3v"]["vars"]["credit"]["unexpected"] = 1
        cases.append(unknown_type)
        for raw in cases:
            with self.subTest(raw=raw["format"]):
                with self.assertRaises(TemplateError):
                    template_from_dict(raw)

    def test_rejects_unknown_type_controller_variable_and_scope_references(self):
        cases = []
        unknown_type = self.raw_copy()
        unknown_type["root"]["type"] = "missing_type"
        cases.append(unknown_type)
        unknown_controller = self.raw_copy()
        unknown_controller["root"]["controller"] = "missing_controller"
        cases.append(unknown_controller)
        unknown_scope = self.raw_copy()
        unknown_scope["entity_types"]["t4v"]["rules"]["set_credit"]["when"] = [
            "and",
            {"var": "credit", "scope": "ghost"},
            ["<", "x", 1000],
        ]
        cases.append(unknown_scope)
        unknown_variable = self.raw_copy()
        unknown_variable["entity_types"]["t4v"]["rules"]["spend_credit"]["when"] = [
            ">=",
            {"var": "creditt"},
            "x",
        ]
        cases.append(unknown_variable)
        unknown_parameter = self.raw_copy()
        unknown_parameter["entity_types"]["t4v"]["rules"]["transfer_credit"]["effects"][1][2] = [
            "-",
            "amount",
        ]
        cases.append(unknown_parameter)
        for raw in cases:
            with self.subTest():
                with self.assertRaises(TemplateError):
                    template_from_dict(raw)

    def test_rejects_duplicate_names_recursion_and_non_root_rules(self):
        duplicate = self.raw_copy()
        duplicate["entity_types"]["t4v"]["rules"]["transfer_credit"]["params"] = ["x", "x"]
        with self.assertRaisesRegex(TemplateError, "duplicate"):
            template_from_dict(duplicate)

        cyclic = self.raw_copy()
        cyclic["entity_types"]["t4v"]["rules"]["add_credit"]["effects"] = [
            [{"var": "credit"}, "add_credit", "x"]
        ]
        with self.assertRaisesRegex(TemplateError, "recursive rule calls"):
            template_from_dict(cyclic)

        misplaced = self.raw_copy()
        misplaced["entity_types"]["t3v"]["rules"] = {"local": {
            "tier": 3, "scopes": [], "params": [], "effects": []
        }}
        with self.assertRaisesRegex(TemplateError, "only root type"):
            template_from_dict(misplaced)

    def test_rejects_invalid_variable_initial_values_and_bounds(self):
        cases = []
        wrong_bool = self.raw_copy()
        wrong_bool["entity_types"]["t4v"]["vars"]["negentropy"]["initial"] = 1
        cases.append(wrong_bool)
        below_min = self.raw_copy()
        below_min["entity_types"]["t4v"]["vars"]["credit"]["initial"] = -1
        cases.append(below_min)
        above_max = self.raw_copy()
        above_max["entity_types"]["t4v"]["vars"]["credit"]["initial"] = 1000
        cases.append(above_max)
        inverted = self.raw_copy()
        inverted["entity_types"]["t4v"]["vars"]["credit"].update(min=10, max=5)
        cases.append(inverted)
        bool_bound = self.raw_copy()
        bool_bound["entity_types"]["t4v"]["vars"]["negentropy"]["min"] = 0
        cases.append(bool_bound)
        for raw in cases:
            with self.subTest():
                with self.assertRaises(TemplateError):
                    template_from_dict(raw)

    def test_layout_rejects_bad_references_and_ambiguous_generation(self):
        both = self.raw_copy()
        both["root"]["lattice"] = [2, 2]
        with self.assertRaisesRegex(TemplateError, "either children or lattice"):
            template_from_dict(both)
        bad_shape = self.raw_copy()
        bad_shape["root"]["children"][0]["lattice"] = [16, 0]
        with self.assertRaises(TemplateError):
            template_from_dict(bad_shape)
        unknown_child = self.raw_copy()
        unknown_child["root"]["children"][0]["type"] = "ghost"
        with self.assertRaises(TemplateError):
            template_from_dict(unknown_child)
        bad_cell = self.raw_copy()
        bad_cell["root"]["children"][0]["meta"]["cell"] = -1
        # cell is not used for world addressing yet; arbitrary metadata stays JSON-safe.
        self.assertEqual(template_from_dict(bad_cell).root.children[0].meta["cell"], -1)
        ambiguous = self.raw_copy()
        ambiguous["root"]["controller"] = "t4v"
        with self.assertRaisesRegex(TemplateError, "both layout nodes and controllers"):
            template_from_dict(ambiguous)

    def test_bad_operator_shape_and_json_file_errors_are_readable(self):
        malformed = self.raw_copy()
        malformed["entity_types"]["t4v"]["rules"]["transfer_credit"]["when"] = [">=", "x"]
        with self.assertRaisesRegex(TemplateError, "expects two operands"):
            template_from_dict(malformed)
        unknown_op = self.raw_copy()
        unknown_op["entity_types"]["t4v"]["rules"]["spend_credit"]["effects"][0][1] = "no_such_rule"
        with self.assertRaisesRegex(TemplateError, "unknown rule"):
            template_from_dict(unknown_op)
        with workspace_tmpdir() as folder:
            path = folder / "broken.json"
            path.write_text('{"format": // comments are not JSON\n}', encoding="utf-8")
            with self.assertRaisesRegex(TemplateError, r"broken\.json.*invalid JSON"):
                load_template_file(path)


if __name__ == "__main__":
    unittest.main()
