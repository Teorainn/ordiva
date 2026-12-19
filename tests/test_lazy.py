import json
import unittest
from collections import Counter

from ordiva.core.dsl import IntLit, Limits
from ordiva.core.errors import OrdError
from ordiva.core.kernel import Runtime
from ordiva.core.presets import defense_scenario
from ordiva.core.scenario import ProtocolSpec
from tests.test_runtime import one_cell


class LazySemanticsTests(unittest.TestCase):
    def test_inactive_local_rules_are_not_evaluated_while_global_rules_advance(self):
        lazy = Runtime(defense_scenario(lazy=True))
        lazy.step(6)
        self.assertEqual(lazy.tick, 6)
        self.assertEqual(dict(lazy.energy_balance()), {"reserve": 5})
        self.assertEqual(lazy.stats()["rule_evaluations"], 0)
        self.assertEqual(lazy.stats()["tick_visits"], 0)
        kinds = Counter(event.kind for event in lazy.trace)
        self.assertEqual(kinds["protocol.charged"], 2)
        self.assertEqual(kinds["protocol.lapsed"], 1)
        self.assertEqual(kinds["energy.generated"], 6)
        self.assertEqual(kinds["rule.applied"], 0)
        self.assertEqual(kinds["rule.rejected"], 0)
        self.assertEqual(kinds["cell.catchup"], 0)

        first = lazy.cell(0)
        self.assertEqual(dict(first.variables), {"matter": 4})
        stats = lazy.stats()
        self.assertEqual(stats["rule_evaluations"], 6)
        self.assertEqual(stats["evaluations_by_cell"], [6] + [0] * 8)
        self.assertEqual(stats["rules_applied"], 4)
        self.assertEqual(stats["rules_rejected"], 2)
        self.assertEqual(stats["tick_visits"], 6)
        catchups = [event for event in lazy.trace if event.kind == "cell.catchup"]
        self.assertEqual(len(catchups), 1)
        self.assertEqual(
            dict(catchups[0].data), {"cell": 0, "from_tick": 0, "to_tick": 6}
        )
        rejected = [event for event in lazy.trace if event.kind == "rule.rejected"]
        # There is one module in one cell, so constraints reject at Ticks 1 and 2.
        self.assertEqual([event.tick for event in rejected], [1, 2])

        before_repeat = lazy.stats()
        trace_length = len(lazy.trace)
        self.assertEqual(dict(lazy.cell(0).variables), {"matter": 4})
        self.assertEqual(lazy.stats(), before_repeat)
        self.assertEqual(len(lazy.trace), trace_length)

    def test_catch_up_uses_historical_protocol_charge_after_lapse(self):
        lazy = Runtime(defense_scenario(lazy=True))
        lazy.step(10)
        snapshot = lazy.cell(0)
        # Ticks 1 and 2 were frozen.  The protocol was inactive at Ticks 3..9,
        # and before its local catch-up at Tick 10.  Eight increments therefore apply.
        self.assertEqual(dict(snapshot.variables), {"matter": 8})
        stats_before_materializing_rest = lazy.stats()
        self.assertEqual(stats_before_materializing_rest["rule_evaluations"], 10)
        self.assertEqual(stats_before_materializing_rest["evaluations_by_cell"][0], 10)
        self.assertEqual(sum(stats_before_materializing_rest["evaluations_by_cell"][1:]), 0)
        self.assertEqual(dict(lazy.energy_balance()), {"reserve": 9})

        eager = Runtime(defense_scenario(lazy=False))
        eager.step(10)
        self.assertEqual(lazy.digest(), eager.digest())
        self.assertEqual(lazy.stats()["rule_evaluations"], 90)
        self.assertEqual(eager.stats()["rule_evaluations"], 90)
        final_lazy_state = lazy.state_dict()
        eager_state = eager.state_dict()
        self.assertEqual(final_lazy_state, eager_state)
        self.assertEqual(
            [cell["variables"]["matter"] for cell in final_lazy_state["cells"]], [8] * 9
        )
        self.assertFalse(final_lazy_state["protocols"][0]["enabled"])

    def test_materialize_all_and_digest_are_idempotent(self):
        lazy = Runtime(defense_scenario(lazy=True))
        lazy.step(7)
        first = lazy.materialize_all()
        self.assertEqual([snapshot.variables["matter"] for snapshot in first], [5] * 9)
        stats = lazy.stats()
        self.assertEqual(stats["rule_evaluations"], 63)
        self.assertEqual(stats["tick_visits"], 63)
        trace_length = len(lazy.trace)
        self.assertEqual(len([e for e in lazy.trace if e.kind == "cell.catchup"]), 9)

        second = lazy.materialize_all()
        self.assertEqual(second, first)
        self.assertEqual(lazy.stats(), stats)
        self.assertEqual(len(lazy.trace), trace_length)
        digest = lazy.digest()
        self.assertEqual(lazy.digest(), digest)
        self.assertEqual(lazy.stats(), stats)
        eager = Runtime(defense_scenario(lazy=False))
        eager.step(7)
        self.assertEqual(digest, eager.digest())
        self.assertEqual(eager.stats(), stats)

    def test_activate_catches_up_missed_ticks_then_only_runs_while_active(self):
        lazy = Runtime(defense_scenario(lazy=True))
        lazy.step()
        self.assertEqual(lazy.stats()["rule_evaluations"], 0)
        self.assertEqual(dict(lazy.cell(0).variables), {"matter": 0})
        self.assertEqual(lazy.stats()["rule_evaluations"], 1)

        # Observing the cell at Tick 1 did not subscribe it to future Ticks.
        lazy.step()
        self.assertEqual(lazy.tick, 2)
        self.assertEqual(lazy.stats()["rule_evaluations"], 1)
        self.assertEqual(dict(lazy.cell(0).variables), {"matter": 0})
        self.assertEqual(lazy.stats()["rule_evaluations"], 2)

        # One call can keep the supplied cells active for each Tick it advances.
        lazy.step(8, activate=[0, 8])
        stats = lazy.stats()
        # Cell 8 was first active at Tick 3, so that one call also catches up its
        # missed Ticks 1 and 2.  Cell 0 already materialized Ticks 1 and 2.
        self.assertEqual(stats["rule_evaluations"], 20)  # cell0: 10; cell8: 10
        self.assertEqual(stats["evaluations_by_cell"][0], 10)
        self.assertEqual(stats["evaluations_by_cell"][8], 10)
        self.assertEqual(stats["evaluations_by_cell"][1], 0)
        self.assertEqual(lazy.cell(0).variables["matter"], 8)
        self.assertEqual(lazy.cell(8).variables["matter"], 8)
        # Reading cell 1 now catches up its ten Ticks, but not twice.
        self.assertEqual(lazy.cell(1).variables["matter"], 8)
        self.assertEqual(lazy.stats()["rule_evaluations"], 30)
        self.assertEqual(dict(lazy.energy_balance()), {"reserve": 9})

    def test_eager_and_lazy_match_under_an_activation_schedule(self):
        ticks = 20
        eager = Runtime(defense_scenario(lazy=False))
        eager.step(ticks)
        lazy = Runtime(defense_scenario(lazy=True))
        for tick in range(1, ticks + 1):
            lazy.step(activate=[0] if tick >= 11 else [])
        self.assertEqual(lazy.stats()["rule_evaluations"], 20)
        self.assertEqual(eager.stats()["rule_evaluations"], 180)
        self.assertEqual(lazy.cell(0).variables["matter"], 18)
        lazy_digest = lazy.digest()
        self.assertEqual(lazy_digest, eager.digest())
        self.assertEqual(lazy.state_dict(), eager.state_dict())
        self.assertEqual(lazy.stats(), eager.stats())
        # Cell 0 activated every Tick from 11, so only its first activation
        # replayed missed Ticks.  The other eight cells each catch up once when
        # materialized.  Consecutive one-Tick activations are not catch-ups.
        lazy_kinds = Counter(event.kind for event in lazy.trace)
        self.assertEqual(lazy_kinds["cell.catchup"], 9)
        self.assertEqual(
            lazy_kinds - Counter({"cell.catchup": 9}), Counter(event.kind for event in eager.trace)
        )
        self.assertEqual(Counter(event.kind for event in eager.trace)["cell.catchup"], 0)

    def test_invalid_step_arguments_fail_before_any_state_changes(self):
        lazy = Runtime(defense_scenario(lazy=True))
        for bad in (5, "0", [9], [-1], [True], ["0"]):
            with self.subTest(activate=bad):
                with self.assertRaises(OrdError):
                    lazy.step(activate=bad)  # type: ignore[arg-type]
        for bad in (0, -1, True, "1", 1.0):
            with self.subTest(ticks=bad):
                with self.assertRaises(OrdError):
                    lazy.step(bad)  # type: ignore[arg-type]
        self.assertEqual(lazy.tick, 0)
        self.assertEqual(dict(lazy.energy_balance()), {"reserve": 3})
        self.assertEqual(lazy.stats()["rule_evaluations"], 0)
        self.assertEqual(lazy.trace, ())

    def test_eager_runtime_rejects_activation_argument_atomically(self):
        runtime = Runtime(one_cell())
        with self.assertRaisesRegex(OrdError, "only meaningful for a lazy Runtime"):
            runtime.step(activate=[0])
        self.assertEqual(runtime.tick, 0)
        self.assertEqual(runtime.stats()["rule_evaluations"], 0)
        self.assertEqual(runtime.cell(0).variables["x"], 0)


if __name__ == "__main__":
    unittest.main()
