from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.tests import Form, tagged

from odoo.addons.stock_account.tests.test_anglo_saxon_valuation_reconciliation_common import (
    ValuationReconciliationTestCommon,
)


@tagged('post_install', '-at_install')
class TestInvoiceDelivery(ValuationReconciliationTestCommon):

    @classmethod
    def setUpClass(cls, chart_template_ref=None):
        super().setUpClass(chart_template_ref=chart_template_ref)
        cls.company = cls.company_data['company']
        cls.warehouse = cls.company_data['default_warehouse']
        cls.stock = cls.warehouse.lot_stock_id
        cls.interim = cls.company_data['default_account_stock_out']
        cls.valuation = cls.company_data['default_account_stock_valuation']
        cls.env.user.groups_id += cls.env.ref('stock.group_stock_manager')
        cls.env.user.groups_id += cls.env.ref('sales_team.group_sale_manager')
        cls.stock_account_product_categ.property_cost_method = 'average'
        cls.company.msr_invoice_delivery = True
        cls.company.msr_invoice_delivery_auto = False
        cls.product = cls._product('Drill')
        cls.product_b = cls._product('Hammer')
        cls.service = cls._product('Installation', detailed_type='service', categ_id=cls.env.ref('product.product_category_all').id)
        cls.battery = cls._product('Battery', tracking='serial')
        cls._receive(cls.product, 20, 100)
        cls._receive(cls.product_b, 20, 50)

    # ------------------------------------------------------------------ helpers

    @classmethod
    def _product(cls, name, **vals):
        return cls.env['product.product'].create({
            'name': name, 'detailed_type': 'product', 'list_price': 150,
            'categ_id': cls.stock_account_product_categ.id, 'taxes_id': [Command.clear()], **vals})

    @classmethod
    def _receive(cls, product, quantity, cost, lots=()):
        move = cls.env['stock.move'].create({
            'name': product.name, 'product_id': product.id, 'product_uom_qty': quantity,
            'product_uom': product.uom_id.id, 'price_unit': cost,
            'location_id': cls.env.ref('stock.stock_location_suppliers').id,
            'location_dest_id': cls.stock.id, 'picking_type_id': cls.warehouse.in_type_id.id})
        move._action_confirm()
        if lots:
            move.move_line_ids.unlink()
            move.move_line_ids = [Command.create({
                'product_id': product.id, 'product_uom_id': product.uom_id.id, 'quantity': 1,
                'lot_name': lot, 'location_id': move.location_id.id,
                'location_dest_id': move.location_dest_id.id}) for lot in lots]
        else:
            move.quantity = quantity
        move.picked = True
        move._action_done()

    def _invoice(self, lines, post=True, **vals):
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice', 'partner_id': self.partner_a.id,
            'invoice_date': fields.Date.today(), 'invoice_payment_term_id': False,
            'invoice_line_ids': [Command.create({
                'product_id': product.id, 'quantity': quantity, 'price_unit': 150,
                'tax_ids': [Command.clear()]}) for product, quantity in lines], **vals})
        if post:
            invoice.action_post()
        return invoice

    def _credit(self, invoice, quantities=None, post=True, **vals):
        wizard = self.env['account.move.reversal'].with_context(
            active_model='account.move', active_ids=invoice.ids).create({'journal_id': invoice.journal_id.id})
        refund = self.env['account.move'].browse(wizard.refund_moves()['res_id'])
        for line in refund.invoice_line_ids:
            if quantities is not None:
                line.quantity = quantities.get(line.product_id, 0)
        if vals:
            refund.write(vals)
        if post:
            refund.action_post()
        return refund

    def _validate(self, pickings):
        for picking in pickings.filtered(lambda p: p.state not in ('done', 'cancel')):
            for move in picking.move_ids:
                move.quantity = move.product_uom_qty
            picking.move_ids.picked = True
            picking.button_validate()
            self.assertEqual(picking.state, 'done')

    def _live(self, move):
        return move._msr_pickings().filtered(lambda p: p.state != 'cancel')

    def _on_hand(self, product):
        product.invalidate_recordset()
        return product.qty_available

    def _balance(self, account):
        return sum(self.env['account.move.line'].search([
            ('account_id', '=', account.id), ('parent_state', '=', 'posted')]).mapped('balance'))

    def _assert_interim_clear(self):
        self.assertAlmostEqual(self._balance(self.interim), 0, 2)
        self.assertFalse(self.env['account.move.line'].search([
            ('account_id', '=', self.interim.id), ('parent_state', '=', 'posted'),
            ('reconciled', '=', False), ('balance', '!=', 0)]))

    def _cogs(self, move):
        return sum(move.line_ids.filtered(
            lambda l: l.display_type == 'cogs' and l.account_id != self.interim).mapped('balance'))

    def _sale_order(self, quantity=2, policy='order'):
        self.product.invoice_policy = policy
        order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id, 'warehouse_id': self.warehouse.id,
            'order_line': [Command.create({
                'product_id': self.product.id, 'product_uom_qty': quantity, 'price_unit': 150,
                'tax_id': [Command.clear()]})]})
        order.action_confirm()
        return order

    # ------------------------------------------------------------------ direct invoice

    def test_direct_invoice_creates_one_delivery(self):
        invoice = self._invoice([(self.product, 3), (self.product_b, 2), (self.service, 1)])
        picking = self._live(invoice)
        self.assertEqual(len(picking), 1)
        self.assertEqual(picking.state, 'assigned')
        self.assertEqual(picking.picking_type_id, self.warehouse.out_type_id)
        self.assertEqual(picking.partner_id, self.partner_a)
        self.assertEqual(picking.origin, invoice.name)
        self.assertEqual(picking.msr_invoice_id, invoice)
        self.assertEqual({m.product_id: m.product_uom_qty for m in picking.move_ids},
                         {self.product: 3, self.product_b: 2})
        self.assertEqual(invoice.msr_delivery_state, 'pending')
        self.assertEqual(self._on_hand(self.product), 20)
        self._validate(picking)
        self.assertEqual(self._on_hand(self.product), 17)
        self.assertEqual(invoice.msr_delivery_state, 'done')
        self.assertEqual(self._cogs(invoice), 400)
        self.assertAlmostEqual(self._balance(self.valuation), 3000 - 400, 2)
        self._assert_interim_clear()

    def test_default_keys_of_the_form_do_not_leak(self):
        self.company.msr_invoice_delivery_auto = True
        invoice = self._invoice([(self.product, 1)], post=False)
        invoice.with_context(default_move_type='out_invoice', default_partner_id=self.partner_b.id,
                             default_state='draft').action_post()
        picking = self._live(invoice)
        self.assertEqual(picking.state, 'done')
        self.assertEqual(picking.move_type, 'direct')
        self.assertEqual(picking.partner_id, self.partner_a)
        self.assertEqual(picking.move_ids.stock_valuation_layer_ids.account_move_id.move_type, 'entry')
        self._assert_interim_clear()

    def test_form_view(self):
        form = Form(self.env['account.move'].with_context(default_move_type='out_invoice'))
        form.partner_id = self.partner_a
        with form.invoice_line_ids.new() as line:
            line.product_id = self.product
            line.quantity = 25
        self.assertTrue(form.msr_show_delivery_option)
        self.assertTrue(form.msr_create_delivery)
        self.assertIn('Drill', form.msr_stock_warning)
        with form.invoice_line_ids.edit(0) as line:
            line.quantity = 2
        self.assertFalse(form.msr_stock_warning)
        invoice = form.save()
        invoice.action_post()
        self.assertEqual(self._live(invoice).move_ids.product_uom_qty, 2)
        self.assertEqual(invoice.action_msr_view_pickings()['res_id'], self._live(invoice).id)

    def test_no_delivery_cases(self):
        self.assertFalse(self._live(self._invoice([(self.service, 1)])))
        self.assertFalse(self._live(self._invoice([(self.product, 1)], msr_create_delivery=False)))
        self.company.msr_invoice_delivery = False
        self.assertFalse(self._live(self._invoice([(self.product, 1)], msr_create_delivery=True)))

    def test_vendor_bill_untouched(self):
        bill = self._invoice([(self.product, 1)], move_type='in_invoice')
        self.assertFalse(bill.msr_create_delivery)
        self.assertFalse(self._live(bill))
        bill.button_draft()
        bill.button_cancel()
        self.assertEqual(bill.state, 'cancel')

    def test_same_product_twice_and_other_unit(self):
        dozen = self.env.ref('uom.product_uom_dozen')
        invoice = self._invoice([(self.product, 2), (self.product, 1)], post=False)
        invoice.invoice_line_ids[1].product_uom_id = dozen
        invoice.action_post()
        self.assertEqual(sum(self._live(invoice).move_ids.mapped('product_qty')), 14)
        self._validate(self._live(invoice))
        self.assertEqual(self._cogs(invoice), 1400)
        self._assert_interim_clear()

    def test_missing_stock_waits(self):
        self.company.msr_invoice_delivery_auto = True
        invoice = self._invoice([(self.product, 25)])
        picking = self._live(invoice)
        self.assertNotEqual(picking.state, 'done')
        self.assertEqual(self._on_hand(self.product), 20)

    def test_batch_posting(self):
        invoices = self._invoice([(self.product, 1)], post=False) | self._invoice([(self.product, 2)], post=False)
        invoices.action_post()
        self.assertEqual([self._live(i).move_ids.product_uom_qty for i in invoices], [1, 2])
        self.assertEqual(len(invoices._msr_pickings()), 2)

    def test_future_invoice_waits_for_its_date(self):
        invoice = self._invoice([(self.product, 1)], post=False,
                                invoice_date=fields.Date.today() + timedelta(days=5),
                                date=fields.Date.today() + timedelta(days=5), auto_post='at_date')
        invoice._post(soft=True)
        self.assertEqual(invoice.state, 'draft')
        self.assertFalse(self._live(invoice))

    def test_billing_user_without_stock_rights(self):
        self.company.msr_invoice_delivery_auto = True
        user = self.env['res.users'].create({
            'name': 'Biller', 'login': 'msr_biller', 'company_id': self.company.id,
            'company_ids': [Command.set(self.company.ids)],
            'groups_id': [Command.set(self.env.ref('account.group_account_invoice').ids)]})
        invoice = self._invoice([(self.product, 2)], post=False).with_user(user)
        self.assertFalse(user.has_group('stock.group_stock_user'))
        invoice.action_post()
        self.assertEqual(invoice.msr_delivery_state, 'done')
        refund = self._credit(invoice)
        self.assertEqual(refund.msr_delivery_state, 'done')
        self.assertEqual(self._on_hand(self.product), 20)

    # ------------------------------------------------------------------ sales orders

    def test_sale_order_invoice_has_no_second_delivery(self):
        for policy, deliver_first in (('order', False), ('order', True), ('delivery', True)):
            with self.subTest(policy=policy, deliver_first=deliver_first):
                order = self._sale_order(policy=policy)
                if deliver_first:
                    self._validate(order.picking_ids)
                invoice = order._create_invoices()
                self.assertFalse(invoice.msr_show_delivery_option)
                before = self.env['stock.picking'].search_count([])
                invoice.action_post()
                invoice.button_draft()
                invoice.action_post()
                self.assertEqual(self.env['stock.picking'].search_count([]), before)
                self.assertFalse(self._live(invoice))
                if not deliver_first:
                    self._validate(order.picking_ids)
                self._credit(invoice)
                self.assertEqual(self.env['stock.picking'].search_count([]), before)

    def test_sale_order_invoice_with_lines_typed_again(self):
        order = self._sale_order()
        invoice = order._create_invoices()
        invoice.invoice_line_ids.unlink()
        invoice.invoice_line_ids = [Command.create({'product_id': self.product.id, 'quantity': 2, 'price_unit': 150})]
        self.assertFalse(invoice.invoice_line_ids.sale_line_ids)
        invoice.action_post()
        self.assertFalse(self._live(invoice))

    def test_sale_order_invoice_with_an_extra_product(self):
        order = self._sale_order()
        invoice = order._create_invoices()
        invoice.invoice_line_ids = [Command.create({'product_id': self.product_b.id, 'quantity': 1, 'price_unit': 70})]
        self.assertIn('Hammer', invoice.msr_stock_warning)
        invoice.action_post()
        self.assertFalse(self._live(invoice))

    def test_down_payment(self):
        order = self._sale_order()
        wizard = self.env['sale.advance.payment.inv'].with_context(
            active_model='sale.order', active_ids=order.ids, active_id=order.id,
        ).create({'advance_payment_method': 'percentage', 'amount': 50})
        wizard.create_invoices()
        order.invoice_ids.action_post()
        self.assertFalse(self._live(order.invoice_ids))

    # ------------------------------------------------------------------ draft / cancel / delete

    def test_reset_to_draft_before_the_delivery(self):
        invoice = self._invoice([(self.product, 3)])
        first = self._live(invoice)
        invoice.button_draft()
        self.assertEqual(first.state, 'cancel')
        invoice.invoice_line_ids.quantity = 5
        invoice.action_post()
        self.assertEqual(self._live(invoice).move_ids.product_uom_qty, 5)
        invoice.button_draft()
        invoice.button_cancel()
        self.assertEqual(invoice.state, 'cancel')
        self.assertFalse(self._live(invoice))

    def test_reset_to_draft_after_the_delivery(self):
        invoice = self._invoice([(self.product, 3)])
        self._validate(self._live(invoice))
        # Unchanged: nothing moves again.
        invoice.button_draft()
        invoice.action_post()
        self.assertEqual(len(self._live(invoice)), 1)
        self._assert_interim_clear()
        # More: only the difference is delivered.
        invoice.button_draft()
        invoice.invoice_line_ids.quantity = 5
        invoice.action_post()
        extra = self._live(invoice).filtered(lambda p: p.state != 'done')
        self.assertEqual(extra.move_ids.product_uom_qty, 2)
        self._validate(extra)
        self.assertEqual(self._on_hand(self.product), 15)
        self._assert_interim_clear()
        # Less: the difference comes back.
        invoice.button_draft()
        invoice.invoice_line_ids.quantity = 1
        invoice.action_post()
        back = self._live(invoice).filtered(lambda p: p.state != 'done')
        self.assertTrue(all(p.picking_type_code == 'incoming' for p in back))
        self.assertEqual(sum(back.move_ids.mapped('product_uom_qty')), 4)
        self._validate(back)
        self.assertEqual(self._on_hand(self.product), 19)
        self.assertAlmostEqual(self._balance(self.interim), 0, 2)
        # Once more without a change.
        count = len(self._live(invoice))
        invoice.button_draft()
        invoice.action_post()
        self.assertEqual(len(self._live(invoice)), count)

    def test_product_replaced_after_the_delivery(self):
        invoice = self._invoice([(self.product, 2)])
        self._validate(self._live(invoice))
        invoice.button_draft()
        invoice.invoice_line_ids.unlink()
        invoice.invoice_line_ids = [Command.create({'product_id': self.product_b.id, 'quantity': 2, 'price_unit': 70})]
        invoice.action_post()
        self._validate(self._live(invoice))
        self.assertEqual((self._on_hand(self.product), self._on_hand(self.product_b)), (20, 18))
        self.assertAlmostEqual(self._balance(self.interim), 0, 2)

    def test_partial_delivery_then_draft(self):
        invoice = self._invoice([(self.product, 5)])
        picking = self._live(invoice)
        picking.move_ids.quantity = 2
        picking.move_ids.picked = True
        picking.with_context(skip_backorder=True).button_validate()
        self.assertEqual(invoice.msr_delivery_state, 'partial')
        invoice.button_draft()
        self.assertEqual(self._live(invoice), picking)
        invoice.action_post()
        self.assertEqual(self._live(invoice).filtered(lambda p: p.state != 'done').move_ids.product_uom_qty, 3)

    def test_cancel_and_delete_are_blocked_after_the_delivery(self):
        invoice = self._invoice([(self.product, 3)])
        picking = self._live(invoice)
        self._validate(picking)
        invoice.button_draft()
        with self.assertRaises(UserError):
            invoice.button_cancel()
        with self.assertRaises(UserError):
            invoice.with_context(force_delete=True).unlink()
        self._return_by_hand(picking, 3)
        invoice.button_cancel()
        self.assertEqual(invoice.state, 'cancel')

    def _return_by_hand(self, picking, quantity):
        wizard = self.env['stock.return.picking'].with_context(
            active_id=picking.id, active_ids=picking.ids, active_model='stock.picking').create({'picking_id': picking.id})
        wizard.product_return_moves.quantity = quantity
        returned = self.env['stock.picking'].browse(wizard.create_returns()['res_id'])
        self._validate(returned)
        return returned

    def test_return_by_hand(self):
        invoice = self._invoice([(self.product, 3)])
        self._validate(self._live(invoice))
        self._return_by_hand(self._live(invoice), 1)
        # Confirming again does not send the returned piece a second time.
        invoice.button_draft()
        invoice.action_post()
        self.assertEqual(len(self._live(invoice)), 2)
        invoice.button_draft()
        invoice.invoice_line_ids.quantity = 2
        invoice.action_post()
        self.assertEqual(len(self._live(invoice)), 2)
        # A full credit note only brings back what is still with the customer.
        refund = self._credit(invoice)
        self.assertEqual(self._live(refund).move_ids.product_uom_qty, 2)
        self._validate(self._live(refund))
        self.assertEqual(self._on_hand(self.product), 20)

    def test_return_by_hand_then_credit_note(self):
        invoice = self._invoice([(self.product, 3)])
        self._validate(self._live(invoice))
        self._return_by_hand(self._live(invoice), 3)
        refund = self._credit(invoice)
        self.assertFalse(self._live(refund) - self._live(invoice))
        self.assertEqual(self._on_hand(self.product), 20)
        self.assertAlmostEqual(self._balance(self.interim), 0, 2)

    def test_cost_changed_before_confirming_again(self):
        invoice = self._invoice([(self.product, 10)])
        self._validate(self._live(invoice))
        invoice.button_draft()
        self._receive(self.product, 10, 200)
        self.assertEqual(self.product.standard_price, 150)
        invoice.action_post()
        self.assertEqual(self._cogs(invoice), 1000)
        self._assert_interim_clear()

    # ------------------------------------------------------------------ credit notes

    def test_credit_notes(self):
        invoice = self._invoice([(self.product, 5), (self.service, 1)])
        self._validate(self._live(invoice))
        self._receive(self.product, 15, 200)
        first = self._credit(invoice, {self.product: 2})
        receipt = self._live(first)
        self.assertEqual(receipt.picking_type_code, 'incoming')
        self.assertEqual(receipt.move_ids.product_uom_qty, 2)
        self.assertEqual(receipt.move_ids.origin_returned_move_id.msr_invoice_id, invoice)
        self._validate(receipt)
        self.assertEqual(self._on_hand(self.product), 32)
        self.assertEqual(sum(receipt.move_ids.stock_valuation_layer_ids.mapped('value')), 200)
        self._assert_interim_clear()
        # The second credit note cannot bring back more than what is left.
        second = self._credit(invoice, {self.product: 5})
        self.assertEqual(self._live(second).move_ids.product_uom_qty, 3)
        # The invoice does not take the credited goods as missing.
        count = len(self._live(invoice))
        invoice.button_draft()
        invoice.action_post()
        self.assertEqual(len(self._live(invoice)), count)

    def test_credit_note_reset_to_draft(self):
        invoice = self._invoice([(self.product, 5)])
        self._validate(self._live(invoice))
        refund = self._credit(invoice, {self.product: 3})
        refund.button_draft()
        self.assertFalse(self._live(refund))
        refund.action_post()
        self._validate(self._live(refund))
        self.assertEqual(self._on_hand(self.product), 18)
        refund.button_draft()
        refund.invoice_line_ids.quantity = 1
        refund.action_post()
        out = self._live(refund).filtered(lambda p: p.state != 'done')
        self.assertEqual(out.move_ids.product_uom_qty, 2)
        self._validate(out)
        self.assertEqual(self._on_hand(self.product), 16)
        self.assertAlmostEqual(self._balance(self.interim), 0, 2)

    def test_price_correction(self):
        invoice = self._invoice([(self.product, 5)])
        self._validate(self._live(invoice))
        refund = self._credit(invoice, msr_create_delivery=False)
        self.assertFalse(self._live(refund))
        self.assertEqual(self._cogs(refund), 0)
        self._assert_interim_clear()

    def test_credit_note_while_the_delivery_waits(self):
        invoice = self._invoice([(self.product, 5)])
        refund = self._credit(invoice, post=False)
        with self.assertRaises(UserError):
            refund.action_post()
        self._live(invoice).action_cancel()
        refund.action_post()
        self.assertFalse(self._live(refund))
        self.assertAlmostEqual(self._balance(self.interim), 0, 2)

    def test_reverse_and_create_invoice(self):
        self.company.msr_invoice_delivery_auto = True
        invoice = self._invoice([(self.product, 4)])
        self.assertEqual(self._on_hand(self.product), 16)
        wizard = self.env['account.move.reversal'].with_context(
            active_model='account.move', active_ids=invoice.ids).create({'journal_id': invoice.journal_id.id})
        new_invoice = self.env['account.move'].browse(wizard.modify_moves()['res_id'])
        self.assertEqual(self._on_hand(self.product), 20)
        self.assertEqual(new_invoice.state, 'draft')
        self.assertFalse(self._live(new_invoice))
        new_invoice.action_post()
        self.assertEqual(self._on_hand(self.product), 16)
        self.assertAlmostEqual(self._balance(self.interim), 0, 2)

    def test_credit_note_without_an_invoice(self):
        refund = self._invoice([(self.product, 2)], move_type='out_refund')
        receipt = self._live(refund)
        self.assertEqual(receipt.picking_type_code, 'incoming')
        self._validate(receipt)
        self.assertEqual(self._on_hand(self.product), 22)
        self._assert_interim_clear()

    def test_exchange_on_one_invoice(self):
        self.company.msr_invoice_delivery_auto = True
        invoice = self._invoice([(self.product, -1), (self.product_b, 2)])
        self.assertEqual(len(self._live(invoice)), 2)
        self.assertEqual((self._on_hand(self.product), self._on_hand(self.product_b)), (21, 18))
        self.assertAlmostEqual(self._balance(self.interim), 0, 2)

    def test_credit_note_of_an_invoice_older_than_the_module(self):
        invoice = self._invoice([(self.product, 2)], msr_create_delivery=False)
        refund = self._credit(invoice, msr_create_delivery=True)
        self.assertFalse(self._live(refund))
        self.assertAlmostEqual(self._balance(self.interim), 0, 2)

    # ------------------------------------------------------------------ serial numbers, steps

    def test_serial_numbers(self):
        self.company.msr_invoice_delivery_auto = True
        self._receive(self.battery, 3, 900, lots=('SN1', 'SN2', 'SN3'))
        invoice = self._invoice([(self.battery, 1)])
        picking = self._live(invoice)
        self.assertEqual(picking.state, 'assigned', 'A user has to check the serial number')
        picking.move_line_ids.lot_id = self.env['stock.lot'].search([
            ('name', '=', 'SN3'), ('product_id', '=', self.battery.id)])
        self._validate(picking)
        self.assertEqual([v['lot_name'] for v in invoice._get_invoiced_lot_values()], ['SN3'])
        refund = self._credit(invoice)
        self.assertEqual(self._live(refund).move_line_ids.lot_id.name, 'SN3')
        self._validate(self._live(refund))
        self.assertEqual([v['lot_name'] for v in refund._get_invoiced_lot_values()], ['SN3'])
        self._assert_interim_clear()

    def test_automatic_validation(self):
        self.company.msr_invoice_delivery_auto = True
        invoice = self._invoice([(self.product, 3)])
        self.assertEqual(self._live(invoice).state, 'done')
        self.assertEqual(self._on_hand(self.product), 17)
        self._assert_interim_clear()
        refund = self._credit(invoice, {self.product: 1})
        self.assertEqual(self._live(refund).state, 'done')
        self.assertEqual(self._on_hand(self.product), 18)
        self._assert_interim_clear()

    def test_several_delivery_steps(self):
        self.company.msr_invoice_delivery_auto = True
        self.warehouse.delivery_steps = 'pick_ship'
        invoice = self._invoice([(self.product, 2)])
        pickings = self._live(invoice)
        self.assertEqual(len(pickings), 2)
        self.assertFalse(pickings.filtered(lambda p: p.state == 'done'))
        self.assertEqual(sum(invoice._msr_net_quantities().values()), 2)
        invoice.button_draft()
        self.assertFalse(self._live(invoice))
        invoice.action_post()
        for code in ('internal', 'outgoing'):
            self._validate(self._live(invoice).filtered(lambda p: p.picking_type_code == code))
        self.assertEqual(invoice.msr_delivery_state, 'done')
        self.assertEqual(self._on_hand(self.product), 18)
        self._assert_interim_clear()

    def test_duplicate_is_a_new_sale(self):
        invoice = self._invoice([(self.product, 1)])
        copy = invoice.copy({'invoice_date': fields.Date.today()})
        self.assertFalse(self._live(copy))
        copy.action_post()
        self.assertEqual(len(self._live(copy)), 1)
        self.assertNotEqual(self._live(copy), self._live(invoice))

    # ------------------------------------------------------------------ delivery button

    def test_button_on_a_sale_order_invoice(self):
        order = self._sale_order(quantity=3)
        invoice = order._create_invoices()
        self.assertEqual((invoice.msr_picking_count, invoice.msr_delivery_state), (1, 'pending'))
        invoice.action_post()
        self.assertEqual(invoice.action_msr_view_pickings()['res_id'], order.picking_ids.id)
        # A partial delivery and its backorder.
        picking = order.picking_ids
        picking.move_ids.quantity = 1
        picking.move_ids.picked = True
        picking.with_context(skip_backorder=True).button_validate()
        self.assertEqual((invoice.msr_picking_count, invoice.msr_delivery_state), (2, 'partial'))
        action = invoice.action_msr_view_pickings()
        self.assertEqual(self.env['stock.picking'].search(action['domain']), order.picking_ids)
        self._validate(order.picking_ids)
        self.assertEqual(invoice.msr_delivery_state, 'done')
        # The credit note shows returns only.
        refund = self._credit(invoice, {self.product: 1})
        self.assertEqual(refund.msr_picking_count, 0)
        returned = self._return_by_hand(picking, 1)
        refund.invalidate_recordset()
        self.assertEqual(refund.action_msr_view_pickings()['res_id'], returned.id)

    def test_button_shows_the_invoiced_lines_only(self):
        first, second = self._sale_order(), self._sale_order()
        invoice = first._create_invoices()
        self.assertEqual(invoice._msr_related_pickings(), first.picking_ids)
        both = (self._sale_order() | second)._create_invoices()
        self.assertEqual(len(both), 1)
        self.assertEqual(both.msr_picking_count, 2)

    def test_button_on_a_down_payment(self):
        order = self._sale_order()
        self.env['sale.advance.payment.inv'].with_context(
            active_model='sale.order', active_ids=order.ids, active_id=order.id,
        ).create({'advance_payment_method': 'percentage', 'amount': 50}).create_invoices()
        self.assertEqual(order.invoice_ids._msr_related_pickings(), order.picking_ids)

    def test_button_with_several_delivery_steps(self):
        self.warehouse.delivery_steps = 'pick_ship'
        order = self._sale_order()
        invoice = order._create_invoices()
        self.assertEqual(len(order.picking_ids), 2)
        self.assertEqual(invoice._msr_related_pickings(), order.picking_ids)

    def test_button_hidden_without_transfers(self):
        self.assertEqual(self._invoice([(self.service, 1)]).msr_picking_count, 0)
        bill = self._invoice([(self.product, 1)], move_type='in_invoice')
        self.assertEqual(bill.msr_picking_count, 0)
