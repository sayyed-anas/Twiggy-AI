import asyncio
from unittest.mock import patch
import tempfile
import unittest
import commerce as core
import agent, tools
from app import register

REQUEST = "Order something spicy under ₹300 that arrives in 30 minutes, no peanuts, I am vegetarian."

class SearchTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(core,"DB",tmp+"/search.db"))
        core.init()

    def user(self,city):
        register(core.Profile(city=city))
        with core.transaction() as db:
            core.actor.set(db.execute("SELECT id FROM users ORDER BY rowid DESC").fetchone()[0])
        self.state = {}

    def ask(self,text):
        async def emit(*args): pass
        return asyncio.run(agent.respond(text,self.state,emit))

    def test_all_six(self):
        with patch.object(agent,"interpret",side_effect=AssertionError("unnecessary planner")):
            for city in core.centers:
                self.user(city)
                self.assertEqual(self.ask(REQUEST)[0],"preview")
                item = tools.view_cart().items[0]
                self.assertLess(item.price,300)
                self.assertLessEqual(item.eta,30)
                self.assertGreaterEqual(item.spice_level,4)
                self.assertEqual(item.veg_type,"veg")
                self.assertNotIn("peanut",item.allergens)

    def test_replace_only_on_request(self):
        self.user("Bengaluru")
        tools.add_to_cart("D0001",1)
        self.assertIn("replace cart",self.ask(REQUEST)[1])
        self.assertEqual(self.ask("yes")[0],"ask")
        self.assertEqual(tools.view_cart().total,343)
        self.assertEqual(self.ask("replace cart")[0],"preview")
        self.assertLess(tools.view_cart().total,300)
        with core.transaction() as db:
            self.assertFalse(core.history(db,core.actor.get()))

    def test_changed_cart(self):
        self.user("Mumbai")
        item=tools.search_restaurants(min_spice=4).restaurants[0].matches[0]
        tools.add_to_cart(item.id,5)
        self.assertEqual(self.ask(REQUEST)[0],"ask")
        tools.add_to_cart(item.id,1)
        with self.assertRaisesRegex(Exception,"changed"):
            self.ask("replace cart")
        self.assertEqual(tools.view_cart().items[0].quantity,6)

    def test_time_not_relaxed(self):
        self.user("Bengaluru")
        self.assertIn("fastest",self.ask(REQUEST.replace("30 minutes","1 minute"))[1])
        self.assertFalse(tools.view_cart().items)
