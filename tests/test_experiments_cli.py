import io
import json
import subprocess
import sys
import unittest
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from ordiva.cli import main
from ordiva.core.experiments import defense_uniformity, lazy_equivalence
from tests import workspace_tmpdir


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


def invoke(*argv: str) -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        try:
            code = main(list(argv))
        except SystemExit as exc:
            code = 0 if exc.code is None else int(exc.code)
    return code, stdout.getvalue(), stderr.getvalue()


class ExperimentTests(unittest.TestCase):
    def test_defense_uniformity_table_and_policy_contrast(self):
        report = defense_uniformity()
        self.assertEqual(report["experiment"], "defense_uniformity")
        self.assertEqual(report["ticks"], 6)
        self.assertEqual(
            list(report["policies"]),
            ["constraints_bind_writers", "t4_appointee_exempt"],
        )
        bound = report["policies"]["constraints_bind_writers"]
        rows = bound["rows"]
        self.assertEqual(len(rows), 7)
        self.assertEqual([row["tick"] for row in rows], list(range(7)))
        self.assertEqual(
            [row["matter_by_cell"] for row in rows],
            [[0] * 9, [0] * 9, [0] * 9, [1] * 9, [2] * 9, [3] * 9, [4] * 9],
        )
        self.assertEqual([row["energy"]["reserve"] for row in rows], [3, 2, 1, 2, 3, 4, 5])
        self.assertEqual(
            [row["protocol_enabled"] for row in rows],
            [True, True, True, False, False, False, False],
        )
        self.assertEqual(
            bound["stats"],
            {
                "rule_evaluations": 54,
                "rules_applied": 36,
                "rules_rejected": 18,
                "tick_visits": 54,
                "evaluations_by_cell": [6] * 9,
            },
        )
        for row in rows:
            self.assertEqual(len(set(row["matter_by_cell"])), 1)

        exempt = report["policies"]["t4_appointee_exempt"]
        rows = exempt["rows"]
        self.assertEqual(
            [row["matter_by_cell"] for row in rows], [[tick] * 9 for tick in range(7)]
        )
        self.assertEqual([row["energy"]["reserve"] for row in rows], [3, 2, 1, 2, 3, 4, 5])
        self.assertEqual(
            exempt["stats"],
            {
                "rule_evaluations": 54,
                "rules_applied": 54,
                "rules_rejected": 0,
                "tick_visits": 54,
                "evaluations_by_cell": [6] * 9,
            },
        )
        self.assertNotEqual(bound["digest"], exempt["digest"])
        # Reports are intended to be consumed as JSON without custom encoders.
        self.assertEqual(json.loads(json.dumps(report)), report)

    def test_lazy_equivalence_reports_work_saved_before_materialization_only(self):
        report = lazy_equivalence()
        self.assertEqual(report["experiment"], "lazy_equivalence")
        self.assertEqual(report["ticks"], 20)
        self.assertEqual(report["activate_cell"], 0)
        self.assertEqual(report["activate_from_tick"], 11)
        self.assertTrue(report["equivalent"])
        self.assertTrue(report["same_logical_state"])
        self.assertEqual(report["eager_final_state"], report["lazy_final_state"])
        self.assertEqual(
            report["eager"]["stats"],
            {
                "rule_evaluations": 180,
                "rules_applied": 162,
                "rules_rejected": 18,
                "tick_visits": 180,
                "evaluations_by_cell": [20] * 9,
            },
        )
        eager_digest = report["eager"]["digest"]
        after = report["lazy"]["after_full_materialization"]
        self.assertEqual(after["digest"], eager_digest)
        self.assertEqual(after["stats"], report["eager"]["stats"])
        before = report["lazy"]["before_full_materialization"]
        self.assertEqual(
            before["stats"],
            {
                "rule_evaluations": 20,
                "rules_applied": 18,
                "rules_rejected": 2,
                "tick_visits": 20,
                "evaluations_by_cell": [20] + [0] * 8,
            },
        )
        self.assertEqual(before["energy"], {"reserve": 19})
        self.assertEqual(before["activated_cell"], {"cell": 0, "matter": 18})
        self.assertEqual(report["lazy"]["saved_evaluations_before_materialization"], 160)
        self.assertEqual(report["lazy"]["saved_evaluations_after_materialization"], 0)
        self.assertEqual(json.loads(json.dumps(report)), report)

    def test_lazy_equivalence_checks_activation_window(self):
        for ticks, from_tick in ((0, 1), (5, 0), (5, 6), (5, -1)):
            with self.subTest(ticks=ticks, from_tick=from_tick):
                with self.assertRaises(ValueError):
                    lazy_equivalence(ticks=ticks, activate_from_tick=from_tick)


class CliRunTests(unittest.TestCase):
    def test_run_json_defaults_match_illustrative_defense_rows(self):
        code, out, err = invoke("run", str(EXAMPLES / "frozen_growth.json"), "--json")
        self.assertEqual((code, err), (0, ""))
        payload = json.loads(out)
        self.assertEqual(payload["scenario"], "frozen_growth")
        self.assertEqual(payload["mode"], "eager")
        self.assertEqual(payload["ticks"], 6)
        state = payload["state"]
        self.assertEqual(state["tick"], 6)
        self.assertEqual(state["conflict_policy"], "constraints_bind_writers")
        self.assertEqual(state["energy"], {"reserve": 5})
        self.assertEqual([cell["variables"]["matter"] for cell in state["cells"]], [4] * 9)
        self.assertEqual(
            state["protocols"],
            [
                {
                    "id": "absolute_defence",
                    "account": "reserve",
                    "cost_per_tick": 2,
                    "enabled": False,
                }
            ],
        )
        self.assertEqual(
            payload["stats"],
            {
                "rule_evaluations": 54,
                "rules_applied": 36,
                "rules_rejected": 18,
                "tick_visits": 54,
                "evaluations_by_cell": [6] * 9,
            },
        )
        kinds = Counter(event["kind"] for event in payload["trace"])
        self.assertEqual(
            kinds,
            Counter(
                {
                    "protocol.charged": 2,
                    "protocol.lapsed": 1,
                    "energy.generated": 6,
                    "rule.rejected": 18,
                    "rule.applied": 36,
                }
            ),
        )
        self.assertEqual(len(payload["trace"]), 63)
        self.assertEqual([event["seq"] for event in payload["trace"]], list(range(1, 64)))

    def test_run_flags_override_policy_ticks_and_mode(self):
        code, out, err = invoke(
            "run",
            str(EXAMPLES / "defense_exempt.json"),
            "--ticks",
            "2",
            "--policy",
            "constraints_bind_writers",
            "--json",
        )
        self.assertEqual((code, err), (0, ""))
        payload = json.loads(out)
        self.assertEqual(payload["ticks"], 2)
        self.assertEqual(payload["state"]["conflict_policy"], "constraints_bind_writers")
        self.assertEqual([cell["variables"]["matter"] for cell in payload["state"]["cells"]], [0] * 9)
        self.assertEqual(payload["stats"]["rule_evaluations"], 18)
        self.assertEqual(payload["stats"]["rules_rejected"], 18)
        self.assertEqual(payload["state"]["energy"], {"reserve": 1})
        self.assertTrue(payload["state"]["protocols"][0]["enabled"])

        code, out, err = invoke(
            "run",
            str(EXAMPLES / "frozen_growth.json"),
            "--ticks",
            "2",
            "--policy",
            "t4_appointee_exempt",
            "--json",
        )
        self.assertEqual((code, err), (0, ""))
        payload = json.loads(out)
        self.assertEqual(payload["state"]["conflict_policy"], "t4_appointee_exempt")
        self.assertEqual([cell["variables"]["matter"] for cell in payload["state"]["cells"]], [2] * 9)
        self.assertEqual(payload["stats"]["rules_applied"], 18)
        self.assertEqual(payload["stats"]["rules_rejected"], 0)

    def test_lazy_cli_flag_materializes_for_output_and_matches_eager_state(self):
        code, eager_out, err = invoke("run", str(EXAMPLES / "frozen_growth.json"), "--json")
        self.assertEqual((code, err), (0, ""))
        eager = json.loads(eager_out)
        code, lazy_out, err = invoke("run", str(EXAMPLES / "frozen_growth.json"), "--lazy", "--json")
        self.assertEqual((code, err), (0, ""))
        lazy = json.loads(lazy_out)
        self.assertEqual(lazy["mode"], "lazy")
        self.assertEqual(lazy["state"], eager["state"])
        self.assertEqual(lazy["stats"], eager["stats"])
        kinds = Counter(event["kind"] for event in lazy["trace"])
        self.assertEqual(kinds["cell.catchup"], 9)
        self.assertEqual(
            kinds - Counter({"cell.catchup": 9}), Counter(e["kind"] for e in eager["trace"])
        )
        self.assertEqual(Counter(e["kind"] for e in eager["trace"])["cell.catchup"], 0)

    def test_eager_flag_overrides_lazy_scenario_file(self):
        data = json.loads((EXAMPLES / "frozen_growth.json").read_text(encoding="utf-8"))
        data["lazy"] = True
        with workspace_tmpdir() as tmp:
            path = tmp / "lazy.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            code, out, err = invoke("run", str(path), "--json")
            self.assertEqual((code, err), (0, ""))
            payload = json.loads(out)
            self.assertEqual(payload["mode"], "lazy")
            self.assertEqual(Counter(e["kind"] for e in payload["trace"])["cell.catchup"], 9)
            code, out, err = invoke("run", str(path), "--eager", "--ticks", "3", "--json")
            self.assertEqual((code, err), (0, ""))
            payload = json.loads(out)
            self.assertEqual(payload["mode"], "eager")
            self.assertEqual(payload["ticks"], 3)
            self.assertEqual([cell["variables"]["matter"] for cell in payload["state"]["cells"]], [1] * 9)
            self.assertEqual(Counter(e["kind"] for e in payload["trace"])["cell.catchup"], 0)

    def test_run_text_and_optional_trace(self):
        code, out, err = invoke("run", str(EXAMPLES / "frozen_growth.json"), "--ticks", "3")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Scenario: frozen_growth", out)
        self.assertIn("Mode: eager  Tick: 3", out)
        self.assertIn("T3/T4 conflict policy: constraints_bind_writers", out)
        self.assertIn("Runtime energy accounts: reserve=2", out)
        self.assertIn("T3 protocols: absolute_defence=lapsed", out)
        self.assertIn("Rule evaluations: 27  applied: 9  rejected: 18  cell-Tick visits: 27", out)
        self.assertNotIn("Trace (seq", out)
        self.assertNotIn("rule.rejected", out)

        code, out, err = invoke("run", str(EXAMPLES / "frozen_growth.json"), "--ticks", "3", "--trace")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Trace (seq | tick | kind | data):", out)
        self.assertIn("protocol.lapsed", out)
        self.assertIn("rule.rejected", out)
        self.assertIn("protocol_constraint", out)


class CliDemoAndErrorTests(unittest.TestCase):
    def test_demo_json_outputs_equal_experiment_reports(self):
        code, out, err = invoke("demo", "defense", "--json")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(out), defense_uniformity())
        code, out, err = invoke("demo", "defense", "--ticks", "3", "--json")
        self.assertEqual((code, err), (0, ""))
        report = json.loads(out)
        self.assertEqual(report["ticks"], 3)
        self.assertEqual(len(report["policies"]["constraints_bind_writers"]["rows"]), 4)
        code, out, err = invoke("demo", "lazy", "--json")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(out), lazy_equivalence())

    def test_demo_text_is_readable(self):
        code, out, err = invoke("demo", "defense")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Built-in defense experiment | 6 Ticks", out)
        self.assertIn("illustrative numbers only", out)
        self.assertIn("Policy: constraints_bind_writers", out)
        self.assertIn("Policy: t4_appointee_exempt", out)
        self.assertIn("False", out)
        self.assertIn("True", out)
        code, out, err = invoke("demo", "lazy")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Logical states equivalent after catch-up and materialization: True", out)
        self.assertIn("Rule evaluations, eager: 180", out)
        self.assertIn("saved 160", out)
        self.assertIn("after full materialization: 180 (saved 0)", out)

    def test_errors_return_two_without_traceback(self):
        missing = EXAMPLES / "does-not-exist.json"
        code, out, err = invoke("run", str(missing), "--json")
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertTrue(err.startswith("error: "))
        self.assertNotIn("Traceback", err)

        with workspace_tmpdir() as tmp:
            directory = tmp
            malformed = directory / "malformed.json"
            malformed.write_text("{not JSON", encoding="utf-8")
            code, out, err = invoke("run", str(malformed), "--json")
            self.assertEqual(code, 2)
            self.assertEqual(out, "")
            self.assertTrue(err.startswith("error: "))
            self.assertIn("JSON", err)
            self.assertIn(str(malformed), err)
            self.assertNotIn("Traceback", err)

            data = json.loads((EXAMPLES / "frozen_growth.json").read_text(encoding="utf-8"))
            data["conflict_policy"] = "not_a_policy"
            invalid_policy = directory / "invalid-policy.json"
            invalid_policy.write_text(json.dumps(data), encoding="utf-8")
            code, out, err = invoke("run", str(invalid_policy), "--json")
            self.assertEqual(code, 2)
            self.assertEqual(out, "")
            self.assertTrue(err.startswith("error: "))
            self.assertNotIn("Traceback", err)

            data = json.loads((EXAMPLES / "frozen_growth.json").read_text(encoding="utf-8"))
            data["appointments"][0]["variable"] = "unknown"
            invalid_target = directory / "invalid-target.json"
            invalid_target.write_text(json.dumps(data), encoding="utf-8")
            code, out, err = invoke("run", str(invalid_target), "--json")
            self.assertEqual(code, 2)
            self.assertEqual(out, "")
            self.assertTrue(err.startswith("error: "))
            self.assertIn("unknown target variable", err)
            self.assertNotIn("Traceback", err)

    def test_argparse_rejects_nonpositive_or_noninteger_ticks(self):
        for value in ("0", "-2", "1.5", "abc"):
            with self.subTest(ticks=value):
                code, out, err = invoke(
                    "demo", "defense", "--ticks", value, "--json"
                )
                self.assertEqual(code, 2)
                self.assertEqual(out, "")
                self.assertIn("error:", err)

    def test_source_checkout_entrypoint_runs_in_a_fresh_process(self):
        completed = subprocess.run(
            [sys.executable, str(ROOT / "main.py"), "demo", "lazy", "--json"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(completed.stderr, "")
        report = json.loads(completed.stdout)
        self.assertTrue(report["equivalent"])
        self.assertEqual(report["lazy"]["saved_evaluations_before_materialization"], 160)


if __name__ == "__main__":
    unittest.main()
