import copy
import json
import unittest
from pathlib import Path

from ordiva.core.dsl import BinOp, BoolLit, BoolOp, Compare, IntLit, Limits, Neg, Var
from ordiva.core.errors import ScenarioError
from ordiva.core.presets import defense_scenario
from ordiva.core.scenario import (
    ConflictPolicy,
    ProtocolSpec,
    load_scenario_file,
    scenario_from_dict,
)
from tests import workspace_tmpdir


ROOT = Path(__file__).resolve().parents[1]


def raw_scenario():
    return {
        "name": "tiny",
        "variables": {"x": {"max": 10}},
        "modules": {
            "grow": {
                "target": "x",
                "when": True,
                "effect": {"op": "add", "amount": 1},
            }
        },
        "appointments": [{"cell": 0, "variable": "x", "module": "grow"}],
    }


class JsonScenarioTests(unittest.TestCase):
    def test_shipped_examples_match_code_presets(self):
        constraints = load_scenario_file(ROOT / "examples" / "frozen_growth.json")
        preset = defense_scenario()
        self.assertEqual(constraints.but(description=preset.description), preset)

        exempt = load_scenario_file(ROOT / "examples" / "defense_exempt.json")
        preset_exempt = defense_scenario(
            conflict_policy=ConflictPolicy.T4_APPOINTEE_EXEMPT
        )
        self.assertEqual(
            exempt.but(name=preset_exempt.name, description=preset_exempt.description),
            preset_exempt,
        )

    def test_expression_json_encoding_covers_operators(self):
        raw = raw_scenario()
        raw["modules"]["grow"]["when"] = {
            "op": "and",
            "args": [
                {"op": ">=", "args": [{"var": "x"}, 0]},
                {
                    "op": "not",
                    "args": [{"op": "==", "args": [{"var": "x"}, 5]}],
                },
            ],
        }
        raw["modules"]["grow"]["effect"] = {
            "op": "set",
            "value": {
                "op": "-",
                "args": [
                    {"op": "*", "args": [{"var": "x"}, 2, 1]},
                    {"op": "-", "args": [{"var": "x"}]},
                ],
            },
        }
        scenario = scenario_from_dict(raw)
        module = scenario.modules[0]
        self.assertEqual(
            module.condition,
            BoolOp(
                "and",
                (
                    Compare(">=", Var("x"), IntLit(0)),
                    BoolOp("not", (Compare("==", Var("x"), IntLit(5)),)),
                ),
            ),
        )
        self.assertEqual(
            module.operand,
            BinOp(
                "-",
                BinOp("*", BinOp("*", Var("x"), IntLit(2)), IntLit(1)),
                Neg(Var("x")),
            ),
        )
        self.assertEqual(module.operation, "set")

    def test_defaults_and_optional_protocol_and_limits(self):
        raw = raw_scenario()
        raw["energy"] = {"reserve": 3}
        raw["protocols"] = [
            {
                "id": "freeze",
                "account": "reserve",
                "cost_per_tick": 2,
                "max_increase": None,
            }
        ]
        raw["limits"] = {"max_rules_per_tick": 5, "max_expr_nodes": 8, "max_expr_depth": 4}
        raw["lazy"] = True
        raw["ticks"] = 9
        scenario = scenario_from_dict(raw)
        self.assertEqual(scenario.modules[0].condition, BoolLit(True))
        self.assertEqual(scenario.appointments[0].appointed_by, "T4")
        self.assertIsNone(scenario.appointments[0].binding_id)
        self.assertEqual(scenario.conflict_policy, ConflictPolicy.CONSTRAINTS_BIND_WRITERS)
        self.assertEqual(
            scenario.protocols,
            (ProtocolSpec("freeze", "reserve", 2, max_increase=None, max_decrease=0),),
        )
        self.assertEqual(scenario.limits, Limits(5, 8, 4))
        self.assertTrue(scenario.lazy)
        self.assertEqual(scenario.ticks, 9)

    def test_structurally_invalid_scenarios_are_rejected(self):
        def drop(key):
            return lambda data: data.pop(key)

        def setv(key, value):
            return lambda data: data.__setitem__(key, value)

        cases = [
            ("unknown top field", setv("surprise", 1)),
            ("missing name", drop("name")),
            ("empty name", setv("name", "")),
            ("variables not an object", setv("variables", [])),
            ("unsupported variable type", lambda d: d["variables"]["x"].update(type="float")),
            ("boolean max", lambda d: d["variables"]["x"].update(max=True)),
            ("missing variable max", lambda d: d["variables"]["x"].pop("max")),
            ("modules not an object", setv("modules", [])),
            ("unknown module field", lambda d: d["modules"]["grow"].update(extra=1)),
            ("missing module when", lambda d: d["modules"]["grow"].pop("when")),
            ("bad effect op", lambda d: d["modules"]["grow"]["effect"].update(op="delete")),
            ("missing effect operand", lambda d: d["modules"]["grow"]["effect"].pop("amount")),
            ("bad effect operand", lambda d: d["modules"]["grow"]["effect"].update(amount="one")),
            ("unknown effect field", lambda d: d["modules"]["grow"]["effect"].update(value=1)),
            ("appointments not list", setv("appointments", {})),
            ("missing appointment field", lambda d: d["appointments"][0].pop("cell")),
            ("unknown appointment field", lambda d: d["appointments"][0].update(extra=1)),
            ("energy not object", setv("energy", [])),
            ("generator missing field", setv("generators", [{"id": "g", "account": "r"}])),
            ("protocol missing field", setv("protocols", [{"id": "p", "account": "r"}])),
            ("bad policy", setv("conflict_policy", "T4_wins")),
            ("lazy not boolean", setv("lazy", "yes")),
            ("limits unknown field", setv("limits", {"surprise": 1})),
            ("ticks wrong type", setv("ticks", "6")),
            ("unknown expression operator", lambda d: d["modules"]["grow"].update(when={"op": "pow", "args": [2]})),
            ("malformed expression object", lambda d: d["modules"]["grow"].update(when={"x": 1})),
            ("empty boolean args", lambda d: d["modules"]["grow"].update(when={"op": "and", "args": []})),
            ("float literal", lambda d: d["modules"]["grow"].update(when=1.5)),
            (
                "unary minus arity",
                lambda d: d["modules"]["grow"]["effect"].update(
                    amount={"op": "-", "args": [1, 2, 3]}
                ),
            ),
        ]
        with self.assertRaises(ScenarioError):
            scenario_from_dict([])
        for name, mutate in cases:
            with self.subTest(case=name):
                raw = raw_scenario()
                mutate(raw)
                with self.assertRaises(ScenarioError):
                    scenario_from_dict(raw)

    def test_invalid_json_reports_file_and_source_position(self):
        with workspace_tmpdir() as directory:
            path = directory / "broken.json"
            path.write_text("{not json", encoding="utf-8")
            with self.assertRaisesRegex(ScenarioError, "broken.json: invalid JSON"):
                load_scenario_file(path)

    def test_unicode_file_round_trip(self):
        raw = raw_scenario()
        raw["description"] = "中文说明"
        with workspace_tmpdir() as directory:
            path = directory / "unicode.json"
            path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
            loaded = load_scenario_file(path)
            self.assertEqual(loaded.description, "中文说明")

    def test_strict_parsing_does_not_mutate_input(self):
        raw = raw_scenario()
        before = copy.deepcopy(raw)
        scenario_from_dict(raw)
        self.assertEqual(raw, before)


if __name__ == "__main__":
    unittest.main()
