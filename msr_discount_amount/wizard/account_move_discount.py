from collections import defaultdict

from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import float_repr


class AccountMoveDiscount(models.TransientModel):
    """The discount wizard of sales orders, for customer invoices."""
    _name = 'account.move.discount'
    _description = 'Invoice Discount Wizard'

    move_id = fields.Many2one('account.move', required=True, ondelete='cascade')
    company_id = fields.Many2one(related='move_id.company_id')
    currency_id = fields.Many2one(related='move_id.currency_id')
    discount_amount = fields.Monetary(string='Amount')
    discount_percentage = fields.Float(string='Percentage')
    discount_type = fields.Selection([
        ('sol_discount', "On All Invoice Lines"),
        ('so_discount', "Global Discount"),
        ('amount', "Fixed Amount"),
    ], default='sol_discount', required=True)

    @api.constrains('discount_type', 'discount_percentage', 'discount_amount')
    def _check_discount(self):
        for wizard in self:
            if wizard.discount_type in ('sol_discount', 'so_discount') and not 0 <= wizard.discount_percentage <= 1:
                raise ValidationError(_("The percentage must be between 0% and 100%."))
            if wizard.discount_type == 'amount' and wizard.discount_amount < 0:
                raise ValidationError(_("The amount cannot be below zero."))

    def _get_discount_product(self):
        """The discount product of the company, the one sales orders use."""
        self.ensure_one()
        product = self.company_id.sale_discount_product_id
        if not product:
            if not self.env['product.product'].check_access_rights('create', raise_exception=False):
                raise UserError(_(
                    "No discount product is set up for this company yet. Ask an administrator to add the "
                    "first discount, or use a discount on the lines."))
            product = self.env['product.product'].sudo().create({
                'name': _('Discount'), 'type': 'service', 'invoice_policy': 'order',
                'list_price': 0.0, 'company_id': self.company_id.id, 'taxes_id': None,
                'sale_ok': False, 'purchase_ok': False,
            })
            self.company_id.sudo().sale_discount_product_id = product
        return product

    def _get_discountable_lines(self):
        self.ensure_one()
        return self.move_id.invoice_line_ids.filtered(
            lambda line: line.display_type == 'product' and not line._msr_is_discount_line())

    def _line_values(self, product, amount, taxes, name=None):
        values = {
            'product_id': product.id,
            'quantity': 1.0,
            'price_unit': -amount,
            'tax_ids': [Command.set(taxes.ids)],
            'sequence': 9999,
        }
        if name:
            values['name'] = name
        return values

    def _create_discount_lines(self):
        self.ensure_one()
        lines = self._get_discountable_lines()
        currency = self.currency_id
        if self.discount_type == 'amount':
            total = sum(lines.mapped('price_subtotal'))
            if currency.compare_amounts(self.discount_amount, total) > 0:
                raise UserError(_("The discount of %(amount)s is more than the invoice (%(total)s).",
                                  amount=self.discount_amount, total=currency.round(total)))
            if currency.is_zero(self.discount_amount):
                return
            values = [self._line_values(self._get_discount_product(), self.discount_amount, self.env['account.tax'])]
        else:
            per_taxes = defaultdict(float)
            for line in lines:
                if line.quantity and line.price_unit:
                    per_taxes[line.tax_ids] += line.price_unit * (1 - (line.discount or 0.0) / 100) * line.quantity
            if not per_taxes or not self.discount_percentage:
                return
            product = self._get_discount_product()
            percent = float_repr(self.discount_percentage * 100, 2)
            values = []
            for taxes, subtotal in per_taxes.items():
                name = _("Discount: %(percent)s%%", percent=percent)
                if len(per_taxes) > 1:
                    name = _("Discount: %(percent)s%% - On products with the following taxes %(taxes)s",
                             percent=percent, taxes=", ".join(taxes.mapped('name')))
                values.append(self._line_values(product, currency.round(subtotal * self.discount_percentage), taxes, name))
        self.move_id.write({'invoice_line_ids': [Command.create(value) for value in values]})

    def action_apply_discount(self):
        self.ensure_one()
        if self.move_id.state != 'draft':
            raise UserError(_("A discount can only be added to an invoice in draft."))
        self = self.with_company(self.company_id)
        if self.discount_type == 'sol_discount':
            self._get_discountable_lines().write({'discount': self.discount_percentage * 100})
        else:
            self._create_discount_lines()
        return {'type': 'ir.actions.act_window_close'}
