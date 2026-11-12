# Copyright (C) 2024 Open Source Integrators
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo import api, fields, models


class TMSRoute(models.Model):
    _inherit = "tms.route"

    analytic_plan_id = fields.Many2one("account.analytic.plan")
    analytic_account_id = fields.Many2one(
        "account.analytic.account",
        domain=[("plan_id", "=", "%(tms_account.tms_route_analytic_plan)d")],
        copy=False,
    )
    total_revenue = fields.Float(
        string="Total Profit",
        default=0,
        readonly=True,
        compute="_compute_total_revenue",
        store=True,
        groups="analytic.group_analytic_accounting",
        help="Total income minus total expenses of the route's analytic account. "
        "The field keeps its historical name; it holds the profit, not revenue.",
    )
    total_expenses = fields.Float(
        default=0,
        readonly=True,
        compute="_compute_analytic_totals",
        store=True,
        groups="analytic.group_analytic_accounting",
    )
    total_income = fields.Float(
        default=0,
        readonly=True,
        compute="_compute_analytic_totals",
        store=True,
        groups="analytic.group_analytic_accounting",
    )

    @api.depends("analytic_account_id")
    def _compute_analytic_totals(self):
        # Summed from the analytic lines rather than incremented on their
        # creation, so deleting or changing a line is reflected too. Analytic
        # lines retrigger this through ``account.analytic.line``.
        plan = self.env.ref(
            "tms_account.tms_route_analytic_plan", raise_if_not_found=False
        )
        totals = self.env["account.analytic.line"]._tms_totals_by_account(
            plan, self.analytic_account_id
        )
        for record in self:
            income, expenses = totals.get(record.analytic_account_id.id, (0.0, 0.0))
            record.total_income = income
            record.total_expenses = expenses

    @api.depends("total_expenses", "total_income")
    def _compute_total_revenue(self):
        for record in self:
            record.total_revenue = record.total_income - record.total_expenses

    @api.model_create_multi
    def create(self, vals_list):
        routes = super().create(vals_list)
        if not self.env.user.has_group("tms_account.group_tms_route_analytic_plan"):
            return routes
        if not self.env.user.has_group("analytic.group_analytic_accounting"):
            return routes
        analytic_plan = self.env.ref("tms_account.tms_route_analytic_plan")
        AccountAnalyticAccount = self.env["account.analytic.account"]
        for route, vals in zip(routes, vals_list, strict=True):
            if vals.get("analytic_account_id"):
                continue
            account = AccountAnalyticAccount.create(
                {"name": route.name, "plan_id": analytic_plan.id}
            )
            route.analytic_account_id = account
        return routes
