import base64
import io

from lxml import etree, html
from PIL import Image, ImageDraw

from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged
from odoo.tools.safe_eval import safe_eval

NAVY, YELLOW, WHITE = (1, 26, 88), (248, 173, 4), (255, 255, 255)


def _encode(image):
    output = io.BytesIO()
    image.save(output, 'PNG')
    return base64.b64encode(output.getvalue())


def _decode(content):
    return Image.open(io.BytesIO(base64.b64decode(content))).convert('RGB')


def _near(one, two):
    return all(abs(a - b) < 16 for a, b in zip(one, two))


@tagged('post_install', '-at_install')
class TestReportLayout(TransactionCase):

    def _logo(self, background, text):
        """A yellow tile holding a white mark at the left, and a text block at the right."""
        image = Image.new('RGB', (600, 200), background)
        draw = ImageDraw.Draw(image)
        draw.rectangle((50, 50, 149, 149), fill=YELLOW)
        draw.rectangle((80, 80, 119, 119), fill=WHITE)
        draw.rectangle((250, 50, 549, 149), fill=text)
        return image

    def test_dark_logo_is_made_for_white_paper(self):
        company = self.env['res.company'].create({'name': 'Dark', 'logo': _encode(self._logo(NAVY, WHITE))})
        result = _decode(company.oxon_print_logo)
        self.assertEqual(result.size, (500, 100), "The empty border is cut off")
        self.assertTrue(_near(result.getpixel((10, 10)), YELLOW), "The accent colour stays")
        self.assertTrue(_near(result.getpixel((50, 50)), WHITE), "The drawing inside the tile stays")
        self.assertTrue(_near(result.getpixel((150, 50)), WHITE), "The dark block becomes paper")
        self.assertTrue(_near(result.getpixel((350, 50)), NAVY), "White lettering takes the dark colour")

    def test_other_logos_are_not_changed(self):
        company = self.env['res.company']
        light = _encode(self._logo(WHITE, NAVY))
        self.assertEqual(company._oxon_printable_logo(light), light)
        clear = _encode(Image.new('RGBA', (300, 100), (0, 0, 0, 0)))
        self.assertEqual(company._oxon_printable_logo(clear), clear)
        colours = self._logo(NAVY, (220, 30, 30))
        ImageDraw.Draw(colours).rectangle((300, 60, 500, 140), fill=(30, 200, 60))
        colours = _encode(colours)
        self.assertEqual(company._oxon_printable_logo(colours), colours)
        self.assertFalse(company._oxon_printable_logo(False))

    def test_unreadable_logo_does_not_block(self):
        broken = base64.b64encode(b'not an image')
        with self.assertLogs('odoo.addons.msr_oxon_report_layout.models.res_company', 'WARNING'):
            self.assertEqual(self.env['res.company']._oxon_printable_logo(broken), broken)

    def test_own_logo_and_new_logo(self):
        company = self.env['res.company'].create({'name': 'Own', 'logo': _encode(self._logo(NAVY, WHITE))})
        own = _encode(Image.new('RGB', (300, 100), YELLOW))
        company.oxon_print_logo = own
        company.flush_recordset()
        company.phone = '123'
        self.assertEqual(company.oxon_print_logo, own, "Other changes keep the uploaded logo")
        company.logo = _encode(self._logo((10, 60, 20), WHITE))
        self.assertTrue(_near(_decode(company.oxon_print_logo).getpixel((350, 50)), (10, 60, 20)))

    def test_header_uses_the_print_logo(self):
        company = self.env.company
        company.logo = _encode(self._logo(NAVY, WHITE))
        company.external_report_layout_id = self.env.ref('msr_oxon_report_layout.external_layout_oxon')
        partner = self.env['res.partner'].create({'name': 'Customer'})
        order = self.env['sale.order'].create({'partner_id': partner.id})
        content = self.env['ir.actions.report']._render_qweb_html('sale.action_report_saleorder', order.ids)[0].decode()
        self.assertIn('o_oxon_header', content)
        self.assertIn(company.oxon_print_logo.decode()[:400], content)

    def _invoice(self):
        company = self.env.company
        company.external_report_layout_id = self.env.ref('msr_oxon_report_layout.external_layout_oxon')
        partner = self.env['res.partner'].create({'name': 'Customer'})
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice', 'partner_id': partner.id, 'invoice_date': '2026-12-17',
            'invoice_line_ids': [
                (0, 0, {'display_type': 'line_section', 'name': 'Section'}),
                (0, 0, {'name': 'First', 'quantity': 1, 'price_unit': 100, 'tax_ids': False}),
                (0, 0, {'name': 'Second', 'quantity': 1, 'price_unit': 50, 'tax_ids': False}),
            ],
        })
        invoice.action_post()
        return invoice

    def _html(self, invoice):
        return html.fromstring(self.env['ir.actions.report']._render_qweb_html('account.account_invoices', invoice.ids)[0])

    def test_invoice_numbers_and_paid_mark(self):
        invoice = self._invoice()
        tree = self._html(invoice)
        self.assertEqual([td.text_content().strip() for td in tree.xpath("//td[@name='td_oxon_number']")], ['1', '2'])
        self.assertFalse(tree.xpath("//*[hasclass('o_oxon_paid')]"))
        self.assertFalse(tree.xpath("//p[@name='payment_communication']"))
        register = self.env['account.payment.register'].with_context(active_model='account.move', active_ids=invoice.ids)
        register.create({'amount': 50}).action_create_payments()
        self.assertFalse(self._html(invoice).xpath("//*[hasclass('o_oxon_paid')]"), "Part payment")
        register.create({}).action_create_payments()
        self.assertTrue(self._html(invoice).xpath("//*[hasclass('o_oxon_paid')]"))

    def test_other_layout_is_untouched(self):
        invoice = self._invoice()
        self.env.company.external_report_layout_id = self.env.ref('web.external_layout_standard')
        tree = self._html(invoice)
        self.assertFalse(tree.xpath("//*[@name='th_oxon_number' or @name='td_oxon_number']"))
        self.assertTrue(tree.xpath("//p[@name='payment_communication']"))

    def test_print_logo_is_filled_when_missing(self):
        company = self.env['res.company'].create({'name': 'Old', 'logo': _encode(self._logo(NAVY, WHITE))})
        company.oxon_print_logo = False
        company.flush_recordset()
        company._oxon_fill_print_logo()
        self.assertEqual(_decode(company.oxon_print_logo).size, (500, 100))

    def test_print_buttons_follow_the_state(self):
        arch = etree.fromstring(self.env['sale.order'].get_view(self.env.ref('sale.view_order_form').id, 'form')['arch'])
        hidden = {
            button.get('string'): button.get('invisible')
            for button in arch.xpath("//header/button[@name='action_oxon_print']")
        }
        self.assertEqual(set(hidden), {'Print Quotation', 'Print Order'})
        for state, visible in (
            ('draft', ['Print Quotation']), ('sent', ['Print Quotation']), ('sale', ['Print Order']), ('cancel', []),
        ):
            shown = [label for label, rule in hidden.items() if not safe_eval(rule, {'state': state})]
            self.assertEqual(shown, visible, state)

    def test_printed_title_follows_the_state(self):
        self.env.company.external_report_layout_id = self.env.ref('msr_oxon_report_layout.external_layout_oxon')
        partner = self.env['res.partner'].create({'name': 'Customer'})
        product = self.env['product.product'].create({'name': 'Fitting', 'detailed_type': 'service', 'taxes_id': False})
        order = self.env['sale.order'].create({
            'partner_id': partner.id, 'order_line': [(0, 0, {'product_id': product.id})]})

        def title():
            tree = html.fromstring(self.env['ir.actions.report']._render_qweb_html('sale.action_report_saleorder', order.ids)[0])
            return tree.xpath("//*[hasclass('o_oxon_title_text')]")[0].text_content().strip()

        self.assertEqual(title(), 'Quotation')
        action = order.action_oxon_print()
        self.assertEqual(action['params']['url'], '/report/pdf/sale.report_saleorder/%s' % order.id)
        self.assertEqual(action['params']['name'], 'Quotation - %s' % order.name)
        self.assertEqual(order.state, 'draft', "Printing does not change the quotation")
        order.action_confirm()
        self.assertEqual(title(), 'Sales Order')
        self.assertEqual(order.action_oxon_print()['params']['name'], 'Order - %s' % order.name)

    def _visible_buttons(self, model, view, names, values):
        arch = etree.fromstring(self.env[model].get_view(self.env.ref(view).id, 'form')['arch'])
        buttons = [button for button in arch.xpath('//header/button') if button.get('name') in names]
        return [b.get('string') for b in buttons if not safe_eval(b.get('invisible') or 'False', dict(values))]

    def test_invoice_print_button(self):
        for move_type, state, expected in (
            ('out_invoice', 'posted', ['Print Invoice']), ('out_receipt', 'posted', ['Print Invoice']),
            ('out_refund', 'posted', ['Print Credit Note']), ('out_invoice', 'draft', []),
            ('out_invoice', 'cancel', []), ('in_invoice', 'posted', []), ('entry', 'posted', []),
        ):
            shown = self._visible_buttons(
                'account.move', 'account.view_move_form', ['action_oxon_print'], {'move_type': move_type, 'state': state})
            self.assertEqual(shown, expected, (move_type, state))
        invoice = self._invoice()
        action = invoice.action_oxon_print()
        self.assertEqual(action['params']['url'], '/report/pdf/account.report_invoice_with_payments/%s' % invoice.id)
        self.assertTrue(action['params']['name'])
        invoice.button_draft()
        with self.assertRaises(UserError):
            invoice.action_oxon_print()

    def test_delivery_print_button(self):
        names = ['action_oxon_print', 'do_print_picking', str(self.env.ref('stock.action_report_delivery').id)]
        for code, state, expected in (
            ('outgoing', 'assigned', ['Print Delivery Note']), ('outgoing', 'done', ['Print Delivery Note']),
            ('outgoing', 'draft', []), ('outgoing', 'cancel', []),
            ('incoming', 'assigned', ['Print']), ('incoming', 'done', ['Print']),
        ):
            shown = self._visible_buttons(
                'stock.picking', 'stock.view_picking_form', names, {'picking_type_code': code, 'state': state})
            self.assertEqual(shown, expected, (code, state))
