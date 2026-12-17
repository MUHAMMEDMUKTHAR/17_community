import base64
import logging

from odoo import _, api, fields, models

from .print_logo import make_print_logo

_logger = logging.getLogger(__name__)

LAYOUT = 'msr_oxon_report_layout.external_layout_oxon'


class ResCompany(models.Model):
    _inherit = 'res.company'

    oxon_print_logo = fields.Binary(
        string='Logo for Documents', attachment=True,
        compute='_compute_oxon_print_logo', store=True, readonly=False,
        help="Logo printed on invoices and other documents. It is made from the company logo: "
             "a dark background is removed to save ink. You can also upload your own.",
    )

    @api.depends('partner_id.image_1920')
    def _compute_oxon_print_logo(self):
        for company in self:
            company.oxon_print_logo = self._oxon_printable_logo(
                company.with_context(bin_size=False).partner_id.image_1920)

    def _oxon_fill_print_logo(self):
        """Make the print logo of the companies that have a logo but no print logo yet."""
        self.filtered(lambda company: company.logo and not company.oxon_print_logo)._compute_oxon_print_logo()

    @api.model
    def _oxon_printable_logo(self, logo):
        """Return ``logo`` (base64) without its dark background, or as it is."""
        if not logo:
            return False
        try:
            printable = make_print_logo(base64.b64decode(logo))
        except Exception:  # an unreadable image must never block saving the company or printing
            _logger.warning("The logo could not be prepared for printing", exc_info=True)
            printable = None
        return base64.b64encode(printable) if printable else logo

    def _oxon_layout_active(self):
        """Tell whether this company prints its documents with the OXON layout."""
        self.ensure_one()
        return self.sudo().external_report_layout_id.key == LAYOUT

    def _oxon_document_info(self, doc, proforma=False):
        """Title, number and party label to print for ``doc``.

        :param doc: the printed record, or anything else (then nothing is returned)
        :return: dict with ``title``, ``number``, ``party``, ``sign``, ``thanks`` and
            ``paid``, or an empty dict when the record has no title of its own in this layout
        """
        name = getattr(doc, '_name', None)
        if name == 'account.move':
            return self._oxon_move_info(doc, proforma)
        if name == 'sale.order':
            if proforma:
                title = _('Pro-Forma Invoice')
            elif doc.state in ('draft', 'sent'):
                title = _('Quotation')
            else:
                title = _('Sales Order')
            return {'title': title, 'number': doc.name, 'party': _('Customer'), 'sign': True, 'thanks': True}
        if name == 'purchase.order':
            if doc.state == 'cancel':
                title = _('Cancelled Order')
            elif doc.state in ('purchase', 'done'):
                title = _('Purchase Order')
            else:
                title = _('Request for Quotation')
            return {'title': title, 'number': doc.name, 'party': _('Supplier'), 'sign': True}
        if name == 'stock.picking':
            titles = {'incoming': _('Goods Receipt'), 'outgoing': _('Delivery Note')}
            return {
                'title': titles.get(doc.picking_type_id.code, _('Stock Transfer')),
                'number': doc.name, 'party': False, 'sign': False,
            }
        return {}

    def _oxon_move_info(self, move, proforma):
        titles = {
            'out_invoice': _('Invoice'),
            'out_refund': _('Credit Note'),
            'out_receipt': _('Receipt'),
            'in_invoice': _('Vendor Bill'),
            'in_refund': _('Vendor Credit Note'),
            'in_receipt': _('Purchase Receipt'),
        }
        if move.move_type not in titles:
            return {}
        title = _('Pro-Forma Invoice') if proforma else titles[move.move_type]
        if move.state == 'draft' and not proforma:
            title = _('Draft %s', title)
        elif move.state == 'cancel':
            title = _('Cancelled %s', title)
        sale = move.is_sale_document(include_receipts=True)
        return {
            'title': title,
            'number': move.name if move.name != '/' else False,
            'party': _('Bill To') if sale else _('Supplier'),
            'sign': sale,
            'thanks': sale and move.move_type != 'out_refund',
            'paid': move.move_type in ('out_invoice', 'out_receipt') and move.state == 'posted'
                    and move.payment_state in ('paid', 'in_payment') and not proforma,
        }
