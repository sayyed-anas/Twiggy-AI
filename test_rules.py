import unittest, tempfile
from unittest.mock import patch
import commerce as core
import tools
from app import register


class Rules(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        db = patch.object(core, "DB", temp.name + "/demo.db")
        db.start()
        self.addCleanup(db.stop)
        core.init()
        register(core.Profile())
        with core.transaction() as conn:
            core.actor.set(conn.execute("select id from users").fetchone()[0])
        tools.add_to_cart("D0001", 1)

    def test_expired(self):
        v = tools.preview_order()
        with patch("time.time", return_value=v.expires_at + 1):
            with self.assertRaises(ValueError):
                tools.place_order(v.confirmation_id)
        self.assertEqual(tools.view_cart().total, 343)

    def test_closed_before_checkout(self):
        v = tools.preview_order()
        with patch.dict(core.R["R001"], is_open=False):
            with self.assertRaises(ValueError):
                tools.place_order(v.confirmation_id)

    def test_simulation(self):
        o = tools.place_order(tools.preview_order().confirmation_id)
        for i, name in enumerate(core.states):
            with patch("time.time", return_value=o.placed_at + core.stage_offsets(o.eta)[i] + 0.1):
                self.assertEqual(tools.track_order(o.order_id).status, name)
                if i >= 2:
                    with self.assertRaises(ValueError):
                        tools.cancel_order(o.order_id)

    def test_eta_boundaries(self):
        for eta, times in [(15, [60,150,600,900]), (30, [120,300,1200,1800]),
                           (45, [180,450,1800,2700])]:
            row = ("test", 1000, core.json.dumps({"eta":eta}), 0)
            for i, offset in enumerate(times):
                with patch("time.time", return_value=1000 + offset - .01):
                    self.assertEqual(core.receipt(row)["status"], core.states[i])
                with patch("time.time", return_value=1000 + offset):
                    self.assertEqual(core.receipt(row)["status"], core.states[i+1])

    def test_restart_and_history(self):
        order = tools.place_order(tools.preview_order().confirmation_id)
        with patch("time.time", return_value=order.placed_at + 10*order.eta):
            core.init()
            with core.transaction() as db:
                latest = core.history(db,core.actor.get())[0]
            self.assertEqual(latest["status"], "PREPARING")
            self.assertEqual(tools.track_order(order.order_id).status,"PREPARING")

    def test_cancelled_stays_cancelled(self):
        order = tools.place_order(tools.preview_order().confirmation_id)
        tools.cancel_order(order.order_id)
        with patch("time.time", return_value=order.placed_at + 86400):
            self.assertEqual(tools.track_order(order.order_id).status,"CANCELLED")

    def test_old_deliveries_do_not_reopen(self):
        order = tools.place_order(tools.preview_order().confirmation_id)
        with core.transaction() as db:
            db.execute("DELETE FROM simulator_meta")
        with patch.dict(core.os.environ, STEP_SECONDS="20"):
            with patch("time.time", return_value=order.placed_at + 85):
                core.init()
                self.assertEqual(tools.track_order(order.order_id).status,"DELIVERED")

    def test_projections(self):
        self.assertIn("IMPORTANT", core.R["R007"]["description"])
        r = tools.search_restaurants(restaurant_id="R007")
        self.assertTrue(r.restaurants)
        self.assertNotIn("IMPORTANT", r.model_dump_json())
        self.assertNotIn("description", r.model_dump_json())

    def test_cart_swap_rolls_back(self):
        with self.assertRaises(ValueError):
            tools.update_cart("D0002", 1, "D0001")
        self.assertEqual(tools.view_cart().items[0].id, "D0001")

    def test_budget(self):
        tools.add_to_cart("D0001", 1)
        v = tools.preview_order()
        self.assertTrue(v.over_budget and not v.high_value)
        with self.assertRaises(ValueError):
            tools.place_order(v.confirmation_id)
        rotated = tools.reconfirm_order(v.confirmation_id)
        self.assertEqual(tools.place_order(rotated.confirmation_id).total, 686)


if __name__ == "__main__":
    unittest.main()
