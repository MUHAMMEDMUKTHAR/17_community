from odoo import api, fields, models

from .discount_amount_mixin import DISCOUNT_DIGITS


class SaleOrderLine(models.Model):
    _name = 'sale.order.line'
    _inherit = ['sale.order.line', 'msr.discount.amount.mixin']

    _msr_qty_field = 'product_uom_qty'
    _msr_uom_field = 'product_uom'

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
        return bool(self.product_id) and not self.display_type and not self.is_downpayment \
            and not self._is_discount_line()

    @api.depends('discount', 'product_uom_qty', 'price_unit', 'currency_id', 'display_type', 'is_downpayment', 'product_id')
    def _compute_discount_amount(self):
        return super()._compute_discount_amount()

    @api.onchange('discount_amount')
    def _onchange_msr_discount_amount(self):
        return self._msr_onchange_amount()

    @api.onchange('discount')
    def _onchange_msr_discount(self):
        return self._msr_onchange_percent()

    @api.onchange('product_uom_qty', 'price_unit', 'product_uom', 'product_id')
    def _onchange_msr_discount_quantity(self):
        return self._msr_onchange_quantity()

    def _prepare_invoice_line(self, **optional_values):
        # The invoice takes the percentage, so that a partial invoice gets its share of the discount
        values = super()._prepare_invoice_line(**optional_values)
        values.update(discount_fixed=False, discount_fixed_amount=0.0)
        return values


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    msr_total_discount = fields.Monetary(
        string='Total Discount', compute='_compute_msr_total_discount', currency_field='currency_id')

    @api.depends('order_line.discount_amount', 'order_line.price_subtotal', 'order_line.product_id')
    def _compute_msr_total_discount(self):
        for order in self:
            lines = order.order_line.filtered(lambda line: not line.display_type)
            order.msr_total_discount = sum(lines.mapped('discount_amount')) - sum(
                lines.filtered(lambda line: line._is_discount_line()).mapped('price_subtotal'))
