from odoo import _, models
from odoo.exceptions import UserError
from odoo.tools.safe_eval import safe_eval


class IrActionsReport(models.Model):
    _inherit = 'ir.actions.report'

    def _oxon_print_preview(self, record):
        """Action that shows ``record`` on screen and opens the print window of the browser."""
        self.ensure_one()
        record.ensure_one()
        return {
            'type': 'ir.actions.client',
            'tag': 'msr_oxon_print_preview',
            'params': {
                'url': '/report/pdf/%s/%s' % (self.report_name, record.id),
                'name': safe_eval(self.print_report_name, {'object': record}) if self.print_report_name else record.display_name,
            },
        }


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def action_oxon_print(self):
        return self.env.ref('sale.action_report_saleorder')._oxon_print_preview(self)


class AccountMove(models.Model):
    _inherit = 'account.move'

    def action_oxon_print(self):
        self.ensure_one()
        if self.state != 'posted' or not self.is_sale_document(include_receipts=True):
            raise UserError(_("Only confirmed customer invoices and credit notes can be printed here."))
        return self.env.ref('account.account_invoices')._oxon_print_preview(self)


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    def action_oxon_print(self):
        return self.env.ref('stock.action_report_delivery')._oxon_print_preview(self)
