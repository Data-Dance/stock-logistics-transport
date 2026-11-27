# Copyright (C) 2018 - TODAY, Open Source Integrators
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

import inspect

from odoo import api, fields, models

DRIVER_LICENSE_TYPES = [
    ("A", "A - Motorcycles"),
    ("B", "B - Automobiles"),
    ("C", "C - Truck"),
    ("D", "D - Bus"),
]
LOCATION_TYPES = [("terrestrial", "Terrestrial")]


def _partner_forwarder(name):
    """A driver method that runs the button ``name`` on the driver's partner."""

    def forward(self):
        return getattr(self.partner_id, name)()

    forward.__name__ = name
    forward.__qualname__ = f"TmsDriver.{name}"
    forward.__doc__ = f"Run ``res.partner.{name}`` on the driver's partner."
    return forward


class TmsDriver(models.Model):
    _name = "tms.driver"
    _inherit = ["mail.thread"]
    _inherits = {"res.partner": "partner_id"}
    _description = "Model for TMS drivers"

    partner_id = fields.Many2one("res.partner", required=True, ondelete="cascade")

    # ------------------------------
    #            Driver
    # ------------------------------

    # Driver - Flags
    is_external = fields.Boolean(string="External Driver", tracking=True)
    is_training = fields.Boolean(string="In Training", tracking=True)
    is_active = fields.Boolean(default=True, tracking=True)

    # Driver - Relations
    vehicles_ids = fields.One2many("fleet.vehicle", "driver_id")
    trips_ids = fields.One2many("tms.order", "driver_id")

    tms_team_id = fields.Many2one("tms.team", tracking=True)
    crew_ids = fields.Many2many(
        "tms.crew",
        "tms_crew_drivers_rel",
        string="Crews",
    )
    stage_id = fields.Many2one(
        "tms.stage",
        string="Stage",
        index=True,
        copy=False,
        tracking=True,
        default=lambda self: self._default_stage_id(),
        group_expand="_read_group_stage_ids",
    )

    # Driver - Type
    driver_type = fields.Selection(
        string="Type", selection=[("terrestrial", "Terrestrial")]
    )

    # ------------------------------
    #      Driver - Terrestrial
    # ------------------------------

    # TODO: ADD A LICENCE MODEL
    # Terrestrial - Licenses
    driver_license_number = fields.Char(tracking=True)
    driver_license_type = fields.Selection(
        string="License type", selection=DRIVER_LICENSE_TYPES, tracking=True
    )
    driver_license_expiration_date = fields.Date(tracking=True)
    driver_license_file = fields.Binary()

    # Terrestrial - Experience
    distance_traveled = fields.Integer(tracking=True)
    distance_traveled_uom = fields.Selection(
        selection=[("km", "km"), ("mi", "mi")], default="km", tracking=True
    )
    driving_experience_years = fields.Integer(tracking=True)

    @api.model
    def _read_group_stage_ids(self, stages, domain, order=None):
        order = order or "sequence, id"
        return self.env["tms.stage"].search(
            [("stage_type", "=", "driver")], order=order
        )

    def _default_stage_id(self):
        stage = self.env["tms.stage"].search(
            [("stage_type", "=", "driver")],
            order="sequence asc",
            limit=1,
        )
        if stage:
            return stage.id

    def _creation_message(self):
        self.ensure_one()
        return self.env._("Driver created")

    def _track_subtype(self, init_values):
        self.ensure_one()
        if "stage_id" in init_values:
            return self.env.ref("tms.mt_driver_stage")
        return super()._track_subtype(init_values)

    # Inherited actions from res_partner

    def create_company(self):
        return self.partner_id.create_company()

    def action_open_employees(self):
        return self.partner_id.action_open_employees()

    def open_commercial_entity(self):
        return self.partner_id.open_commercial_entity()

    def phone_action_blacklist_remove(self):
        return self.partner_id.phone_action_blacklist_remove()

    def mail_action_blacklist_remove(self):
        return self.partner_id.mail_action_blacklist_remove()

    def geo_localize(self):
        return self.partner_id.geo_localize()

    def schedule_meeting(self):
        return self.partner_id.schedule_meeting()

    def action_view_partner_invoices(self):
        return self.partner_id.action_view_partner_invoices()

    def action_view_stock_serial(self):
        return self.partner_id.action_view_stock_serial()

    # Buttons other modules add to the partner form
    #
    # The driver form extends the partner form, so it shows every object button
    # any installed module adds there (account_financial_risk's
    # open_risk_pivot_info, partner_external_map's open_map, ...). View
    # validation and the button call both look the method up on tms.driver.
    # Rather than one hand-written forwarder per module, the driver gets one
    # for each object button of those partner forms that the partner has as a
    # public record method and the driver lacks; nothing else is forwarded.

    # the partner form views the driver form is built on
    _partner_form_views = ("base.view_partner_form",)

    def _partner_form_button_names(self):
        """The object buttons of the partner forms the driver form extends,
        combined as view validation combines them."""
        names = set()
        for xmlid in self._partner_form_views:
            view = self.env.ref(xmlid, raise_if_not_found=False)
            if not view:
                continue
            arch = view.sudo().with_context(validate_view_ids=False)
            names.update(
                node.get("name")
                for node in arch._get_combined_arch().iterfind(".//button")
                if node.get("type") == "object" and node.get("name")
            )
        return names

    @api.model
    def _is_partner_button_method(self, name):
        """Whether ``name`` is a public record method of res.partner: not
        private, not ``@api.private``, not ``@api.model``, no field, class or
        static method."""
        if name.startswith("_"):
            return False
        partner_cls = type(self.env["res.partner"])
        method = getattr(partner_cls, name, None)
        return not (
            not inspect.isfunction(method)
            or getattr(method, "_api_model", False)
            or isinstance(
                inspect.getattr_static(partner_cls, name, None),
                classmethod | staticmethod,
            )
            or any(
                getattr(getattr(klass, name, None), "_api_private", False)
                for klass in partner_cls.__mro__
            )
        )

    def _sync_partner_button_forwarders(self):
        """(Re)build the forwarders on the registry class. Called when the
        registry is ready and right before a driver view is validated, which
        during a module update happens before the registry is ready. The new
        set is computed first and only the difference is applied, so an error
        or a concurrent request never sees the forwarders missing."""
        cls = type(self)
        ours = vars(cls).get("_partner_button_forwarders", frozenset())

        def defined(name):
            # by tms.driver itself (fields included), not by a forwarder of ours
            return (name in vars(cls) and name not in ours) or any(
                name in vars(klass) for klass in cls.__mro__[1:]
            )

        wanted = frozenset(
            name
            for name in self._partner_form_button_names()
            if not defined(name) and self._is_partner_button_method(name)
        )
        for name in ours - wanted:
            if name in vars(cls):
                delattr(cls, name)
        for name in wanted - ours:
            setattr(cls, name, _partner_forwarder(name))
        cls._partner_button_forwarders = wanted

    def _drop_partner_button_forwarders(self):
        cls = type(self)
        for name in vars(cls).get("_partner_button_forwarders", ()):
            if name in vars(cls):
                delattr(cls, name)
        cls._partner_button_forwarders = frozenset()

    def _register_hook(self):
        res = super()._register_hook()
        self._sync_partner_button_forwarders()
        return res

    def _unregister_hook(self):
        self._drop_partner_button_forwarders()
        return super()._unregister_hook()
