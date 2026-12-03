# Copyright 2026
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo.exceptions import AccessError
from odoo.tests import Form, new_test_user, tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged("post_install", "-at_install")
class TestPaymentApproverGroup(AccountTestInvoicingCommon):
    """Aprobador sin ningún grupo de Contabilidad: solo «Aprobador de pagos»."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        group = "account_move_payment_tier_validation.group_payment_approver"
        cls.reviewer = new_test_user(
            cls.env,
            login="payment_reviewer",
            groups=f"base.group_user,{group}",
            company_id=cls.env.company.id,
        )
        cls.other_reviewer = new_test_user(
            cls.env,
            login="payment_other_reviewer",
            groups=f"base.group_user,{group}",
            company_id=cls.env.company.id,
        )
        cls.partner_a.payment_approver_id = cls.reviewer
        cls.partner_b.payment_approver_id = cls.other_reviewer

    def _bill(self, partner=None):
        return self.init_invoice(
            "in_invoice",
            partner=partner or self.partner_a,
            amounts=[100.0],
            post=True,
        )

    def _pay(self, bills):
        return (
            self.env["account.payment.register"]
            .with_context(active_model="account.move", active_ids=bills.ids)
            .create({})
            ._create_payments()
        )

    def test_sees_only_bills_to_approve(self):
        bill = self._bill()
        other_bill = self._bill(partner=self.partner_b)
        Move = self.env["account.move"].with_user(self.reviewer)
        found = Move.search([("id", "in", (bill + other_bill).ids)])
        self.assertEqual(found, bill)
        self.assertEqual(Move.search([("can_review", "=", True)]), bill)
        with self.assertRaises(AccessError):
            other_bill.with_user(self.reviewer).read(["name"])
        lines = (
            self.env["account.move.line"]
            .with_user(self.reviewer)
            .search([("move_id", "in", (bill + other_bill).ids)])
        )
        self.assertEqual(lines.move_id, bill)

    def test_approvals_counter(self):
        self._bill()
        self._bill(partner=self.partner_b)
        counters = self.env["res.users"].with_user(self.reviewer).review_user_count()
        self.assertEqual(len(counters), 1)
        self.assertEqual(counters[0]["model"], "account.move")
        self.assertEqual(counters[0]["pending_count"], 1)

    def test_opens_form_approves_and_keeps_access(self):
        bill = self._bill()
        as_reviewer = bill.with_user(self.reviewer)
        # Form lee todo lo que muestra el formulario, líneas incluidas.
        Form(as_reviewer)
        as_reviewer.validate_tier()
        self.assertEqual(bill.validation_status, "validated")
        self.assertEqual(bill.payment_state, "not_paid")
        # Ya firmada, la sigue viendo (historial), también una vez pagada.
        bill.invalidate_recordset()
        Form(as_reviewer)
        self._pay(bill)
        self.env.invalidate_all()
        Form(as_reviewer)
        self.assertIn(as_reviewer.payment_state, ("paid", "in_payment"))

    def test_read_only(self):
        bill = self._bill()
        with self.assertRaises(AccessError):
            bill.with_user(self.reviewer).write({"narration": "Nota"})
        with self.assertRaises(AccessError):
            bill.with_user(self.reviewer).button_draft()

    def test_rejects(self):
        bill = self._bill()
        bill.with_user(self.reviewer).reject_tier()
        self.assertEqual(bill.validation_status, "rejected")
        self.assertEqual(bill.payment_state, "blocked")
        Form(bill.with_user(self.reviewer))

    def test_two_levels_both_reviewers_see_the_bill(self):
        base_rule = self.env.ref(
            "account_move_payment_tier_validation.tier_definition_vendor_bill_payment"
        )
        base_rule.approve_sequence = True
        self.env["tier.definition"].create(
            {
                "name": "Validación previa",
                "model_id": self.env.ref("account.model_account_move").id,
                "review_type": "individual",
                "reviewer_id": self.other_reviewer.id,
                "sequence": base_rule.sequence + 10,
                "approve_sequence": True,
                "company_id": False,
                "definition_domain": str(
                    [
                        ("move_type", "in", ["in_invoice", "in_receipt"]),
                        ("partner_id", "=", self.partner_a.id),
                    ]
                ),
            }
        )
        bill = self._bill()
        self.assertEqual(len(bill.review_ids), 2)
        # El que firma primero y el que espera su turno la ven los dos.
        Form(bill.with_user(self.other_reviewer))
        Form(bill.with_user(self.reviewer))
        bill.with_user(self.other_reviewer).validate_tier()
        self.assertEqual(bill.payment_state, "blocked")
        bill.with_user(self.reviewer).validate_tier()
        self.assertEqual(bill.payment_state, "not_paid")
