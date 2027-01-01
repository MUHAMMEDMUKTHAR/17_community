from odoo import api, models


class ReportDeliveryAddress(models.AbstractModel):
    _name = 'report.msr_delivery_address_print.report_delivery_address'
    _description = 'Delivery Address Labels'

    def _payment_info(self, order):
        """Return (label, is_cod) for the label: PREPAID or COD with amount."""
        txs = order.sudo().transaction_ids
        if txs.filtered(lambda t: t.state in ('done', 'authorized')
                        and t.provider_id.code != 'custom'):
            return 'PREPAID', False
        if txs.filtered(lambda t: t.provider_id.code == 'custom'
                        and t.state != 'cancel'):
            return 'COD', True
        return '', False

    def _phone(self, order):
        ship = order.partner_shipping_id
        return ship.phone or order.partner_id.phone or ''

    @api.model
    def _get_report_values(self, docids, data=None):
        orders = self.env['sale.order'].browse(docids).sorted(
            lambda o: (o.date_order, o.name))
        return {
            'doc_ids': orders.ids,
            'doc_model': 'sale.order',
            'docs': orders,
            'payment_info': self._payment_info,
            'phone_of': self._phone,
        }
