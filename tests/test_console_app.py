import unittest

from ordiva.console.app import (
    _CSS,
    _cell_status,
    _feed,
    _kpis,
    _tile_inner,
    _tone_class,
    icon,
)
from ordiva.console.session import WorldSession


class ConsolePresentationTests(unittest.TestCase):
    def test_icons_are_inline_svg_without_external_assets(self):
        for name in ("clock", "energy", "shield", "cpu", "terminal", "wake"):
            markup = icon(name, 15)
            self.assertTrue(markup.startswith("<svg "))
            self.assertIn('aria-hidden="true"', markup)
            self.assertNotIn("http", markup)
        with self.assertRaises(KeyError):
            icon("does-not-exist")

    def test_initial_kpis_render_without_requiring_energy_history_points(self):
        # Regression: history stores account dictionaries, not bare integers.
        session = WorldSession()
        markup = _kpis(session)
        self.assertIn("WORLD CLOCK", markup)
        self.assertIn('class="kpi-value">00<span', markup)
        self.assertIn("3<span", markup)
        self.assertIn("ACTIVE", markup)
        self.assertIn("planned flow", markup)
        self.assertIn("applied 0", markup)
        self.assertIn("rejected 0", markup)
        self.assertIn('<svg class="spark"', markup)
        self.assertIn('aria-label="Energy balance trend"', markup)

    def test_kpis_render_history_sparkline_and_lapsed_protocol(self):
        session = WorldSession()
        session.step(6)
        markup = _kpis(session)
        self.assertIn(">06<span", markup)
        self.assertIn(">5<span", markup)
        self.assertIn("LAPSED", markup)
        self.assertIn("UNFUNDED", markup)
        self.assertIn("applied 36", markup)
        self.assertIn("rejected 18", markup)
        self.assertIn("live flow", markup)
        self.assertIn("<polyline", markup)
        self.assertIn("T3 −4", markup)
        self.assertIn("T4 +6", markup)

    def test_cell_status_is_derived_from_evidence_not_redraw_side_effects(self):
        eager = WorldSession()
        self.assertEqual(_cell_status(eager, 0), ("READY", "idle"))
        eager.step(1)
        self.assertEqual(_cell_status(eager, 0), ("BLOCKED", "blocked"))
        eager.step(5)
        self.assertEqual(_cell_status(eager, 0), ("APPLIED +1", "applied"))
        self.assertEqual(eager.stats()["rule_evaluations"], 54)

        exempt = WorldSession("exempt")
        exempt.step(1)
        self.assertEqual(_cell_status(exempt, 0), ("EXEMPT +1", "exempt"))
        tile = _tile_inner(exempt, 0, *_cell_status(exempt, 0))
        self.assertIn("EXEMPT +1", tile)
        self.assertIn("T1 · grow", tile)
        self.assertIn("+1", tile)

        lazy = WorldSession("lazy")
        self.assertEqual(_cell_status(lazy, 0), ("SLEEPING", "idle"))
        lazy.step(1)
        self.assertEqual(lazy.stats()["rule_evaluations"], 0)
        self.assertEqual(_cell_status(lazy, 0), ("STALE −1", "stale"))
        lazy.observe(4)
        self.assertEqual(_cell_status(lazy, 4), ("BLOCKED", "blocked"))
        self.assertEqual(_cell_status(lazy, 0), ("STALE −1", "stale"))
        tile = _tile_inner(lazy, 4, *_cell_status(lazy, 4))
        self.assertIn("BLOCKED", tile)
        self.assertIn(">0<span", tile)
        self.assertIn("T1 · grow", tile)

    def test_feed_renders_latest_eighty_events_for_a_long_trace(self):
        session = WorldSession()
        session.step(30)
        total = len(session.runtime.trace)
        self.assertGreater(total, 80)
        markup = _feed(session)
        self.assertEqual(markup.count('class="event-row '), 80)
        self.assertIn(f"LATEST 80 / {total} EVENTS", markup)
        self.assertIn("NEWEST FIRST", markup)
        self.assertIn("feed-list", markup)
        self.assertNotIn("The world is quiet.", markup)
        self.assertIn("The world is quiet.", _feed(WorldSession()))

    def test_feed_panel_has_a_desktop_height_cap(self):
        # Regression: unbounded feed growth stretched every map tile vertically.
        compact = "".join(_CSS.split())
        self.assertIn(".feed-panel{max-height:560px;}", compact)
        self.assertIn(".feed-list{flex:1;min-height:0;overflow-y:auto;", compact)
        self.assertIn(".feed-list{max-height:420px;}", compact)

    def test_tone_mapping_covers_every_event_family(self):
        self.assertEqual(_tone_class("applied"), "t-applied")
        self.assertEqual(_tone_class("blocked"), "t-blocked")
        self.assertEqual(_tone_class("warning"), "t-blocked")
        self.assertEqual(_tone_class("exempt"), "t-exempt")
        self.assertEqual(_tone_class("stale"), "t-stale")
        self.assertEqual(_tone_class("awake"), "t-awake")
        self.assertEqual(_tone_class("lazy"), "t-lazy")
        self.assertEqual(_tone_class("unknown"), "t-neutral")


if __name__ == "__main__":
    unittest.main()
