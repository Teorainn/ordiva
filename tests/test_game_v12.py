import unittest

from ordiva.game.engine import WorldEngine
from ordiva.game.presets import collector_card
from ordiva.game.views import player_view


class TutorialEconomyTests(unittest.TestCase):
    def setUp(self):
        self.engine = WorldEngine.new_world(mode="tutorial")

    def view(self):
        return player_view(self.engine, "owner")

    def test_initial_balances_are_visible_and_playable(self):
        view = self.view()
        unit = view["units"]["u.1"]
        t3 = view["t3s"]["t3.alpha"]

        self.assertEqual(unit["wallet"], 8)
        self.assertEqual(t3["core_credit"], 100)
        self.assertEqual(t3["account"], 0)
        self.assertEqual(view["inventories"]["cell:2,4"]["credit"], 100)
        self.assertEqual(view["inventories"]["cell:2,2"]["credit"], 200)
        self.assertEqual(view["sources"][0]["available"], 200)

    def test_default_card_completes_two_deliveries_and_refills(self):
        self.engine.advance_tick()  # 1: move toward the source
        for _ in range(6):
            self.engine.advance_tick()

        view = self.view()
        self.assertEqual(view["tick"], 7)
        self.assertEqual(view["units"]["u.1"]["wallet"], 2)
        self.assertEqual(view["units"]["u.1"]["cargo"], {})
        self.assertEqual(view["t3s"]["t3.alpha"]["core_credit"], 150)
        self.assertEqual(view["sources"][0]["available"], 150)

        self.engine.advance_tick()  # 8: top up at the core by 6, costing 1
        view = self.view()
        self.assertEqual(view["units"]["u.1"]["wallet"], 8)
        self.assertEqual(view["t3s"]["t3.alpha"]["core_credit"], 143)

        for _ in range(7):
            self.engine.advance_tick()
        view = self.view()
        self.assertEqual(view["tick"], 15)
        self.assertEqual(view["units"]["u.1"]["wallet"], 2)
        self.assertEqual(view["units"]["u.1"]["cargo"], {})
        self.assertEqual(view["t3s"]["t3.alpha"]["core_credit"], 193)
        # The observed source also pays its ten-tick cycle (+2) by tick 15.
        self.assertEqual(view["sources"][0]["available"], 102)
        self.assertEqual(self.engine.last_error, None)

    def test_collector_builder_and_generated_cards_share_the_refill_rule(self):
        card = collector_card(threshold=30, card_id="test.generated")
        actions = [rule["then"][0] for rule in card["rules"]]
        self.assertEqual(actions[0], "deliver")
        self.assertEqual(actions[2], "replenish_wallet")
        self.assertIn("begin_return", actions)
        self.assertIn("gather_once", actions)

    def test_upkeep_is_only_charged_for_enabled_defense(self):
        self.engine.advance_tick()
        t3 = self.engine.world["t3s"]["t3.alpha"]
        self.assertTrue(t3["active"])
        self.assertFalse(t3["disabled"])
        self.assertEqual(self.engine.world["t3_accounts"]["t3.alpha"]["credit"], 0)

        # Funding 4 costs 5 including the action fee. One tick consumes two;
        # the next insufficient tick lapses defense without disabling the T3.
        funded = self.engine.fund_defense("t3.alpha", 4)
        self.assertEqual(funded["ground"], 95)
        self.engine.set_defense("t3.alpha", enabled=True)
        self.assertTrue(self.engine.world["t3s"]["t3.alpha"]["defense_active"])
        self.engine.advance_tick()
        t3 = self.engine.world["t3s"]["t3.alpha"]
        self.assertEqual(self.engine.world["t3_accounts"]["t3.alpha"]["credit"], 2)
        self.assertTrue(t3["defense_active"])
        self.engine.advance_tick()
        t3 = self.engine.world["t3s"]["t3.alpha"]
        self.assertEqual(self.engine.world["t3_accounts"]["t3.alpha"]["credit"], 0)
        self.assertTrue(t3["defense_active"])  # this period's fee was paid
        self.engine.advance_tick()
        t3 = self.engine.world["t3s"]["t3.alpha"]
        self.assertFalse(t3["defense_active"])
        self.assertTrue(t3["active"])
        self.assertFalse(t3["disabled"])
        self.assertIn("防御维护费不足", t3["defense_reason"])


if __name__ == "__main__":
    unittest.main()
