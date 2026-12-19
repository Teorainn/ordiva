import unittest

from ordiva.console.session import (
    PRESET_ORDER,
    PRESETS,
    WorldSession,
    describe_event,
    format_bool_expr,
    format_int_expr,
    format_module_action,
    format_module_condition,
)
from ordiva.core.errors import OrdError
from ordiva.core.kernel import TraceEvent


class ConsoleSessionTests(unittest.TestCase):
    def test_initial_state_is_a_non_activating_preview(self):
        session = WorldSession()
        self.assertEqual(session.preset_id, "defense")
        self.assertEqual(list(PRESETS), list(PRESET_ORDER))
        self.assertEqual(session.tick, 0)
        self.assertEqual(session.selected_cell, 0)
        self.assertEqual(session.awake, set())
        self.assertEqual(session.energy_accounts, {"reserve": 3})
        self.assertEqual(session.energy_history, [{"reserve": 3}])
        self.assertEqual(session.stats()["rule_evaluations"], 0)
        preview = session.preview(0)
        self.assertEqual(dict(preview.variables), {"matter": 0})
        self.assertEqual(preview.pending_ticks, 0)
        self.assertEqual(session.preview(1), session.runtime.peek_cell(1))
        self.assertEqual(session.stats()["rule_evaluations"], 0)

    def test_defense_preset_records_blocked_then_lapsed_growth(self):
        session = WorldSession()
        session.step(1)
        self.assertEqual(session.tick, 1)
        self.assertEqual(session.energy_accounts, {"reserve": 2})
        self.assertTrue(all(protocol.enabled for protocol in session.protocols()))
        self.assertEqual(session.stats()["rule_evaluations"], 9)
        self.assertEqual(session.stats()["rules_applied"], 0)
        self.assertEqual(session.stats()["rules_rejected"], 9)
        self.assertEqual({dict(session.preview(cell).variables)["matter"] for cell in range(9)}, {0})
        rejected = next(event for event in reversed(session.runtime.trace) if event.kind == "rule.rejected")
        view = describe_event(rejected)
        self.assertEqual((view.label, view.tone), ("T1 BLOCKED", "blocked"))
        self.assertIn("absolute_defence", view.message)

        session.step(5)
        self.assertEqual(session.tick, 6)
        self.assertEqual(session.energy_accounts, {"reserve": 5})
        self.assertFalse(any(protocol.enabled for protocol in session.protocols()))
        self.assertEqual(session.stats()["rule_evaluations"], 54)
        self.assertEqual(session.stats()["rules_applied"], 36)
        self.assertEqual(session.stats()["rules_rejected"], 18)
        self.assertEqual({dict(session.preview(cell).variables)["matter"] for cell in range(9)}, {4})
        self.assertEqual([point["reserve"] for point in session.energy_history], [3, 2, 1, 2, 3, 4, 5])
        applied = next(event for event in reversed(session.runtime.trace) if event.kind == "rule.applied")
        view = describe_event(applied)
        self.assertEqual((view.label, view.tone), ("T1 APPLIED", "applied"))
        self.assertIn("4 [+1]", view.message)
        lapsed = next(event for event in session.events() if event.kind == "protocol.lapsed")
        self.assertEqual(lapsed.label, "T3 LAPSED")
        self.assertEqual(lapsed.tone, "alert")

    def test_exemption_still_charges_t3_and_marks_applied_events(self):
        session = WorldSession("exempt")
        self.assertEqual(session.policy, "t4_appointee_exempt")
        session.step(1)
        self.assertEqual(session.energy_accounts, {"reserve": 2})
        self.assertTrue(all(protocol.enabled for protocol in session.protocols()))
        self.assertEqual(
            (session.stats()["rule_evaluations"], session.stats()["rules_applied"], session.stats()["rules_rejected"]),
            (9, 9, 0),
        )
        self.assertEqual({dict(session.preview(cell).variables)["matter"] for cell in range(9)}, {1})
        event = next(event for event in reversed(session.runtime.trace) if event.kind == "rule.applied")
        self.assertTrue(event.data["exempt_from_t3"])
        view = describe_event(event)
        self.assertEqual(view.label, "T1 APPLIED")
        self.assertEqual(view.tone, "applied")
        self.assertIn("T4 exempt from T3", view.message)
        session.step(5)
        self.assertEqual(session.energy_accounts, {"reserve": 5})
        self.assertFalse(any(protocol.enabled for protocol in session.protocols()))
        self.assertEqual(session.stats()["rules_applied"], 54)
        self.assertEqual({dict(session.preview(cell).variables)["matter"] for cell in range(9)}, {6})

    def test_lazy_session_computes_only_observed_or_awake_cells(self):
        session = WorldSession("lazy")
        self.assertTrue(session.lazy)
        session.step(1)
        self.assertEqual(session.tick, 1)
        self.assertEqual(session.energy_accounts, {"reserve": 2})
        self.assertEqual(session.stats()["rule_evaluations"], 0)
        pending = session.preview(0)
        self.assertEqual((dict(pending.variables)["matter"], pending.pending_ticks), (0, 1))

        observed = session.observe(4)
        self.assertEqual(session.selected_cell, 4)
        self.assertEqual((observed.pending_ticks, dict(observed.variables)["matter"]), (0, 0))
        self.assertEqual(session.preview(0).pending_ticks, 1)
        self.assertEqual(session.stats()["rule_evaluations"], 1)
        self.assertEqual(session.stats()["rules_rejected"], 1)

        self.assertTrue(session.toggle_awake(4))
        session.step(1)
        self.assertEqual(session.stats()["rule_evaluations"], 2)
        self.assertEqual(session.preview(4).pending_ticks, 0)
        self.assertEqual(session.preview(0).pending_ticks, 2)
        session.step(5)
        self.assertEqual(session.tick, 7)
        self.assertEqual(session.energy_accounts, {"reserve": 6})
        self.assertFalse(any(protocol.enabled for protocol in session.protocols()))
        awake = session.preview(4)
        self.assertEqual((awake.pending_ticks, dict(awake.variables)["matter"], awake.last_synced_tick), (0, 5, 7))
        self.assertEqual(session.preview(0).pending_ticks, 7)
        self.assertEqual(session.stats()["rule_evaluations"], 7)
        self.assertEqual(session.stats()["rules_applied"], 5)
        self.assertEqual(session.stats()["rules_rejected"], 2)
        self.assertEqual({session.preview(cell).pending_ticks for cell in range(9) if cell != 4}, {7})

        caught_up = session.observe(0)
        self.assertEqual((caught_up.pending_ticks, dict(caught_up.variables)["matter"]), (0, 5))
        self.assertEqual(session.stats()["rule_evaluations"], 14)
        self.assertEqual(session.stats()["rules_applied"], 10)
        self.assertEqual(session.stats()["rules_rejected"], 4)

        self.assertFalse(session.toggle_awake(4))
        session.step(1)
        self.assertEqual(session.stats()["rule_evaluations"], 14)
        self.assertEqual(session.preview(0).pending_ticks, 1)
        self.assertEqual(dict(session.preview(0).variables)["matter"], 5)
        self.assertEqual(session.preview(4).pending_ticks, 1)

    def test_reset_switches_preset_and_clears_transient_state(self):
        session = WorldSession("lazy")
        session.observe(3)
        session.toggle_awake(3)
        session.step(2)
        session.reset("exempt")
        self.assertEqual(session.preset_id, "exempt")
        self.assertEqual(session.tick, 0)
        self.assertEqual(session.selected_cell, 0)
        self.assertEqual(session.awake, set())
        self.assertEqual(session.energy_history, [{"reserve": 3}])
        self.assertEqual(session.stats()["rule_evaluations"], 0)
        with self.assertRaises(OrdError):
            session.reset("not-a-preset")

    def test_trace_is_bounded_only_in_the_slide_not_in_the_runtime(self):
        session = WorldSession()
        session.step(20)
        total = len(session.runtime.trace)
        self.assertGreater(total, 80)
        views = session.events(limit=80)
        self.assertEqual(len(views), 80)
        self.assertEqual([view.seq for view in views], list(range(total, total - 80, -1)))
        self.assertEqual(len(session.events()), total)

    def test_describes_non_rule_events_used_by_the_console(self):
        charged = TraceEvent(1, 1, "protocol.charged", {"protocol": "p", "account": "reserve", "amount": 2, "balance_before": 3, "balance_after": 1})
        generated = TraceEvent(2, 1, "energy.generated", {"generator": "g", "account": "reserve", "amount": 1, "balance_before": 1, "balance_after": 2})
        lapsed = TraceEvent(3, 3, "protocol.lapsed", {"protocol": "p", "account": "reserve", "required": 2, "balance": 1})
        catchup = TraceEvent(4, 7, "cell.catchup", {"cell": 4, "from_tick": 0, "to_tick": 7})
        self.assertEqual((describe_event(charged).tone, describe_event(charged).label), ("protocol", "T3 CHARGED"))
        self.assertEqual((describe_event(generated).tone, describe_event(generated).label), ("energy", "T4 ENERGY"))
        self.assertEqual(describe_event(lapsed).tone, "alert")
        self.assertIn("protection ended", describe_event(lapsed).message)
        self.assertEqual((describe_event(catchup).tone, describe_event(catchup).label), ("lazy", "LAZY REPLAY"))

    def test_dsl_formatting_is_readable_and_parenthesized(self):
        session = WorldSession()
        module = session.runtime.scenario.modules[0]
        self.assertEqual(format_bool_expr(module.condition), "matter < 100")
        self.assertEqual(format_int_expr(module.operand), "1")
        self.assertEqual(format_module_condition(module), "when matter < 100")
        self.assertEqual(format_module_action(module), "matter += 1")


if __name__ == "__main__":
    unittest.main()
