# Copyright 2026 Data Dance s.r.o.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from unittest.mock import patch

from odoo import api
from odoo.exceptions import AccessError
from odoo.service.model import get_public_method
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestDriverPartnerButtons(TransactionCase):
    """The driver form extends the partner form: every object button another
    module adds there must resolve on tms.driver, at view validation (which a
    module update runs before the registry is ready) and when it is clicked.
    Only those buttons are forwarded to the partner."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Driver = cls.env["tms.driver"]
        cls.driver = cls.Driver.create({"name": "Button Driver"})
        cls.driver_views = cls.env["ir.ui.view"].search([("model", "=", "tms.driver")])

    def setUp(self):
        super().setUp()
        # forwarders live on the registry class, which no rollback restores
        self.addCleanup(self.Driver._sync_partner_button_forwarders)

    def _add_partner_form_button(self, name):
        return self.env["ir.ui.view"].create(
            {
                "name": "tms test partner button",
                "model": "res.partner",
                "inherit_id": self.env.ref("base.view_partner_form").id,
                "arch": '<xpath expr="//sheet" position="inside">'
                f'<button name="{name}" type="object" string="Test"/>'
                "</xpath>",
            }
        )

    def test_every_object_button_of_the_driver_form_resolves(self):
        # The combined arch, before buttons of groups the user lacks are
        # stripped: what view validation reads.
        names = {
            node.get("name")
            for view in self.driver_views.filtered(lambda v: v.mode == "primary")
            for node in view._get_combined_arch().iterfind(".//button[@type='object']")
        }
        self.assertIn("open_commercial_entity", names)
        for name in names:
            with self.subTest(button=name):
                self.assertTrue(callable(getattr(self.Driver, name, None)))
                get_public_method(self.Driver, name)

    def test_driver_views_validate_before_the_registry_is_ready(self):
        # `-u` validates the driver views while loading tms, before any
        # _register_hook has run; it failed with "open_risk_pivot_info is not
        # a valid action on tms.driver" once account_financial_risk was
        # installed. Without the forwarders of _register_hook, and with a
        # button the partner form gained since, validation must still pass.
        self._add_partner_form_button("address_get")
        self.Driver._unregister_hook()
        self.assertFalse(hasattr(self.Driver, "address_get"))
        self.assertFalse(hasattr(self.Driver, "open_risk_pivot_info"))
        self.driver_views._check_xml()
        self.assertIn("address_get", type(self.Driver)._partner_button_forwarders)
        self.assertEqual(
            self.driver.address_get(), self.driver.partner_id.address_get()
        )
        get_public_method(self.Driver, "address_get")

    def test_partner_method_off_the_form_is_not_forwarded(self):
        # address_get is a public partner method, but no partner form button
        self.Driver._sync_partner_button_forwarders()
        self.assertTrue(hasattr(self.env["res.partner"], "address_get"))
        self.assertFalse(hasattr(self.Driver, "address_get"))
        with self.assertRaises(AttributeError):
            get_public_method(self.Driver, "address_get")
        # a button removed from the form loses its forwarder
        view = self._add_partner_form_button("address_get")
        self.Driver._sync_partner_button_forwarders()
        self.assertTrue(hasattr(self.Driver, "address_get"))
        view.unlink()
        self.Driver._sync_partner_button_forwarders()
        self.assertFalse(hasattr(self.Driver, "address_get"))

    def test_nothing_private_or_model_level_is_forwarded(self):
        partner_cls = type(self.env["res.partner"])
        names = {
            "find_or_create",  # @api.model
            "tms_test_private",  # @api.private
            "_get_complete_name",  # private
            "lang",  # a field
            "tms_no_such_method",
            "address_get",  # the control: forwarded
        }
        with (
            patch.object(
                partner_cls,
                "tms_test_private",
                api.private(lambda self: True),
                create=True,
            ),
            patch.object(
                type(self.Driver), "_partner_form_button_names", lambda self: names
            ),
        ):
            self.Driver._sync_partner_button_forwarders()
            self.assertEqual(
                type(self.Driver)._partner_button_forwarders, {"address_get"}
            )
            for name in names - {"address_get", "lang"}:
                with self.subTest(name=name):
                    self.assertNotIn(name, vars(type(self.Driver)))
                    error = AccessError if name.startswith("_") else AttributeError
                    with self.assertRaises(error):
                        get_public_method(self.Driver, name)
        # a partner field is a field of the driver, never a forwarded method
        self.assertEqual(self.driver.name, "Button Driver")
