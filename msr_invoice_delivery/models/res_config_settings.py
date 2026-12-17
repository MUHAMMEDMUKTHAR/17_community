from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    msr_invoice_delivery = fields.Boolean(
        related='company_id.msr_invoice_delivery', readonly=False)
    msr_invoice_delivery_auto = fields.Boolean(
        related='company_id.msr_invoice_delivery_auto', readonly=False)
