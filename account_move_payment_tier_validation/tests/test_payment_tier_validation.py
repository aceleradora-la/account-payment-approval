# Copyright 2026
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo.exceptions import UserError
from odoo.tests import new_test_user, tagged
from odoo.tools.safe_eval import safe_eval

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged("post_install", "-at_install")
class TestPaymentTierValidation(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.approver = new_test_user(
            cls.env,
            login="payment_approver",
            groups="base.group_user,account.group_account_readonly",
            company_id=cls.env.company.id,
        )
        cls.other_user = new_test_user(
            cls.env,
            login="payment_other",
            groups="base.group_user,account.group_account_readonly",
            company_id=cls.env.company.id,
        )
        cls.partner_a.payment_approver_id = cls.approver

    def _bill(self, partner=None, post=True):
        return self.init_invoice(
            "in_invoice",
            partner=partner or self.partner_a,
            amounts=[100.0],
            post=post,
        )

    def _pay(self, bills):
        return (
            self.env["account.payment.register"]
            .with_context(active_model="account.move", active_ids=bills.ids)
            .create({})
            ._create_payments()
        )

    def test_post_blocks_payment(self):
        bill = self._bill()
        self.assertEqual(bill.state, "posted")
        self.assertEqual(bill.payment_approver_id, self.approver)
        self.assertEqual(bill.validation_status, "pending")
        self.assertEqual(bill.payment_state, "blocked")
        self.assertTrue(bill.payment_approval_blocked)
        with self.assertRaises(UserError):
            self._pay(bill)

    def test_approval_unblocks_and_allows_payment(self):
        bill = self._bill()
        bill.with_user(self.approver).validate_tier()
        self.assertEqual(bill.validation_status, "validated")
        self.assertEqual(bill.payment_state, "not_paid")
        self.assertFalse(bill.payment_approval_blocked)
        self._pay(bill)
        self.assertIn(bill.payment_state, ("paid", "in_payment"))

    def test_other_user_cannot_approve(self):
        bill = self._bill()
        self.assertFalse(bill.with_user(self.other_user).can_review)
        bill.with_user(self.other_user).action_payment_approval_validate()
        self.assertEqual(bill.payment_state, "blocked")

    def test_manual_unblock_refused_while_pending(self):
        bill = self._bill()
        with self.assertRaises(UserError):
            bill.action_toggle_block_payment()
        bill.restart_validation()
        with self.assertRaises(UserError):
            bill.action_toggle_block_payment()

    def test_rejected_stays_blocked(self):
        bill = self._bill()
        bill.with_user(self.approver).reject_tier()
        self.assertEqual(bill.validation_status, "rejected")
        self.assertEqual(bill.payment_state, "blocked")
        with self.assertRaises(UserError):
            self._pay(bill)

    def test_bulk_approval(self):
        bills = self._bill() + self._bill()
        bills.with_user(self.approver).action_payment_approval_validate()
        self.assertEqual(set(bills.mapped("validation_status")), {"validated"})
        self.assertEqual(set(bills.mapped("payment_state")), {"not_paid"})

    def test_bulk_approval_from_reviews(self):
        bills = self._bill() + self._bill()
        bills.review_ids.with_user(self.approver).action_payment_approval_validate()
        self.assertEqual(set(bills.mapped("validation_status")), {"validated"})

    def test_partner_without_approver_not_blocked(self):
        bill = self._bill(partner=self.partner_b)
        self.assertFalse(bill.review_ids)
        self.assertEqual(bill.payment_state, "not_paid")
        self._pay(bill)

    def test_draft_resets_approval(self):
        bill = self._bill()
        bill.button_draft()
        self.assertFalse(bill.review_ids)
        self.assertEqual(bill.payment_state, "not_paid")
        self.assertFalse(bill.payment_approval_blocked)
        bill.action_post()
        self.assertEqual(bill.validation_status, "pending")
        self.assertEqual(bill.payment_state, "blocked")

    def test_protected_fields_locked_under_validation(self):
        bill = self._bill()
        with self.assertRaises(UserError):
            bill.payment_approver_id = self.other_user
        # Lo que no cambia qué se paga ni a quién se puede seguir escribiendo.
        bill.narration = "Nota"

    def test_credit_note_can_settle_blocked_bill(self):
        bill = self._bill()
        reversal = (
            self.env["account.move.reversal"]
            .with_context(active_model="account.move", active_ids=bill.ids)
            .create({"journal_id": bill.journal_id.id, "date": bill.date})
        )
        reversal.refund_moves()
        refund = bill.reversal_move_ids
        if refund.state == "draft":
            refund.action_post()
        payable = (bill + refund).line_ids.filtered(
            lambda line: line.account_type == "liability_payable"
            and not line.reconciled
        )
        if payable:
            payable.reconcile()
        self.assertEqual(bill.amount_residual, 0.0)

    def test_payment_approval_inbox(self):
        bill = self._bill()
        other_bill = self._bill(partner=self.partner_b)
        action = self.env.ref(
            "account_move_payment_tier_validation.action_vendor_bill_payment_approval"
        )
        Move = self.env["account.move"].with_user(self.approver)
        mine = Move.search(
            safe_eval(action.domain) + [("can_review", "=", True)]
        )
        self.assertIn(bill, mine)
        self.assertNotIn(other_bill, mine)
        bill.with_user(self.approver).validate_tier()
        done_mine = Move.search(
            [
                (
                    "review_ids",
                    "any",
                    [("done_by", "=", self.approver.id), ("status", "=", "approved")],
                )
            ]
        )
        self.assertEqual(done_mine, bill)
        self.assertNotIn(bill, Move.search([("can_review", "=", True)]))

    def test_draft_before_partner_approver_takes_it_on_post(self):
        # Borrador cargado antes de que el proveedor tuviera aprobador.
        bill = self._bill(partner=self.partner_b, post=False)
        self.assertFalse(bill.payment_approver_id)
        self.partner_b.payment_approver_id = self.approver
        bill.action_post()
        self.assertEqual(bill.payment_approver_id, self.approver)
        self.assertEqual(bill.validation_status, "pending")
        self.assertEqual(bill.payment_state, "blocked")

    def test_approver_set_after_post_waits_for_request(self):
        bill = self._bill(partner=self.partner_b)
        self.assertFalse(bill.need_validation)
        bill.payment_approver_id = self.approver
        # need_validation no tiene dependencias: el formulario lo recalcula al
        # recargar; acá se invalida a mano.
        bill.invalidate_recordset(["need_validation"])
        # Cargado a mano después de confirmar: no bloquea hasta pedir la validación.
        self.assertTrue(bill.need_validation)
        self.assertEqual(bill.payment_state, "not_paid")
        bill.request_validation()
        self.assertEqual(bill.validation_status, "pending")
        self.assertEqual(bill.payment_state, "blocked")
        self.assertTrue(bill.payment_approval_blocked)

    def test_restart_requests_again_and_keeps_blocked(self):
        bill = self._bill()
        old_reviews = bill.review_ids
        bill.restart_validation()
        self.assertFalse(old_reviews.exists())
        self.assertTrue(bill.review_ids)
        self.assertEqual(bill.validation_status, "pending")
        self.assertEqual(bill.payment_state, "blocked")
        self.assertFalse(bill.need_validation)

    def test_restart_after_approval_blocks_again(self):
        bill = self._bill()
        bill.with_user(self.approver).validate_tier()
        self.assertEqual(bill.payment_state, "not_paid")
        bill.restart_validation()
        self.assertEqual(bill.validation_status, "pending")
        self.assertEqual(bill.payment_state, "blocked")
        self.assertTrue(bill.payment_approval_blocked)

    def test_restart_only_for_accounting_managers(self):
        bill = self._bill()
        with self.assertRaises(UserError):
            bill.with_user(self.approver).restart_validation()
        self.assertEqual(bill.validation_status, "pending")
        arch = (
            self.env["account.move"]
            .with_user(self.approver)
            .get_view(self.env.ref("account.view_move_form").id, "form")["arch"]
        )
        if isinstance(arch, bytes):
            arch = arch.decode()
        self.assertNotIn('name="restart_validation"', arch)
        self.assertIn("payment_approval_blocked", arch)
        manager_arch = self.env["account.move"].get_view(
            self.env.ref("account.view_move_form").id, "form"
        )["arch"]
        if isinstance(manager_arch, bytes):
            manager_arch = manager_arch.decode()
        self.assertIn('name="restart_validation"', manager_arch)

    def test_manual_block_is_enforced(self):
        bill = self._bill(partner=self.partner_b)
        bill.action_toggle_block_payment()
        self.assertEqual(bill.payment_state, "blocked")
        self.assertFalse(bill.payment_approval_blocked)
        with self.assertRaises(UserError):
            self._pay(bill)
        bill.action_toggle_block_payment()
        self._pay(bill)

    # ------------------------------------------------------------------
    # Dos niveles: validación previa según la etiqueta del proveedor
    # ------------------------------------------------------------------

    def _two_levels(self):
        """Sumar un nivel previo para los proveedores con una etiqueta.

        Firma primero la regla de mayor secuencia; la del aprobador del
        proveedor pasa a «Aprobar por secuencia» para esperar su turno.
        """
        tag = self.env["res.partner.category"].create({"name": "Aprobación previa"})
        self.partner_a.category_id = tag
        base_rule = self.env.ref(
            "account_move_payment_tier_validation.tier_definition_vendor_bill_payment"
        )
        base_rule.approve_sequence = True
        return self.env["tier.definition"].create(
            {
                "name": "Validación previa",
                "model_id": self.env.ref("account.model_account_move").id,
                "review_type": "individual",
                "reviewer_id": self.other_user.id,
                "sequence": base_rule.sequence + 10,
                "approve_sequence": True,
                "company_id": False,
                "definition_domain": str(
                    [
                        ("move_type", "in", ["in_invoice", "in_receipt"]),
                        ("partner_id.category_id", "in", tag.ids),
                    ]
                ),
            }
        )

    def _blocked_message(self, bill):
        with self.assertRaises(UserError) as error:
            self._pay(bill)
        return error.exception.args[0]

    def test_two_levels_sign_in_order(self):
        self._two_levels()
        bill = self._bill()
        self.assertEqual(len(bill.review_ids), 2)
        self.assertTrue(bill.with_user(self.other_user).can_review)
        self.assertFalse(bill.with_user(self.approver).can_review)
        # El aprobador del proveedor todavía no puede firmar.
        bill.with_user(self.approver).action_payment_approval_validate()
        self.assertEqual(bill.payment_state, "blocked")
        # Con la primera firma el pago sigue bloqueado.
        bill.with_user(self.other_user).validate_tier()
        self.assertEqual(bill.validation_status, "pending")
        self.assertEqual(bill.payment_state, "blocked")
        with self.assertRaises(UserError):
            self._pay(bill)
        bill.invalidate_recordset(["can_review"])
        self.assertTrue(bill.with_user(self.approver).can_review)
        # Recién la última lo libera.
        bill.with_user(self.approver).validate_tier()
        self.assertEqual(bill.validation_status, "validated")
        self.assertEqual(bill.payment_state, "not_paid")
        self._pay(bill)

    def test_blocked_message_names_who_has_the_turn(self):
        self._two_levels()
        bill = self._bill()
        message = self._blocked_message(bill)
        self.assertIn(self.other_user.name, message)
        self.assertNotIn(self.approver.name, message)
        with self.assertRaises(UserError) as error:
            bill.action_toggle_block_payment()
        self.assertIn(self.other_user.name, error.exception.args[0])
        self.assertNotIn(self.approver.name, error.exception.args[0])
        bill.with_user(self.other_user).validate_tier()
        message = self._blocked_message(bill)
        self.assertIn(self.approver.name, message)
        self.assertNotIn(self.other_user.name, message)

    def test_blocked_message_single_level(self):
        bill = self._bill()
        self.assertIn(self.approver.name, self._blocked_message(bill))

    def test_two_levels_first_rejects(self):
        self._two_levels()
        bill = self._bill()
        bill.with_user(self.other_user).reject_tier()
        self.assertEqual(bill.validation_status, "rejected")
        self.assertEqual(bill.payment_state, "blocked")
        self.assertFalse(bill.with_user(self.approver).can_review)
        message = self._blocked_message(bill)
        self.assertIn(self.other_user.name, message)
        self.assertNotIn(self.approver.name, message)
        with self.assertRaises(UserError) as error:
            bill.action_toggle_block_payment()
        self.assertIn(self.other_user.name, error.exception.args[0])

    def test_two_levels_untagged_supplier_keeps_one(self):
        self._two_levels()
        self.partner_b.payment_approver_id = self.approver
        bill = self._bill(partner=self.partner_b)
        self.assertEqual(len(bill.review_ids), 1)
        bill.with_user(self.approver).validate_tier()
        self.assertEqual(bill.validation_status, "validated")
        self.assertEqual(bill.payment_state, "not_paid")
