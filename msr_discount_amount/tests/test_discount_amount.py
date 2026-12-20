import random

from lxml import html

from odoo import Command
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestDiscountAmount(AccountTestInvoicingCommon):

    @classmethod
    def setUpClass(cls, chart_template_ref=None):
        super().setUpClass(chart_template_ref=chart_template_ref)
        cls.env.user.groups_id += cls.env.ref('product.group_discount_per_so_line') + \
            cls.env.ref('sales_team.group_sale_manager')
        cls.company = cls.company_data['company']
        cls.inr = cls.company.currency_id
        cls.drill = cls.env['product.product'].create({
            'name': 'Drill', 'detailed_type': 'consu', 'list_price': 2350, 'taxes_id': False, 'invoice_policy': 'order'})
        cls.bit = cls.env['product.product'].create({
            'name': 'Bit', 'detailed_type': 'consu', 'list_price': 3.58, 'taxes_id': False, 'invoice_policy': 'order'})

    def _order(self, lines):
        return self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({'product_id': p.id, 'product_uom_qty': q, 'price_unit': u, 'tax_id': False})
                           for p, q, u in lines],
        })

    def _invoice(self, lines, post=False):
        move = self.env['account.move'].create({
            'move_type': 'out_invoice', 'partner_id': self.partner_a.id, 'invoice_date': '2026-12-20',
            'invoice_line_ids': [Command.create({'product_id': p.id, 'quantity': q, 'price_unit': u, 'tax_ids': False})
                                 for p, q, u in lines],
        })
        if post:
            move.action_post()
        return move

    def _assert_balanced(self, move):
        self.assertTrue(self.inr.is_zero(sum(move.line_ids.mapped('balance'))), "debit = credit")
        receivable = move.line_ids.filtered(lambda line: line.account_id.account_type == 'asset_receivable')
        self.assertAlmostEqual(abs(sum(receivable.mapped('balance'))), move.amount_total)

    # ---------------------------------------------------------------- both ways

    def test_percent_gives_amount(self):
        line = self._order([(self.drill, 2, 2350)]).order_line
        line.discount = 5
        self.assertAlmostEqual(line.discount_amount, 235)
        self.assertAlmostEqual(line.price_subtotal, 4465)
        self.assertFalse(line.discount_fixed)

    def test_amount_gives_exact_percent(self):
        line = self._order([(self.drill, 2, 2350)]).order_line
        line.discount_amount = 100
        self.assertTrue(line.discount_fixed)
        self.assertAlmostEqual(line.discount, 100 / 4700 * 100, places=8)
        self.assertAlmostEqual(line.discount_amount, 100)
        self.assertAlmostEqual(line.price_subtotal, 4600)

    def test_many_amounts_are_exact_to_the_paisa(self):
        """Any amount gives exactly that discount and exactly gross - amount, on orders and invoices."""
        rng = random.Random(17)
        order = self._order([(self.drill, 1, 1)] * 40)
        move = self._invoice([(self.drill, 1, 1)] * 40)
        for line in list(order.order_line) + list(move.invoice_line_ids):
            qty = rng.choice([1, 2, 3, 0.5, 1.25, 7, 12, 0.333, 144])
            price = rng.choice([3.58, 4.99, 2350, 13500, 0.75, 173500, 49.95, 1599.01, 38900])
            line.write({line._msr_qty_field: qty, 'price_unit': price})
            qty = line[line._msr_qty_field]  # rounded to the unit-of-measure precision
            gross = self.inr.round(qty * price)
            for amount in {self.inr.round(gross * share) for share in (0.01, 0.0333, 0.1, 0.5, 0.999)}:
                line.discount_amount = amount
                self.assertAlmostEqual(line.discount_amount, amount, places=2, msg=(qty, price, amount))
                self.assertAlmostEqual(line.price_subtotal, self.inr.round(gross - amount), places=2,
                                       msg=(qty, price, amount))

    def test_last_entered_is_kept(self):
        line = self._order([(self.drill, 2, 2350)]).order_line
        line.discount_amount = 100
        line.product_uom_qty = 4
        self.assertAlmostEqual(line.discount_amount, 100, msg="the amount stays")
        self.assertAlmostEqual(line.price_subtotal, 9300)
        line.price_unit = 2000
        self.assertAlmostEqual(line.discount_amount, 100)
        self.assertAlmostEqual(line.price_subtotal, 7900)
        line.discount = 10
        self.assertFalse(line.discount_fixed)
        line.product_uom_qty = 1  # Odoo puts back the list price on a change of quantity
        self.assertAlmostEqual(line.discount, 10, msg="the percentage stays")
        self.assertAlmostEqual(line.discount_amount, self.inr.round(line.price_unit * 0.1))

    def test_wrong_amounts_are_refused(self):
        line = self._order([(self.drill, 1, 2350)]).order_line
        for amount in (2350.01, -5):
            with self.assertRaises(ValidationError):
                line.discount_amount = amount
        line.discount_amount = 2350
        self.assertAlmostEqual(line.price_subtotal, 0)
        line.discount_amount = 2000
        line.price_unit = 1000  # the amount no longer fits: the line keeps its percentage, nothing is blocked
        self.assertFalse(line.discount_fixed)
        self.assertAlmostEqual(line.discount_amount, self.inr.round(1000 * 2000 / 2350))
        with self.assertRaises(ValidationError):
            line.discount = 120

    # ---------------------------------------------------------------- on screen

    def test_form_on_order(self):
        with Form(self.env['sale.order']) as form:
            form.partner_id = self.partner_a
            with form.order_line.new() as row:
                row.product_id = self.drill
                row.product_uom_qty = 2
                row.price_unit = 2350
                row.discount_amount = 100
                self.assertAlmostEqual(row.discount, 100 / 47, places=6)
                self.assertTrue(row.discount_fixed)
                self.assertAlmostEqual(row.price_subtotal, 4600)
                row.product_uom_qty = 3
                self.assertAlmostEqual(row.discount_amount, 100)
                self.assertAlmostEqual(row.price_subtotal, 6950)
                row.discount = round(row.discount, 2)  # what a click in the 2-decimal cell sends
                self.assertTrue(row.discount_fixed)
                self.assertAlmostEqual(row.discount_amount, 100)
                row.discount = 10
                self.assertFalse(row.discount_fixed)
                self.assertAlmostEqual(row.discount_amount, 705)
                row.product_uom_qty = 1
                self.assertAlmostEqual(row.discount_amount, 235)
                row.discount_amount = 2500
                self.assertAlmostEqual(row.discount, 10, msg="too large: refused on screen")
        order = form.record
        self.assertAlmostEqual(order.order_line.discount_amount, 235)
        self.assertAlmostEqual(order.amount_total, 2115)

    def test_form_on_invoice(self):
        with Form(self.env['account.move'].with_context(default_move_type='out_invoice')) as form:
            form.partner_id = self.partner_a
            form.invoice_date = '2026-12-20'
            with form.invoice_line_ids.new() as row:
                row.product_id = self.bit
                row.quantity = 7
                row.price_unit = 3.58
                row.tax_ids.clear()
                row.discount_amount = 1.06
                row.quantity = 10
                self.assertAlmostEqual(row.discount_amount, 1.06)
        move = form.record
        line = move.invoice_line_ids
        self.assertTrue(line.discount_fixed)
        self.assertAlmostEqual(line.price_subtotal, 34.74)
        self.assertAlmostEqual(move.amount_total, 34.74)
        move.action_post()
        self._assert_balanced(move)

    # ---------------------------------------------------------------- order to invoice

    def test_order_to_invoice(self):
        order = self._order([(self.drill, 10, 2350), (self.bit, 3, 3.58)])
        drill, bit = order.order_line
        drill.discount_amount = 1000
        bit.discount = 5
        self.assertAlmostEqual(order.msr_total_discount, 1000 + self.inr.round(10.74 * 0.05))
        order.action_confirm()
        drill.qty_delivered = 4
        bit.qty_delivered = 3
        self.drill.invoice_policy = self.bit.invoice_policy = 'delivery'
        invoice = order._create_invoices()
        line = invoice.invoice_line_ids.filtered(lambda l: l.product_id == self.drill)
        self.assertFalse(line.discount_fixed, "the invoice takes the percentage")
        self.assertAlmostEqual(line.discount_amount, 400, msg="4 of 10 get 4/10 of the discount")
        self.assertAlmostEqual(line.price_subtotal, 9000)
        invoice.action_post()
        self._assert_balanced(invoice)
        drill.qty_delivered = 10
        rest = order._create_invoices()
        rest.action_post()
        self.assertAlmostEqual(sum((invoice + rest).invoice_line_ids.filtered(
            lambda l: l.product_id == self.drill).mapped('discount_amount')), 1000, msg="never given twice")
        self.assertAlmostEqual(invoice.amount_total + rest.amount_total, order.amount_total)

    # ---------------------------------------------------------------- accounting

    def test_journal_entry_is_net(self):
        income = self.company_data['default_account_revenue']
        self.assertFalse(self.company.account_discount_expense_allocation_id, "no separate discount account")
        move = self._invoice([(self.drill, 2, 2350), (self.bit, 7, 3.58)])
        move.invoice_line_ids[0].discount_amount = 100
        move.invoice_line_ids[1].discount = 10
        move.action_post()
        self._assert_balanced(move)
        credited = -sum(move.line_ids.filtered(lambda line: line.account_id == income).mapped('balance'))
        self.assertAlmostEqual(credited, 4600 + self.inr.round(25.06 * 0.9))
        self.assertEqual(set(move.line_ids.mapped('display_type')), {'product', 'payment_term'})
        self.assertAlmostEqual(move.msr_total_discount, 100 + self.inr.round(25.06 * 0.1))

        if 'msr_picking_ids' in move._fields:  # with msr_invoice_delivery the goods leave first
            for picking in move.msr_picking_ids:
                for stock_move in picking.move_ids:
                    stock_move.quantity = stock_move.product_uom_qty
                picking.button_validate()
            self.assertEqual(len(move.msr_picking_ids.move_ids), 2, "no delivery for a discount")
        refund = move._reverse_moves()
        self.assertAlmostEqual(refund.amount_total, move.amount_total)
        self.assertAlmostEqual(refund.invoice_line_ids[0].discount_amount, 100)
        refund.action_post()
        self._assert_balanced(refund)

    def test_tax_is_on_the_discounted_price(self):
        tax = self.company_data['default_tax_sale']
        move = self._invoice([(self.drill, 2, 2350)])
        move.invoice_line_ids.tax_ids = tax
        move.invoice_line_ids.discount_amount = 100
        self.assertAlmostEqual(move.amount_untaxed, 4600)
        self.assertAlmostEqual(move.amount_tax, self.inr.round(4600 * tax.amount / 100))
        move.action_post()
        self._assert_balanced(move)

    def test_payment_of_a_discounted_invoice(self):
        move = self._invoice([(self.drill, 1, 2350)])
        move.invoice_line_ids.discount_amount = 350
        move.action_post()
        self.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=move.ids).create({}).action_create_payments()
        self.assertIn(move.payment_state, ('paid', 'in_payment'))
        self.assertAlmostEqual(move.amount_residual, 0)

    # ---------------------------------------------------------------- invoice wizard

    def _wizard(self, move, **values):
        return self.env['account.move.discount'].create({'move_id': move.id, **values}).action_apply_discount()

    def test_wizard_on_all_lines(self):
        move = self._invoice([(self.drill, 2, 2350), (self.bit, 7, 3.58)])
        move.invoice_line_ids[0].discount_amount = 100
        self._wizard(move, discount_type='sol_discount', discount_percentage=0.1)
        self.assertEqual(move.invoice_line_ids.mapped('discount'), [10, 10])
        self.assertFalse(any(move.invoice_line_ids.mapped('discount_fixed')))
        self.assertAlmostEqual(move.amount_total, self.inr.round(4700 * 0.9) + self.inr.round(25.06 * 0.9))

    def test_wizard_fixed_amount_and_global(self):
        move = self._invoice([(self.drill, 2, 2350), (self.bit, 7, 3.58)])
        before = move.amount_total
        self._wizard(move, discount_type='amount', discount_amount=125.5)
        self.assertAlmostEqual(move.amount_total, before - 125.5)
        self._wizard(move, discount_type='so_discount', discount_percentage=0.05)
        discount_lines = move.invoice_line_ids.filtered(lambda line: line._msr_is_discount_line())
        self.assertEqual(len(discount_lines), 2)
        self.assertAlmostEqual(discount_lines[1].price_subtotal, -self.inr.round(before * 0.05))
        self.assertFalse(any(discount_lines.mapped('discount_amount')), "no discount on a discount line")
        self.assertAlmostEqual(move.msr_total_discount, 125.5 + self.inr.round(before * 0.05))
        self.assertEqual(self.company.sale_discount_product_id.detailed_type, 'service')
        move.action_post()
        self._assert_balanced(move)
        if 'msr_picking_ids' in move._fields:
            self.assertNotIn(self.company.sale_discount_product_id, move.msr_picking_ids.move_ids.product_id)

    def test_wizard_refuses(self):
        move = self._invoice([(self.drill, 1, 2350)])
        with self.assertRaises(UserError):
            self._wizard(move, discount_type='amount', discount_amount=2400)
        with self.assertRaises(ValidationError):
            self._wizard(move, discount_type='so_discount', discount_percentage=1.5)
        move.action_post()
        with self.assertRaises(UserError):
            move.action_msr_open_discount_wizard()
        with self.assertRaises(UserError):
            self._wizard(move, discount_type='amount', discount_amount=10)
        bill = self.env['account.move'].create({'move_type': 'in_invoice', 'partner_id': self.partner_a.id})
        with self.assertRaises(UserError):
            bill.action_msr_open_discount_wizard()

    def test_wizard_access(self):
        clerk = new_test_user(self.env, 'disc_clerk', 'account.group_account_invoice,product.group_discount_per_so_line',
                              company_id=self.company.id, company_ids=[Command.set(self.company.ids)])
        move = self._invoice([(self.drill, 1, 2350)])
        self._wizard(move, discount_type='amount', discount_amount=1)  # creates the discount product
        self.env['account.move.discount'].with_user(clerk).create({
            'move_id': move.id, 'discount_type': 'amount', 'discount_amount': 10}).action_apply_discount()
        self.assertAlmostEqual(move.amount_total, 2339)

    # ---------------------------------------------------------------- print

    def test_print(self):
        move = self._invoice([(self.drill, 2, 2350), (self.bit, 7, 3.58)])
        move.invoice_line_ids[0].discount_amount = 100
        self._wizard(move, discount_type='amount', discount_amount=50)
        move.action_post()
        page = html.fromstring(self.env['ir.actions.report']._render_qweb_html('account.account_invoices', move.ids)[0])
        text = page.text_content()
        self.assertIn('Disc. Amount', text)
        self.assertIn('2.13', text, "percentage with 2 decimals")
        self.assertNotIn('2.1276595', text)
        self.assertEqual(len(page.xpath("//tr[hasclass('o_msr_total_discount')]")), 1)
        self.assertIn('150.00', page.xpath("//tr[hasclass('o_msr_total_discount')]")[0].text_content())

        order = self._order([(self.drill, 2, 2350)])
        order.order_line.discount_amount = 100
        page = html.fromstring(self.env['ir.actions.report']._render_qweb_html('sale.action_report_saleorder', order.ids)[0])
        self.assertIn('Disc. Amount', page.text_content())
        self.assertEqual(len(page.xpath("//tr[hasclass('o_msr_total_discount')]")), 1)

        plain = self._order([(self.drill, 1, 2350)])
        page = html.fromstring(self.env['ir.actions.report']._render_qweb_html('sale.action_report_saleorder', plain.ids)[0])
        self.assertNotIn('Disc. Amount', page.text_content())
        self.assertFalse(page.xpath("//tr[hasclass('o_msr_total_discount')]"))

    def test_pricelist_that_shows_discounts(self):
        """A pricelist that prints its discount fills Disc.% itself; an amount typed by hand still wins."""
        self.env.user.groups_id += self.env.ref('product.group_product_pricelist')
        pricelist = self.env['product.pricelist'].create({
            'name': 'Shown discount', 'discount_policy': 'without_discount',
            'item_ids': [Command.create({'compute_price': 'percentage', 'percent_price': 10, 'applied_on': '3_global'})],
        })
        with Form(self.env['sale.order']) as form:
            form.partner_id = self.partner_a
            form.pricelist_id = pricelist
            with form.order_line.new() as row:
                row.product_id = self.drill
                self.assertAlmostEqual(row.discount, 10)
                self.assertAlmostEqual(row.discount_amount, 235)
                row.discount_amount = 100
                row.product_uom_qty = 2
                self.assertAlmostEqual(row.discount_amount, 100)
                self.assertAlmostEqual(row.price_subtotal, 4600)
        line = form.record.order_line
        self.assertAlmostEqual(line.price_subtotal, 4600)
        line.product_uom_qty = 3
        self.assertAlmostEqual(line.discount_amount, 100)
        self.assertAlmostEqual(line.price_subtotal, 6950)

    # ---------------------------------------------------------------- found in review

    def test_import_with_amount_only(self):
        """A line created with Disc. Amount alone (import, API) gets the right totals."""
        order = self.env['sale.order'].create({'partner_id': self.partner_a.id, 'order_line': [Command.create({
            'product_id': self.drill.id, 'product_uom_qty': 2, 'tax_id': False, 'discount_amount': 100})]})
        line = order.order_line
        self.env.invalidate_all()
        self.assertAlmostEqual(line.discount_amount, 100)
        self.assertAlmostEqual(line.price_subtotal, 4600)
        self.assertAlmostEqual(order.amount_total, 4600)
        move = self.env['account.move'].create({'move_type': 'out_invoice', 'partner_id': self.partner_a.id,
            'invoice_line_ids': [Command.create({'product_id': self.drill.id, 'quantity': 2, 'price_unit': 2350,
                                                 'tax_ids': False, 'discount_amount': 100})]})
        self.env.invalidate_all()
        self.assertAlmostEqual(move.amount_total, 4600)

    def test_partial_credit_note_gets_its_share(self):
        move = self._invoice([(self.drill, 2, 2350)])
        move.invoice_line_ids.discount_amount = 100
        move.action_post()
        if 'msr_picking_ids' in move._fields:
            for picking in move.msr_picking_ids:
                for stock_move in picking.move_ids:
                    stock_move.quantity = stock_move.product_uom_qty
                picking.button_validate()
        refund = move._reverse_moves()
        with Form(refund) as form:
            with form.invoice_line_ids.edit(0) as row:
                row.quantity = 1
        self.assertAlmostEqual(refund.invoice_line_ids.discount_amount, 50, msg="half returned, half the discount")
        self.assertAlmostEqual(refund.amount_total, 2300)

    def test_duplicate_takes_the_percentage(self):
        order = self._order([(self.drill, 2, 2350)])
        order.order_line.discount_amount = 100
        copy = order.copy()
        self.assertFalse(copy.order_line.discount_fixed)
        self.assertAlmostEqual(copy.order_line.discount_amount, 100)

    def test_zero_quantity_and_other_product_do_not_block(self):
        line = self._order([(self.drill, 2, 2350)]).order_line
        line.discount_amount = 100
        line.product_uom_qty = 0
        self.assertFalse(line.discount_fixed)
        self.assertAlmostEqual(line.discount_amount, 0)
        line.product_uom_qty = 2
        line.discount_amount = 100
        line.product_id = self.bit
        self.assertLessEqual(line.discount_amount, line.price_unit * line.product_uom_qty)
        self.assertGreaterEqual(line.price_subtotal, 0)

    def test_negative_line(self):
        move = self._invoice([(self.drill, -1, 2350)])
        line = move.invoice_line_ids
        line.discount = 10
        self.assertAlmostEqual(line.discount_amount, -235)
        for typed in (100, -100):
            line.discount_amount = typed
            self.assertAlmostEqual(line.discount, 100 / 23.5, places=6)
            self.assertAlmostEqual(line.price_subtotal, -2250)

    def test_purchase_order_report_untouched(self):
        if 'purchase.order' not in self.env:
            self.skipTest("purchase is not installed")
        po = self.env['purchase.order'].create({'partner_id': self.partner_a.id, 'order_line': [
            Command.create({'product_id': self.drill.id, 'product_qty': 1, 'price_unit': 10, 'taxes_id': False})]})
        page = html.fromstring(self.env['ir.actions.report']._render_qweb_html('purchase.action_report_purchase_order', po.ids)[0])
        self.assertFalse(page.xpath("//tr[hasclass('o_msr_total_discount')]"))
