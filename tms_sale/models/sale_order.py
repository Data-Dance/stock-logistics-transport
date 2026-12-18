# Copyright (C) 2024 Open Source Integrators
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import UserError


class SaleOrder(models.Model):
    _inherit = "sale.order"

    tms_order_ids = fields.Many2many(
        "tms.order",
        compute="_compute_tms_order_ids",
        string="Transport orders associated to this sale",
        copy=False,
    )
    tms_order_count = fields.Integer(
        string="Transport Orders", compute="_compute_tms_order_ids"
    )

    has_tms_order = fields.Boolean(compute="_compute_has_tms_order")

    def action_view_trip_sale_order_line(self):
        return {
            "type": "ir.actions.act_window",
            "res_model": "sale.order.line.trip",
            "target": "new",
            "view_mode": "form",
        }

    @api.depends("order_line.has_trip_product")
    def _compute_has_tms_order(self):
        for sale in self:
            has_tms_order = any(line.has_trip_product for line in sale.order_line)
            sale.has_tms_order = has_tms_order

    @api.depends("order_line.tms_order_ids", "order_line.tms_trip_ticket_id")
    def _compute_tms_order_ids(self):
        for sale in self:
            tms = sale.order_line.tms_order_ids | sale.order_line.mapped(
                "tms_trip_ticket_id"
            )
            tms |= self.env["tms.order"].search([("sale_id", "=", sale.id)])
            sale.tms_order_ids = tms
            sale.tms_order_count = len(sale.tms_order_ids)

    def _tms_generate_line_tms_orders(self, new_tms_sol):
        """
        Generate TMS Orders for the given sale order lines.

        Override this method to filter lines to generate TMS Orders for.
        """
        self.ensure_one()
        new_tms_orders = self.env["tms.order"]

        for line in new_tms_sol:
            for i in range(int(line.product_uom_qty) - len(line.tms_order_ids)):
                vals = line._prepare_line_tms_values(line)
                tms_by_line = self.env["tms.order"].sudo().create(vals)
                line.write({"tms_order_ids": [(4, tms_by_line.id)]})
                new_tms_orders |= tms_by_line
                i = i  # pre-commit

        return new_tms_orders

    def _tms_generate(self):
        self.ensure_one()
        new_tms_orders = self.env["tms.order"]

        new_tms_line_sol = self.order_line.filtered(
            lambda L: L.has_trip_product
            and len(L.tms_order_ids) != L.product_uom_qty
            and len(L.tms_order_ids) < L.product_uom_qty
        )

        new_tms_orders |= self._tms_generate_line_tms_orders(new_tms_line_sol)

        return new_tms_orders

    def _tms_generation(self):
        """
        Create TMS Orders based on the products' configuration.
        :rtype: list(TMS Orders)
        :return: list of newly created TMS Orders
        """
        created_tms_orders = self.env["tms.order"]

        for sale in self:
            new_tms_orders = sale._tms_generate()

            if len(new_tms_orders) > 0:
                created_tms_orders |= new_tms_orders
                sale._post_tms_message(new_tms_orders)

        return created_tms_orders

    def _post_tms_message(self, tms_orders):
        """
        Post messages to the Sale Order and the newly created TMS Orders
        """
        self.ensure_one()
        for tms_order in tms_orders:
            tms_order.message_post_with_source(
                "mail.message_origin_link",
                render_values={"self": tms_order, "origin": self},
                subtype_xmlid="mail.mt_note",
            )
            message = self.env._(
                "Transport Order(s) Created: %s",
                Markup(
                    f"""<a href=# data-oe-model=tms.order data-oe-id={tms_order.id}"""
                    f""">{tms_order.name}</a>"""
                ),
            )
            self.message_post(body=message)

    def _action_create_new_trips(self):
        if any(
            sol.has_trip_product
            for sol in self.order_line.filtered(
                lambda x: x.display_type not in ("line_section", "line_note")
            )
        ):
            self._tms_generation()

    def action_view_tms_order(self):
        tms_orders = self.mapped("tms_order_ids")
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "tms.action_tms_dash_order"
        )
        if len(tms_orders) > 1:
            action["domain"] = [("id", "in", tms_orders.ids)]
        elif len(tms_orders) == 1:
            action["views"] = [(self.env.ref("tms.tms_order_view_form").id, "form")]
            action["res_id"] = tms_orders.id
        else:
            action = {"type": "ir.actions.act_window_close"}
        return action

    def remove_lines_with_trips(
        self, initial_trips, initial_line_ids, initial_quantities
    ):
        """Drop the trips that no longer have a line, or exceed a lowered quantity.

        Only trips that have not started (see ``tms.order._tms_sale_is_removable``)
        are deleted; any other trip blocks the change instead of disappearing
        together with its history.
        """
        self.ensure_one()
        to_delete = self.env["tms.order"]
        current_order_line_ids = set(self.order_line.ids)
        removed_lines = initial_line_ids - current_order_line_ids

        if removed_lines:
            to_delete |= initial_trips.filtered(
                lambda trip_id: trip_id.sale_id == self
                and not (trip_id.sale_line_id & self.order_line)
            )

        for line in self.order_line:
            if line.id not in initial_quantities:
                continue
            lowered = initial_quantities[line.id] - line.product_uom_qty
            excess = len(line.tms_order_ids) - int(line.product_uom_qty)
            count = min(int(lowered), excess) if lowered > 0 else 0
            if count > 0:
                # newest first: the trips most likely still untouched
                to_delete |= line.tms_order_ids.sorted("id", reverse=True)[:count]

        blocked = to_delete.filtered(lambda t: not t._tms_sale_is_removable())
        if blocked:
            raise UserError(
                self.env._(
                    "These transport orders have already started, are completed "
                    "or have purchase orders, so they cannot be removed together "
                    "with the sale order line: %s",
                    ", ".join(blocked.mapped("name")),
                )
            )
        # As superuser, like the creation in ``_action_create_new_trips``: whoever
        # may edit the order line may drop its unstarted trips with it, without
        # the right to delete trips on their own. Only this order's trips, then.
        to_delete.filtered(lambda t: t.sale_id == self).sudo().unlink()

    def _tms_stage_for_state(self, state):
        """Trip stage matching a sale order state, or None to leave trips alone."""
        return {
            "draft": self.env.ref("tms.tms_stage_order_draft"),
            "sent": self.env.ref("tms.tms_stage_order_draft"),
            "sale": self.env.ref("tms.tms_stage_order_confirmed"),
            "cancel": self.env.ref("tms.tms_stage_order_cancelled"),
        }.get(state)

    def _tms_sync_trip_stages(self, initial_states):
        """Follow a sale order state change on its trips.

        Only orders whose state really changed are considered, and a trip that is
        completed is never moved. Confirming the order only advances trips that are
        still in draft or cancelled; a trip already under way keeps its stage.
        """
        draft = self.env.ref("tms.tms_stage_order_draft")
        cancelled = self.env.ref("tms.tms_stage_order_cancelled")
        for order in self:
            if initial_states.get(order.id) == order.state:
                continue
            stage = order._tms_stage_for_state(order.state)
            if not stage:
                continue
            trips = order.order_line.tms_order_ids.filtered(
                lambda t, stage=stage: t.stage_id != stage
                and not t.stage_id.is_completed
            )
            if stage == self.env.ref("tms.tms_stage_order_confirmed"):
                trips = trips.filtered(
                    lambda t: not t.stage_id or t.stage_id in (draft | cancelled)
                )
            if trips:
                trips.write({"stage_id": stage.id})

    def _refresh_tms_trip_lines(self):
        self.order_line._compute_sale_order_line_tms()
        self._compute_has_tms_order()

    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        for order, vals in zip(orders, vals_list, strict=True):
            if vals.get("order_line"):
                self.env.flush_all()
                order._refresh_tms_trip_lines()
                order._action_create_new_trips()
                order.invalidate_recordset(["tms_order_ids", "tms_order_count"])
        return orders

    def write(self, vals):
        track_lines = "order_line" in vals
        if track_lines:
            initial = {
                order.id: (
                    self.env["tms.order"].search(
                        [("sale_line_id", "in", order.order_line.ids)]
                    ),
                    set(order.order_line.ids),
                    {line.id: line.product_uom_qty for line in order.order_line},
                )
                for order in self
            }
        initial_states = {order.id: order.state for order in self}

        result = super().write(vals)

        if track_lines:
            for order in self:
                trips, line_ids, quantities = initial[order.id]
                order._refresh_tms_trip_lines()
                order.remove_lines_with_trips(trips, line_ids, quantities)
                order._action_create_new_trips()

        if "state" in vals:
            self._tms_sync_trip_stages(initial_states)

        return result
