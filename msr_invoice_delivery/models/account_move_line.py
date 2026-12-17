from odoo import models


class AccountMoveLine(models.Model):
    _inherit = 'account.move.line'

    def _eligible_for_cogs(self):
        """A credit note that only corrects a price brings no goods back, so the cost of
        the goods sold must stay as it is."""
        eligible = super()._eligible_for_cogs()
        move = self.move_id
        if (
            not eligible
            or move.move_type != 'out_refund'
            or move.msr_create_delivery
            or not move.company_id.msr_invoice_delivery
            or not move._msr_is_direct_sale()
        ):
            return eligible
        return bool(move.reversed_entry_id) and not move.reversed_entry_id._msr_stock_moves()

    def _stock_account_get_anglo_saxon_price_unit(self):
        """Use the value of the goods already delivered for this invoice. It matters when an
        invoice is reset to draft and confirmed again after the cost of the product changed."""
        price_unit = super()._stock_account_get_anglo_saxon_price_unit()
        move = self.move_id
        if move.move_type != 'out_invoice' or not self.product_id or not move._msr_is_direct_sale():
            return price_unit
        product = self.product_id.with_company(move.company_id)
        stock_moves = move._msr_stock_moves().filtered(
            lambda m: m.product_id == self.product_id and m.state == 'done')
        if not stock_moves:
            return price_unit
        quantity = move._msr_invoiced_quantities().get(self.product_id, 0.0)
        if quantity <= 0:
            return price_unit
        average = product._compute_average_price(0, quantity, stock_moves)
        return product.uom_id._compute_price(average, self.product_uom_id)
