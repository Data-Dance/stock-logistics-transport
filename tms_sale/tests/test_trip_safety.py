# Copyright 2026 Data Dance s.r.o.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo.exceptions import UserError

from .test_sale_order import TestTmsSale


class TestTripSafety(TestTmsSale):
    """Sale order changes must never lose or rewind trips that are under way."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.draft = cls.env.ref("tms.tms_stage_order_draft")
        cls.confirmed = cls.env.ref("tms.tms_stage_order_confirmed")
        cls.completed = cls.env.ref("tms.tms_stage_order_completed")
        cls.cancelled = cls.env.ref("tms.tms_stage_order_cancelled")
        cls.running = cls.env["tms.stage"].create(
            {"name": "Running (test)", "stage_type": "order", "sequence": 50}
        )

    def _order_with_qty(self, qty):
        order = self.env["sale.order"].create(
            {
                "partner_id": self.partner.id,
                "order_line": [
                    (
                        0,
                        0,
                        {**self._create_sale_order_line_vals(), "product_uom_qty": qty},
                    )
                ],
            }
        )
        self.assertEqual(len(order.order_line.tms_order_ids), qty)
        return order

    def test_bulk_state_write(self):
        """Confirming several orders at once used to crash on ``self.state``."""
        orders = self._order_with_qty(1) | self._order_with_qty(1)
        orders.action_confirm()
        self.assertEqual(orders.order_line.tms_order_ids.stage_id, self.confirmed)

    def test_state_write_keeps_completed_and_running_trips(self):
        order = self._order_with_qty(3)
        order.action_confirm()
        done, running, waiting = order.order_line.tms_order_ids.sorted("id")
        done.stage_id = self.completed
        running.stage_id = self.running
        # a state write that does not change the state touches nothing
        order.write({"state": "sale"})
        self.assertEqual(done.stage_id, self.completed)
        self.assertEqual(running.stage_id, self.running)
        self.assertEqual(waiting.stage_id, self.confirmed)
        # cancelling moves what is not completed, never a completed trip
        order._action_cancel()
        self.assertEqual(done.stage_id, self.completed)
        self.assertEqual(running.stage_id, self.cancelled)
        self.assertEqual(waiting.stage_id, self.cancelled)

    def test_confirm_does_not_rewind_a_running_trip(self):
        order = self._order_with_qty(2)
        early, other = order.order_line.tms_order_ids.sorted("id")
        early.stage_id = self.running
        order.action_confirm()
        self.assertEqual(early.stage_id, self.running)
        self.assertEqual(other.stage_id, self.confirmed)

    def test_lower_qty_removes_as_many_trips_as_lowered(self):
        order = self._order_with_qty(4)
        line = order.order_line
        order.write({"order_line": [(1, line.id, {"product_uom_qty": 1})]})
        self.assertEqual(len(line.tms_order_ids), 1)

    def test_lower_qty_keeps_extra_trips_of_a_single_unit(self):
        """A forwarder may hang several trips on one unit; a write that does not
        lower the quantity must not delete them."""
        order = self._order_with_qty(1)
        line = order.order_line
        extra = self.env["tms.order"].create(
            line._prepare_tms_values(so_id=order.id, sol_id=line.id)
        )
        order.write({"order_line": [(1, line.id, {"price_unit": 120.0})]})
        self.assertTrue(extra.exists())
        self.assertEqual(len(line.tms_order_ids), 2)

    def test_lower_qty_refuses_to_delete_a_completed_trip(self):
        order = self._order_with_qty(2)
        line = order.order_line
        line.tms_order_ids.stage_id = self.completed
        with self.assertRaises(UserError):
            order.write({"order_line": [(1, line.id, {"product_uom_qty": 1})]})

    def test_remove_line_refuses_to_delete_a_completed_trip(self):
        order = self._order_with_qty(1)
        trip = order.order_line.tms_order_ids
        trip.stage_id = self.completed
        with self.assertRaises(UserError):
            order.write({"order_line": [(2, order.order_line.id, 0)]})
        self.assertTrue(trip.exists())

    def test_one_completed_trip_delivers_only_its_share(self):
        order = self._order_with_qty(2)
        other = self._order_with_qty(1)
        trip = order.order_line.tms_order_ids[:1]
        trip.stage_id = self.completed
        self.assertEqual(order.order_line.qty_delivered, 1)
        self.assertEqual(other.order_line.qty_delivered, 0)
