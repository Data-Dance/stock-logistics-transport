# Copyright (C) 2024 Open Source Integrators
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo import api, models

TOTAL_FIELDS = ("total_income", "total_expenses", "total_revenue")
PLAN_XMLIDS = (
    "tms_account.tms_route_analytic_plan",
    "tms_account.tms_order_analytic_plan",
)


class AccountAnalyticLine(models.Model):
    _inherit = "account.analytic.line"

    @api.model
    def _tms_totals_by_account(self, plan, accounts):
        """Return ``{account id: (income, expenses)}`` for ``accounts``.

        Income is the sum of the positive lines, expenses the (positive) sum of
        the negative lines, both read from the column of ``plan``.
        """
        totals = dict.fromkeys(accounts.ids, (0.0, 0.0))
        if not plan or not accounts:
            return totals
        column = plan._column_name()
        lines = self.sudo()
        domain = [(column, "in", accounts.ids)]
        income = dict(
            lines._read_group(domain + [("amount", ">", 0)], [column], ["amount:sum"])
        )
        expenses = dict(
            lines._read_group(domain + [("amount", "<", 0)], [column], ["amount:sum"])
        )
        for account in accounts.sudo():
            totals[account.id] = (
                income.get(account, 0.0),
                -expenses.get(account, 0.0),
            )
        return totals

    def _tms_linked_records(self):
        """Trips and routes whose analytic account these lines are posted to."""
        lines = self.sudo()
        trips = self.env["tms.order"].sudo()
        routes = self.env["tms.route"].sudo()
        route_plan = self.env.ref(PLAN_XMLIDS[0], raise_if_not_found=False)
        order_plan = self.env.ref(PLAN_XMLIDS[1], raise_if_not_found=False)
        if route_plan:
            routes = lines.mapped(route_plan._column_name()).route_id
        if order_plan:
            trips = lines.mapped(order_plan._column_name()).trip_id
        return trips, routes

    def _tms_recompute_totals(self, trips, routes):
        for records in (trips, routes):
            if not records:
                continue
            for fname in TOTAL_FIELDS:
                self.env.add_to_compute(records._fields[fname], records)

    def _tms_touches_totals(self, vals):
        columns = {"amount", "auto_account_id"}
        for xmlid in PLAN_XMLIDS:
            plan = self.env.ref(xmlid, raise_if_not_found=False)
            if plan:
                columns.add(plan._column_name())
        return bool(columns & set(vals))

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines._tms_recompute_totals(*lines._tms_linked_records())
        return lines

    def write(self, vals):
        if not self._tms_touches_totals(vals):
            return super().write(vals)
        trips, routes = self._tms_linked_records()
        res = super().write(vals)
        new_trips, new_routes = self._tms_linked_records()
        self._tms_recompute_totals(trips | new_trips, routes | new_routes)
        return res

    def unlink(self):
        trips, routes = self._tms_linked_records()
        res = super().unlink()
        self._tms_recompute_totals(trips, routes)
        return res
