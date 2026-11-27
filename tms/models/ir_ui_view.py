# Copyright 2026 Data Dance s.r.o.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import models


class IrUiView(models.Model):
    _inherit = "ir.ui.view"

    def _validate_view(
        self, node, model_name, view_type=None, editable=True, node_info=None
    ):
        # The driver forwards the partner form's buttons (see tms.driver). A
        # module update validates the driver views before the registry is
        # ready, i.e. before _register_hook, and the partner form may have
        # gained a button since: refresh the forwarders first.
        if model_name == "tms.driver" and node_info is None:
            self.env["tms.driver"]._sync_partner_button_forwarders()
        return super()._validate_view(
            node,
            model_name,
            view_type=view_type,
            editable=editable,
            node_info=node_info,
        )
