import io
import json
import unittest
from contextlib import redirect_stdout

from ordiva.cli import main as cli_main
from ordiva.sim import gui
from ordiva.sim.runtime import create_colony, load_colony
from tests import workspace_tmpdir


class ColonyCliTests(unittest.TestCase):
    def _run(self, *args: str) -> str:
        output = io.StringIO()
        with redirect_stdout(output):
            code = cli_main(["colony", *args])
        self.assertEqual(code, 0)
        return output.getvalue()

    def test_json_is_a_real_run_with_newest_first_events(self):
        payload = json.loads(self._run("--ticks", "23", "--json"))
        snap, events = payload["snapshot"], payload["events"]
        self.assertEqual(snap["tick"], 23)
        self.assertEqual(len(snap["creeps"]), 3)
        self.assertEqual(snap["base"]["credit"], 6)
        self.assertEqual(snap["economy"]["delivered_total"], 6)
        self.assertEqual(snap["economy"]["global_credit"], 102)
        self.assertGreaterEqual(events[0]["tick"], events[-1]["tick"])
        self.assertLessEqual(events[0]["tick"], snap["tick"])
        self.assertEqual(events[0]["kind"], "deliver")

    def test_trace_shows_the_production_delivery_cycle_in_text(self):
        text = self._run("--ticks", "25", "--trace")
        self.assertIn("Tick 25", text)
        self.assertIn("spawn", text)
        self.assertIn("assign", text)
        self.assertIn("harvest", text)
        self.assertIn("return", text)
        self.assertIn("deliver", text)
        self.assertLess(text.index("deliver"), text.rindex("spawn"))

    def test_save_then_resume_continues_the_same_world(self):
        with workspace_tmpdir() as tmp:
            path = tmp / "colony.json"
            saved_text = self._run("--ticks", "25", "--save", str(path))
            self.assertIn("Saved world data", saved_text)
            restored = load_colony(path)
            expected = create_colony()
            expected.advance(25)
            self.assertEqual(restored.snapshot(), expected.snapshot())
            payload = json.loads(self._run("--load", str(path), "--ticks", "11", "--json"))
            self.assertEqual(payload["snapshot"]["tick"], 36)
            self.assertEqual(len(payload["snapshot"]["creeps"]), 4)
            self.assertGreater(payload["snapshot"]["economy"]["harvested_total"], 18)
            # Loading without --ticks inspects without advancing or rewriting the world.
            paused = json.loads(self._run("--load", str(path), "--json"))
            self.assertEqual(paused["snapshot"], restored.snapshot())
            self.assertEqual(paused["events"], [])


class ColonyViewTests(unittest.TestCase):
    def setUp(self):
        self.colony = create_colony()
        self.colony.advance(15)
        self.snap = self.colony.snapshot()

    def test_header_reports_the_same_tick_and_link_context(self):
        header = gui._topbar(self.snap, False, lab_available=True)
        self.assertIn("TICK 015", header)
        self.assertIn('href="/"', header)
        self.assertIn("RUNTIME ONLINE", header)
        self.assertIn("AUTOPLAY RUNNING", gui._topbar(self.snap, True, lab_available=False))
        self.assertNotIn('href="/"', gui._topbar(self.snap, False, lab_available=False))

    def test_kpis_render_controller_and_base_accounts_separately(self):
        cards = gui._kpis(self.snap)
        self.assertIn("CONTROLLER", cards)
        self.assertIn("BASE VAULT", cards)
        self.assertIn("GLOBAL CREDIT", cards)
        self.assertIn("fleet 3 / 4", cards)
        self.assertIn("HARVESTED", cards)
        self.assertIn("issued 126", cards)
        self.assertIn("burned 24", cards)

    def test_tile_markup_comes_from_real_positions_stock_and_states(self):
        base_x, base_y = self.snap["base"]["x"], self.snap["base"]["y"]
        self.assertIn("base-mark", gui._tile_html(self.snap, base_x, base_y, None))
        node = self.snap["resources"][0]
        node_html = gui._tile_html(self.snap, node["x"], node["y"], None)
        self.assertIn('class="node-mark', node_html)
        self.assertIn(f'node-credit">{node["credit"]}<', node_html)
        empty = next((x, y) for x in range(16) for y in range(16) if (x, y) not in {(base_x, base_y), *[(r["x"], r["y"]) for r in self.snap["resources"]], *[(c["x"], c["y"]) for c in self.snap["creeps"]]})
        self.assertNotIn("base-mark", gui._tile_html(self.snap, *empty, None))
        self.assertNotIn("node-mark", gui._tile_html(self.snap, *empty, None))
        creep = self.snap["creeps"][0]
        self.assertIn(f'creep-dot {gui._STATE_CLASS[creep["state"]]}', gui._tile_html(self.snap, creep["x"], creep["y"], None))

    def test_creep_inspector_shows_identity_cargo_and_current_task(self):
        creep = self.snap["creeps"][0]
        html = gui._inspector_html(self.snap, creep["id"])
        self.assertIn(creep["id"], html)
        self.assertIn("creep-001", html)
        self.assertIn("RETURNING", html)
        self.assertIn("CARGO", html)
        self.assertIn("6</", html)
        self.assertIn("CURRENT TASK", html)
        self.assertIn("Base → (8, 8)", html)
        self.assertIn(self.snap["controller"]["id"], html)

    def test_every_entity_kind_has_an_inspector(self):
        for kind, entity in [
            ("controller", self.snap["controller"]),
            ("base", self.snap["base"]),
            ("resource", self.snap["resources"][0]),
            ("creep", self.snap["creeps"][-1]),
        ]:
            with self.subTest(kind=kind):
                html = gui._inspector_html(self.snap, entity["id"])
                self.assertIn(entity["id"], html)
                self.assertIn("UUID", html)
                self.assertNotIn("this tile holds", html.lower())
        empty = gui._inspector_html(self.snap, None, (0, 0))
        self.assertIn("Sector (0, 0)", empty)
        self.assertIn("holds no entity", empty)

    def test_feed_is_newest_first_and_labels_real_event_kinds(self):
        events = self.colony.events(60)
        feed = gui._feed_html(self.snap, events, len(self.colony.trace))
        self.assertIn("HARVESTED", feed)
        self.assertIn("RETURNING", feed)
        self.assertIn("ASSIGNED", feed)
        self.assertIn("SPAWNED", feed)
        self.assertLess(feed.index("RETURNING"), feed.index("SPAWNED"))
        self.assertIn(f"OF {len(self.colony.trace)} RECORDED", feed)
        quiet = gui._feed_html(create_colony().snapshot(), [], 0)
        self.assertIn("The colony is waiting.", quiet)

    def test_roster_rows_use_real_names_and_states(self):
        creep = self.snap["creeps"][-1]
        row = gui._roster_row_html("creep", creep)
        self.assertIn(creep["name"], row)
        self.assertIn(gui._STATE_COLOR[creep["state"]], row)
        self.assertIn("STOCK", gui._roster_row_html("resource", self.snap["resources"][0]))


if __name__ == "__main__":
    unittest.main()
