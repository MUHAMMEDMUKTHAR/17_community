from datetime import datetime, time, timedelta

import pytz

from odoo import _, fields, models
from odoo.exceptions import UserError


class DeliveryAddressWizard(models.TransientModel):
    _name = 'msr.delivery.address.wizard'
    _description = 'Print Delivery Addresses'

    date_from = fields.Date(required=True, default=fields.Date.context_today)
    date_to = fields.Date(required=True, default=fields.Date.context_today)
    online_only = fields.Boolean(string='Website orders only', default=True)
    exclude_delivered = fields.Boolean(
        string='Skip already delivered orders', default=True)

    def _domain(self):
        self.ensure_one()
        if self.date_to < self.date_from:
            raise UserError(_('"Date To" must be on or after "Date From".'))
        # convert user-local day boundaries to UTC
        start = self._to_utc(datetime.combine(self.date_from, time.min))
        end = self._to_utc(datetime.combine(self.date_to + timedelta(days=1), time.min))
        domain = [('state', '=', 'sale'),
                  ('date_order', '>=', start), ('date_order', '<', end)]
        if self.online_only:
            domain.append(('website_id', '!=', False))
        return domain

    def _to_utc(self, naive_local):
        tz = pytz.timezone(self.env.user.tz or 'Asia/Kolkata')
        return tz.localize(naive_local).astimezone(pytz.utc).replace(tzinfo=None)

    def action_print(self):
        orders = self.env['sale.order'].search(self._domain(), order='date_order, name')
        if self.exclude_delivered:
            orders = orders.filtered(
                lambda o: not o.picking_ids or o.picking_ids.filtered(
                    lambda p: p.state not in ('done', 'cancel')))
        if not orders:
            raise UserError(_('No confirmed orders found for the selected dates.'))
        return self.env.ref(
            'msr_delivery_address_print.action_report_delivery_address'
        ).report_action(orders)
