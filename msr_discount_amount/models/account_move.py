from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .discount_amount_mixin import DISCOUNT_DIGITS


class AccountMoveLine(models.Model):
    _name = 'account.move.line'
    _inherit = ['account.move.line', 'msr.discount.amount.mixin']

    _msr_qty_field = 'quantity'
    _msr_uom_field = 'product_uom_id'

    discount = fields.Float(digits=DISCOUNT_DIGITS)
    discount_amount = fields.Monetary(
        string='Disc. Amount', currency_field='currency_id',
        compute='_compute_discount_amount', inverse='_inverse_discount_amount',
        store=True, readonly=False, precompute=True, copy=False,
        help="Discount of the whole line. Entering it works out the percentage.",
    )
    discount_fixed = fields.Boolean(
        string='Discount Amount Kept', copy=False,
        help="The discount was entered as an amount: it stays the same when the quantity or the price changes.",
    )
    # Not copied: a duplicate or a credit note takes the percentage, so a partial return
    # gets its share of the discount and not all of it.
    discount_fixed_amount = fields.Monetary(string='Kept Discount Amount', currency_field='currency_id', copy=False)

    def _msr_discountable(self):
        return self.display_type == 'product' and not self._msr_is_discount_line()

    def _msr_is_discount_line(self):
        product = self.company_id.sale_discount_product_id
        return bool(product) and self.product_id == product

    @api.depends('discount', 'quantity', 'price_unit', 'currency_id', 'display_type', 'product_id')
    def _compute_discount_amount(self):
        return super()._compute_discount_amount()

    @api.onchange('discount_amount')
    def _onchange_msr_discount_amount(self):
        return self._msr_onchange_amount()

    @api.onchange('discount')
    def _onchange_msr_discount(self):
        return self._msr_onchange_percent()

    @api.onchange('quantity', 'price_unit', 'product_uom_id', 'product_id')
    def _onchange_msr_discount_quantity(self):
        return self._msr_onchange_quantity()


class AccountMove(models.Model):
    _inherit = 'account.move'

    msr_total_discount = fields.Monetary(
        string='Total Discount', compute='_compute_msr_total_discount', currency_field='currency_id')

    @api.depends('invoice_line_ids.discount_amount', 'invoice_line_ids.price_subtotal', 'invoice_line_ids.product_id')
    def _compute_msr_total_discount(self):
        for move in self:
            lines = move.invoice_line_ids.filtered(lambda line: line.display_type == 'product')
            move.msr_total_discount = sum(lines.mapped('discount_amount')) - sum(
                lines.filtered(lambda line: line._msr_is_discount_line()).mapped('price_subtotal'))

    def action_msr_open_discount_wizard(self):
        self.ensure_one()
        if self.state != 'draft' or not self.is_sale_document(include_receipts=True):
            raise UserError(_("A discount can only be added to a customer invoice in draft."))
        return {
            'type': 'ir.actions.act_window',
            'name': _("Discount"),
            'res_model': 'account.move.discount',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_move_id': self.id},
        }
