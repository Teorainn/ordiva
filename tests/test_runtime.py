import unittest
from collections import Counter

from ordiva.core.dsl import BinOp, BoolLit, Compare, IntLit, Limits, T1Module, Var
from ordiva.core.errors import AppointmentError, BudgetError, DslError, OrdError
from ordiva.core.kernel import Runtime, build_runtime
from ordiva.core.presets import defense_scenario
from ordiva.core.scenario import (
    AppointmentSpec,
    ConflictPolicy,
    GeneratorSpec,
    ProtocolSpec,
    Scenario,
    VariableSpec,
)


def one_cell(
    *,
    condition=None,
    operation="add",
    operand=None,
    initial=0,
    max_value=10,
    cell=0,
    appointed_by="T4",
    energy=None,
    generators=(),
    protocols=(),
    conflict_policy=ConflictPolicy.CONSTRAINTS_BIND_WRITERS,
    lazy=False,
    limits=None,
):
    module = T1Module(
        id="m",
        target="x",
        condition=BoolLit(True) if condition is None else condition,
        operation=operation,
        operand=IntLit(1) if operand is None else operand,
    )
    return Scenario(
        name="one_cell",
        variables=(VariableSpec("x", max_value, initial),),
        modules=(module,),
        appointments=(
            AppointmentSpec(
                cell=cell,
                variable="x",
                module_id="m",
                appointed_by=appointed_by,
                binding_id="b",
            ),
        ),
        initial_energy={} if energy is None else energy,
        generators=tuple(generators),
        protocols=tuple(protocols),
        conflict_policy=conflict_policy,
        lazy=lazy,
        limits=Limits() if limits is None else limits,
    )


class SetupValidationTests(unittest.TestCase):
    def test_boot_state_has_nine_independent_cells(self):
        runtime = Runtime(
            Scenario(
                name="empty",
                variables=(VariableSpec("wood", 5, 2),),
                initial_energy={"gold": 7},
            )
        )
        self.assertEqual(runtime.tick, 0)
        self.assertEqual(runtime.energy_balance(), {"gold": 7})
        self.assertEqual(runtime.energy_balance("gold"), 7)
        cells = runtime.cells()
        self.assertEqual([snapshot.cell for snapshot in cells], list(range(9)))
        self.assertTrue(all(dict(snapshot.variables) == {"wood": 2} for snapshot in cells))
        with self.assertRaises(TypeError):
            cells[0].variables["wood"] = 99  # type: ignore[index]
        self.assertEqual(runtime.cell(0).variables["wood"], 2)
        self.assertEqual(runtime.stats()["rule_evaluations"], 0)
        self.assertEqual(runtime.trace, ())

    def test_build_runtime_is_equivalent_constructor(self):
        runtime = build_runtime(one_cell())
        self.assertIsInstance(runtime, Runtime)
        runtime.step()
        self.assertEqual(runtime.cell(0).variables["x"], 1)

    def test_invalid_world_definitions_are_rejected(self):
        cases = {
            "reserved energy variable": Scenario(
                name="bad", variables=(VariableSpec("energy", 10, 0),)
            ),
            "negative cap": Scenario(name="bad", variables=(VariableSpec("x", -1, 0),)),
            "initial above cap": Scenario(name="bad", variables=(VariableSpec("x", 2, 3),)),
            "duplicate variable": Scenario(
                name="bad",
                variables=(VariableSpec("x", 2, 0), VariableSpec("x", 3, 0)),
            ),
            "boolean cap": Scenario(name="bad", variables=(VariableSpec("x", True, 0),)),
            "duplicate module id": Scenario(
                name="bad",
                variables=(VariableSpec("x", 10, 0),),
                modules=(
                    T1Module("m", "x", BoolLit(True), "add", IntLit(1)),
                    T1Module("m", "x", BoolLit(True), "add", IntLit(1)),
                ),
            ),
            "module targets unknown variable": Scenario(
                name="bad",
                variables=(VariableSpec("x", 10, 0),),
                modules=(T1Module("m", "y", BoolLit(True), "add", IntLit(1)),),
            ),
            "negative initial energy": Scenario(name="bad", initial_energy={"a": -1}),
            "unknown generator account": Scenario(
                name="bad", generators=(GeneratorSpec("g", "missing", 1),)
            ),
            "non-positive generator": Scenario(
                name="bad",
                initial_energy={"a": 1},
                generators=(GeneratorSpec("g", "a", 0),),
            ),
            "duplicate generator id": Scenario(
                name="bad",
                initial_energy={"a": 1},
                generators=(GeneratorSpec("g", "a", 1), GeneratorSpec("g", "a", 1)),
            ),
            "unknown protocol account": Scenario(
                name="bad", protocols=(ProtocolSpec("p", "missing", 1),)
            ),
            "zero protocol cost": Scenario(
                name="bad",
                initial_energy={"a": 1},
                protocols=(ProtocolSpec("p", "a", 0),),
            ),
            "negative protocol rate": Scenario(
                name="bad",
                initial_energy={"a": 1},
                protocols=(ProtocolSpec("p", "a", 1, max_increase=-1),),
            ),
            "duplicate protocol id": Scenario(
                name="bad",
                initial_energy={"a": 1},
                protocols=(ProtocolSpec("p", "a", 1), ProtocolSpec("p", "a", 1)),
            ),
        }
        for name, scenario in cases.items():
            with self.subTest(case=name):
                with self.assertRaises(OrdError):
                    Runtime(scenario)

    def test_dsl_scope_violations_fail_at_registration(self):
        peek = T1Module(
            "peek",
            "x",
            Compare(">", Var("other"), IntLit(0)),
            "add",
            IntLit(1),
        )
        scenario = Scenario(
            name="bad",
            variables=(VariableSpec("x", 10, 0), VariableSpec("other", 10, 0)),
            modules=(peek,),
        )
        with self.assertRaisesRegex(DslError, "not visible to this rule"):
            Runtime(scenario)

    def test_invalid_conflict_policy_is_rejected(self):
        with self.assertRaisesRegex(OrdError, "conflict_policy"):
            Runtime(defense_scenario(), conflict_policy="highest_level_wins")

    def test_invalid_cell_reads_and_account_reads(self):
        runtime = Runtime(one_cell(energy={"reserve": 4}))
        for invalid in (-1, 9, True, "0", 1.0):
            with self.subTest(cell=invalid):
                with self.assertRaises(OrdError):
                    runtime.cell(invalid)  # type: ignore[arg-type]
        with self.assertRaisesRegex(OrdError, "unknown energy account"):
            runtime.energy_balance("missing")


class AppointmentTests(unittest.TestCase):
    def scenario(self, *, module=None, appointments=None, limits=None):
        return Scenario(
            name="appointment",
            variables=(VariableSpec("x", 10, 0), VariableSpec("y", 10, 0)),
            modules=(
                T1Module("m", "x", BoolLit(True), "add", IntLit(1))
                if module is None
                else module,
            ),
            appointments=tuple(appointments or ()),
            limits=Limits() if limits is None else limits,
        )

    def test_target_mismatch_and_unknown_names_are_rejected(self):
        good = AppointmentSpec(0, "x", "m")
        wrong_target = T1Module("m", "y", BoolLit(True), "add", IntLit(1))
        cases = {
            "module target mismatch": self.scenario(module=wrong_target, appointments=(good,)),
            "unknown variable": self.scenario(appointments=(AppointmentSpec(0, "z", "m"),)),
            "unknown module": self.scenario(appointments=(AppointmentSpec(0, "x", "z"),)),
            "bad appointer": self.scenario(
                appointments=(AppointmentSpec(0, "x", "m", appointed_by="T2"),)
            ),
        }
        for name, scenario in cases.items():
            with self.subTest(case=name):
                with self.assertRaises(AppointmentError):
                    Runtime(scenario)

    def test_invalid_cells_are_reported_as_appointment_errors(self):
        for invalid in (-1, 9, True, "0"):
            with self.subTest(cell=invalid):
                scenario = self.scenario(appointments=(AppointmentSpec(invalid, "x", "m"),))
                with self.assertRaises(AppointmentError):
                    Runtime(scenario)

    def test_one_t1_per_variable_and_unique_binding_ids(self):
        duplicate_slot = self.scenario(
            appointments=(AppointmentSpec(0, "x", "m", binding_id="a"), AppointmentSpec(0, "x", "m", binding_id="b"))
        )
        with self.assertRaisesRegex(AppointmentError, "already has a T1 binding"):
            Runtime(duplicate_slot)

        mx = T1Module("mx", "x", BoolLit(True), "add", IntLit(1))
        my = T1Module("my", "y", BoolLit(True), "add", IntLit(1))
        duplicate_id = Scenario(
            name="ids",
            variables=(VariableSpec("x", 10, 0), VariableSpec("y", 10, 0)),
            modules=(mx, my),
            appointments=(
                AppointmentSpec(0, "x", "mx", binding_id="same"),
                AppointmentSpec(0, "y", "my", binding_id="same"),
            ),
        )
        with self.assertRaisesRegex(AppointmentError, "duplicate binding id"):
            Runtime(duplicate_id)

    def test_binding_count_is_capped_by_host_budget(self):
        two_bindings = (AppointmentSpec(0, "x", "m"), AppointmentSpec(1, "x", "m"))
        with self.assertRaisesRegex(BudgetError, "max_rules_per_tick is 1"):
            Runtime(self.scenario(appointments=two_bindings, limits=Limits(max_rules_per_tick=1)))
        runtime = Runtime(self.scenario(appointments=two_bindings[:1]))
        self.assertEqual(runtime.cell(0).variables["x"], 0)


class RuleExecutionTests(unittest.TestCase):
    def test_add_rule_writes_only_bound_cell_and_is_traced(self):
        runtime = Runtime(one_cell(cell=4, operand=IntLit(2), initial=1))
        self.assertEqual(runtime.cell(4).variables["x"], 1)
        runtime.step()
        for cell in range(9):
            self.assertEqual(runtime.cell(cell).variables["x"], 3 if cell == 4 else 1)
        self.assertEqual(dict(runtime.energy_balance()), {})
        self.assertEqual(runtime.stats()["rule_evaluations"], 1)
        self.assertEqual(runtime.stats()["rules_applied"], 1)
        self.assertEqual(runtime.stats()["rules_rejected"], 0)
        self.assertEqual(runtime.stats()["tick_visits"], 9)
        self.assertEqual(len(runtime.trace), 1)
        event = runtime.trace[0]
        self.assertEqual((event.seq, event.tick, event.kind), (1, 1, "rule.applied"))
        self.assertEqual(
            dict(event.data),
            {
                "cell": 4,
                "target": "x",
                "module": "m",
                "binding": "b",
                "appointed_by": "T4",
                "before": 1,
                "attempted": 3,
                "delta": 2,
                "after": 3,
                "exempt_from_t3": False,
            },
        )
        with self.assertRaises(TypeError):
            event.data["cell"] = 0  # type: ignore[index]

        runtime.step()
        self.assertEqual(runtime.cell(4).variables["x"], 5)
        self.assertEqual([event.seq for event in runtime.trace], [1, 2])
        self.assertEqual(runtime.stats()["rule_evaluations"], 2)
        self.assertEqual(runtime.stats()["rules_applied"], 2)

    def test_false_condition_is_evaluated_but_has_no_effect_or_reject_event(self):
        runtime = Runtime(
            one_cell(
                initial=1,
                condition=Compare("<", Var("x"), IntLit(1)),
                operand=IntLit(1),
            )
        )
        runtime.step(2)
        self.assertEqual(runtime.cell(0).variables["x"], 1)
        stats = runtime.stats()
        self.assertEqual(stats["rule_evaluations"], 2)
        self.assertEqual(stats["rules_applied"], 0)
        self.assertEqual(stats["rules_rejected"], 0)
        self.assertEqual(runtime.trace, ())

    def test_operand_reads_target_from_pre_evaluation_state(self):
        runtime = Runtime(
            one_cell(
                initial=2,
                condition=Compare("<", Var("x"), IntLit(100)),
                operand=BinOp("*", Var("x"), IntLit(2)),
                max_value=100,
            )
        )
        runtime.step(2)
        self.assertEqual(runtime.cell(0).variables["x"], 18)  # 2 -> 6 -> 18
        runtime.step(2)
        self.assertEqual(runtime.cell(0).variables["x"], 54)  # 18 -> 54 -> 162 rejected
        self.assertEqual(runtime.stats()["rule_evaluations"], 4)
        self.assertEqual(runtime.stats()["rules_applied"], 3)
        self.assertEqual(runtime.stats()["rules_rejected"], 1)
        rejected = runtime.trace[-1]
        self.assertEqual(rejected.kind, "rule.rejected")
        self.assertEqual(rejected.data["reason"], "out_of_range")
        self.assertEqual(rejected.data["attempted"], 162)

    def test_out_of_range_attempts_do_not_change_state(self):
        runtime = Runtime(one_cell(initial=2, max_value=3, operand=IntLit(2)))
        runtime.step()
        self.assertEqual(runtime.cell(0).variables["x"], 2)
        rejected = runtime.trace[-1]
        self.assertEqual((rejected.kind, rejected.tick), ("rule.rejected", 1))
        self.assertEqual(
            (rejected.data["before"], rejected.data["attempted"], rejected.data["delta"]),
            (2, 4, 2),
        )
        self.assertEqual(rejected.data["reason"], "out_of_range")

        negative = Runtime(one_cell(initial=0, operand=IntLit(-1)))
        negative.step()
        self.assertEqual(negative.cell(0).variables["x"], 0)
        self.assertEqual(negative.trace[-1].data["attempted"], -1)
        self.assertEqual(negative.trace[-1].data["reason"], "out_of_range")

    def test_set_operation_and_exact_cap(self):
        runtime = Runtime(one_cell(initial=2, operation="set", operand=IntLit(7), max_value=7))
        runtime.step(2)
        self.assertEqual(runtime.cell(0).variables["x"], 7)
        events = runtime.trace
        self.assertEqual([event.data["delta"] for event in events], [5, 0])
        self.assertEqual([event.data["after"] for event in events], [7, 7])
        self.assertEqual(runtime.stats()["rules_applied"], 2)


class EnergyAndProtocolTests(unittest.TestCase):
    def test_default_policy_freezes_while_funded_then_growth_resumes(self):
        runtime = Runtime(defense_scenario())
        expected_matter = [0, 0, 0, 1, 2, 3, 4]
        expected_reserve = [3, 2, 1, 2, 3, 4, 5]
        for tick in range(7):
            state = runtime.state_dict()
            with self.subTest(tick=tick):
                self.assertEqual(state["tick"], tick)
                self.assertEqual(state["energy"], {"reserve": expected_reserve[tick]})
                self.assertEqual(
                    [cell["variables"]["matter"] for cell in state["cells"]],
                    [expected_matter[tick]] * 9,
                )
                self.assertEqual(state["protocols"][0]["enabled"], tick <= 2)
            if tick < 6:
                runtime.step()

        self.assertEqual(runtime.stats()["rule_evaluations"], 54)
        self.assertEqual(runtime.stats()["rules_applied"], 36)
        self.assertEqual(runtime.stats()["rules_rejected"], 18)
        self.assertEqual(runtime.stats()["tick_visits"], 54)
        kinds = Counter(event.kind for event in runtime.trace)
        self.assertEqual(kinds["protocol.charged"], 2)
        self.assertEqual(kinds["protocol.lapsed"], 1)
        self.assertEqual(kinds["energy.generated"], 6)
        self.assertEqual(kinds["rule.rejected"], 18)
        self.assertEqual(kinds["rule.applied"], 36)
        lapsed = [event for event in runtime.trace if event.kind == "protocol.lapsed"]
        self.assertEqual(len(lapsed), 1)
        self.assertEqual(lapsed[0].tick, 3)
        self.assertEqual(lapsed[0].data["balance"], 1)
        self.assertEqual(lapsed[0].data["required"], 2)
        rejected = [event for event in runtime.trace if event.kind == "rule.rejected"]
        self.assertTrue(all(event.data["reason"] == "protocol_constraint" for event in rejected))
        self.assertEqual({event.data["protocol"] for event in rejected}, {"absolute_defence"})
        self.assertEqual({event.tick for event in rejected}, {1, 2})
        self.assertEqual(dict(runtime.energy_balance()), {"reserve": 5})

    def test_t4_appointee_exemption_bypasses_t3_but_not_lapse(self):
        runtime = Runtime(
            defense_scenario(conflict_policy=ConflictPolicy.T4_APPOINTEE_EXEMPT)
        )
        for tick in range(7):
            state = runtime.state_dict()
            with self.subTest(tick=tick):
                self.assertEqual(
                    [cell["variables"]["matter"] for cell in state["cells"]], [tick] * 9
                )
                self.assertEqual(state["energy"], {"reserve": [3, 2, 1, 2, 3, 4, 5][tick]})
                self.assertEqual(state["protocols"][0]["enabled"], tick <= 2)
            if tick < 6:
                runtime.step()
        stats = runtime.stats()
        self.assertEqual((stats["rule_evaluations"], stats["rules_applied"], stats["rules_rejected"]), (54, 54, 0))
        applied = [event for event in runtime.trace if event.kind == "rule.applied"]
        self.assertEqual(len(applied), 54)
        self.assertTrue(all(event.data["exempt_from_t3"] is True for event in applied))
        self.assertEqual(Counter(event.kind for event in runtime.trace)["protocol.lapsed"], 1)

    def test_t3_appointed_module_is_still_bound_by_t3_protocol(self):
        protocol = ProtocolSpec("freeze", "reserve", 1, max_increase=0, max_decrease=0)
        runtime = Runtime(
            one_cell(
                appointed_by="T3",
                energy={"reserve": 10},
                protocols=(protocol,),
                conflict_policy=ConflictPolicy.T4_APPOINTEE_EXEMPT,
            )
        )
        runtime.step(2)
        self.assertEqual(runtime.cell(0).variables["x"], 0)
        self.assertEqual(runtime.energy_balance("reserve"), 8)
        rejected = [event for event in runtime.trace if event.kind == "rule.rejected"]
        self.assertEqual(len(rejected), 2)
        self.assertTrue(all(event.data["reason"] == "protocol_constraint" for event in rejected))

    def test_decrease_limit_blocks_negative_delta(self):
        protocol = ProtocolSpec("freeze", "reserve", 1, max_increase=None, max_decrease=0)
        runtime = Runtime(
            one_cell(initial=5, operand=IntLit(-1), energy={"reserve": 10}, protocols=(protocol,))
        )
        runtime.step()
        self.assertEqual(runtime.cell(0).variables["x"], 5)
        rejected = runtime.trace[-1]
        self.assertEqual(rejected.kind, "rule.rejected")
        self.assertEqual((rejected.data["delta"], rejected.data["reason"]), (-1, "protocol_constraint"))
        self.assertEqual(runtime.energy_balance("reserve"), 9)

    def test_protocol_cannot_overdraw_and_failed_freeze_allows_rule(self):
        runtime = Runtime(
            one_cell(
                energy={"reserve": 1},
                protocols=(ProtocolSpec("too_expensive", "reserve", 2),),
            )
        )
        runtime.step()
        self.assertEqual(runtime.energy_balance("reserve"), 1)
        self.assertEqual(runtime.cell(0).variables["x"], 1)
        self.assertEqual([event.kind for event in runtime.trace], ["protocol.lapsed", "rule.applied"])
        self.assertEqual(runtime.trace[0].data["balance"], 1)
        runtime.step()
        self.assertEqual(runtime.energy_balance("reserve"), 1)
        self.assertEqual(runtime.cell(0).variables["x"], 2)
        self.assertEqual(Counter(event.kind for event in runtime.trace)["protocol.lapsed"], 1)

    def test_generator_runs_after_renewal_and_cannot_pay_same_tick_cost(self):
        runtime = Runtime(
            one_cell(
                energy={"reserve": 1},
                protocols=(ProtocolSpec("freeze", "reserve", 2),),
                generators=(GeneratorSpec("base", "reserve", 2),),
            )
        )
        runtime.step()
        self.assertEqual(runtime.energy_balance("reserve"), 3)
        self.assertEqual(runtime.cell(0).variables["x"], 1)
        self.assertEqual(
            [event.kind for event in runtime.trace], ["protocol.lapsed", "energy.generated", "rule.applied"]
        )
        generated = runtime.trace[1].data
        self.assertEqual((generated["balance_before"], generated["balance_after"]), (1, 3))
        runtime.step()
        # Lapse is permanent for this boot: Tick 2 does not charge the protocol
        # again, so the whole T4 generation is added to the existing reserve.
        self.assertEqual(runtime.energy_balance("reserve"), 5)
        self.assertEqual(runtime.cell(0).variables["x"], 2)
        self.assertEqual(Counter(event.kind for event in runtime.trace)["protocol.charged"], 0)
        self.assertEqual(Counter(event.kind for event in runtime.trace)["protocol.lapsed"], 1)

    def test_t4_growth_is_uniform_across_all_cells_after_lapse(self):
        runtime = Runtime(defense_scenario())
        runtime.step(6)
        matter = [runtime.cell(cell).variables["matter"] for cell in range(9)]
        self.assertEqual(matter, [4] * 9)


if __name__ == "__main__":
    unittest.main()
