from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    msr_invoice_delivery = fields.Boolean(
        string='Deliver Direct Invoices', default=True,
        help='Create a delivery order when a customer invoice without a sales order is confirmed.')
    msr_invoice_delivery_auto = fields.Boolean(
        string='Validate Deliveries Automatically',
        help='Validate the delivery when the invoice is confirmed, if every product is in stock '
             'and none of them needs a lot or serial number.')
