from psycopg2 import IntegrityError

from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase, new_test_user
from odoo.tools import mute_logger


@tagged("post_install", "-at_install")
class TestTMSMultiCompany(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_a = cls.env["res.company"].create({"name": "TMS Company A"})
        cls.company_b = cls.env["res.company"].create({"name": "TMS Company B"})
        cls.user_a = new_test_user(
            cls.env,
            login="tms_mc_user_a",
            groups="tms.group_tms_admin,fleet.fleet_group_manager",
            company_id=cls.company_a.id,
            company_ids=[Command.set(cls.company_a.ids)],
        )
        cls.Order = cls.env["tms.order"]
        cls.trip_a = cls.Order.create({"company_id": cls.company_a.id})
        cls.trip_b = cls.Order.create({"company_id": cls.company_b.id})

    def test_trip_of_other_company_is_invisible(self):
        Order = self.Order.with_user(self.user_a)
        self.assertEqual(Order.search([("id", "in", self.trip_b.ids)]), Order)
        self.assertIn(self.trip_a, Order.search([]))
        with self.assertRaises(AccessError):
            self.trip_b.with_user(self.user_a).read(["name"])

    def test_trip_name_unique_per_company(self):
        self.Order.create({"name": "SAME", "company_id": self.company_a.id})
        self.Order.create({"name": "SAME", "company_id": self.company_b.id})
        with mute_logger("odoo.sql_db"), self.assertRaises(IntegrityError):
            with self.env.cr.savepoint():
                self.Order.create({"name": "SAME", "company_id": self.company_a.id})

    def test_company_sequence_numbers_its_trips(self):
        self.env["ir.sequence"].create(
            {
                "name": "Trips B",
                "code": "tms.order",
                "prefix": "B/",
                "padding": 3,
                "company_id": self.company_b.id,
            }
        )
        trip_b = self.Order.create({"company_id": self.company_b.id})
        trip_a = self.Order.create({"company_id": self.company_a.id})
        self.assertTrue(trip_b.name.startswith("B/"))
        self.assertTrue(trip_a.name.startswith("TMS/"))

    def test_default_stages_are_shared(self):
        stage = self.env.ref("tms.tms_stage_order_draft")
        self.assertFalse(stage.company_id)
        trip = self.Order.with_user(self.user_a).create({})
        self.assertEqual(trip.company_id, self.company_a)
        self.assertTrue(trip.stage_id)

    def test_stage_sequence_clash_is_per_company(self):
        Stage = self.env["tms.stage"]
        Stage.create(
            {
                "name": "A only",
                "stage_type": "order",
                "sequence": 977,
                "company_id": self.company_a.id,
            }
        )
        # Another company may reuse the slot ...
        Stage.create(
            {
                "name": "B only",
                "stage_type": "order",
                "sequence": 977,
                "company_id": self.company_b.id,
            }
        )
        # ... but a shared stage clashes with both.
        with self.assertRaises(ValidationError):
            Stage.create(
                {
                    "name": "Shared",
                    "stage_type": "order",
                    "sequence": 977,
                    "company_id": False,
                }
            )

    def test_team_of_other_company_is_refused(self):
        team_b = self.env["tms.team"].create(
            {"name": "Team B", "company_id": self.company_b.id}
        )
        with self.assertRaises(UserError):
            self.trip_a.tms_team_id = team_b

    def test_same_team_name_in_two_companies(self):
        Team = self.env["tms.team"]
        Team.create({"name": "Default Team", "company_id": self.company_b.id})
        Team.create({"name": "Default Team", "company_id": self.company_a.id})
