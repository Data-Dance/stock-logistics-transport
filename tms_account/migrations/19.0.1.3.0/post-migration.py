# Copyright 2026 Data Dance s.r.o.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Recompute the trip and route totals from their analytic lines.

    ``total_income`` / ``total_expenses`` used to be incremented on analytic
    line creation only, so the stored values miss every deleted or changed
    line. They are stored computes now; recompute the existing rows once.
    """
    env = api.Environment(cr, SUPERUSER_ID, {})
    for model in ("tms.order", "tms.route"):
        records = env[model].with_context(active_test=False).search([])
        for fname in ("total_income", "total_expenses", "total_revenue"):
            env.add_to_compute(records._fields[fname], records)
    env.flush_all()
