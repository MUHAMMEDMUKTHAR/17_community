from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

from .trade_log import check_text


class TradeLineMixin(models.AbstractModel):
    _name = 'msr.trade.line.mixin'
    _description = 'Trade Line Lock'
    _inherit = ['msr.trade.log.mixin']
    _log_parent = 'deal_id'

    deal_id = fields.Many2one(
        'msr.trade.deal', string='Trade', required=True, ondelete='cascade',
        index=True)
    company_id = fields.Many2one(related='deal_id.company_id', store=True)

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines.deal_id._check_open()
        return lines

    def write(self, vals):
        self.deal_id._check_open()
        res = super().write(vals)
        self.deal_id._check_open()
        return res

    @api.ondelete(at_uninstall=False)
    def _unlink_except_closed(self):
        self.deal_id._check_open()


class TradeLine(models.Model):
    _name = 'msr.trade.line'
    _description = 'Trade Purchase, Sale or Expense'
    _inherit = ['msr.trade.line.mixin']
    _order = 'date, id'
    _log_fields = ('line_type', 'name', 'date', 'amount')

    line_type = fields.Selection([
        ('purchase', 'Purchase'),
        ('purchase_expense', 'Purchase Expense'),
        ('sale', 'Sale'),
        ('sale_expense', 'Sale Expense'),
    ], required=True, readonly=True)
    date = fields.Date(required=True, default=fields.Date.context_today)
    name = fields.Text(string='Description')
    currency_id = fields.Many2one(
        'res.currency', compute='_compute_currency_id')
    amount = fields.Monetary(required=True)

    _sql_constraints = [
        ('name_required', "CHECK(line_type = 'sale' OR name IS NOT NULL)",
         'Enter a description.'),
        ('amount_positive', 'CHECK(amount > 0)',
         'The amount must be greater than zero.'),
    ]

    @api.constrains('name')
    def _check_name(self):
        check_text(self.filtered(
            lambda line: line.line_type != 'sale'), 'name')

    @api.constrains('date', 'line_type', 'deal_id')
    def _check_date(self):
        self.deal_id._check_line_dates()

    @api.depends('line_type')
    def _compute_currency_id(self):
        aed = self.env.ref('base.AED')
        inr = self.env.ref('base.INR')
        for line in self:
            line.currency_id = (
                inr if line.line_type in ('sale', 'sale_expense') else aed)


class TradeConversion(models.Model):
    _name = 'msr.trade.conversion'
    _description = 'INR to AED Conversion'
    _inherit = ['msr.trade.line.mixin']
    _order = 'date, id'
    _log_fields = ('date', 'amount_inr', 'rate', 'amount_aed', 'note')

    date = fields.Date(required=True, default=fields.Date.context_today)
    note = fields.Char()
    currency_inr_id = fields.Many2one(related='deal_id.currency_inr_id')
    currency_aed_id = fields.Many2one(related='deal_id.currency_aed_id')
    amount_inr = fields.Monetary(
        string='Amount (INR)', required=True, currency_field='currency_inr_id')
    rate = fields.Float(
        string='Rate (INR per 1 AED)', digits=(16, 4), required=True,
        help='How many rupees were paid for one dirham in this conversion.')
    amount_aed = fields.Monetary(
        string='Received (AED)', currency_field='currency_aed_id',
        compute='_compute_amount_aed', store=True)

    _sql_constraints = [
        ('amount_positive', 'CHECK(amount_inr > 0)',
         'There is no amount left to convert. Enter the sale first.'),
    ]

    def _log_name(self):
        return _('Conversion')

    @api.model
    def _rate_warning(self, rate):
        """A rate far from the last one is most likely a typing mistake.

        It only warns: the rate can still be saved.
        """
        if not rate:
            return None
        last = self.search(
            [('company_id', '=', self.env.company.id)],
            order='date desc, id desc', limit=1).rate
        if last:
            if abs(rate - last) <= last * 0.15:
                return None
            message = _(
                'You entered %(rate)s rupees for 1 AED. The last rate used '
                'was %(last)s. Check it before you save.',
                rate=f'{rate:,.2f}', last=f'{last:,.2f}')
        else:
            if 15 <= rate <= 40:
                return None
            message = _(
                'You entered %(rate)s rupees for 1 AED. It is usually around '
                '25. Check it before you save.', rate=f'{rate:,.2f}')
        return {'warning': {
            'title': _('Is this rate right?'), 'message': message}}

    @api.onchange('rate')
    def _onchange_rate(self):
        return self.env['msr.trade.conversion']._rate_warning(self.rate)

    @api.depends('amount_inr', 'rate')
    def _compute_amount_aed(self):
        aed = self.env.ref('base.AED')
        for line in self:
            line.amount_aed = aed.round(
                line.amount_inr / line.rate) if line.rate > 0 else 0.0

    @api.constrains('date', 'deal_id')
    def _check_date(self):
        self.deal_id._check_line_dates()

    @api.constrains('rate')
    def _check_rate(self):
        for line in self:
            if line.rate < 1:
                raise ValidationError(_(
                    'Enter the rate as INR per 1 AED, for example 25.50.'))


class TradeShare(models.Model):
    _name = 'msr.trade.share'
    _description = 'Partner Profit Share'
    _inherit = ['msr.trade.line.mixin']
    _order = 'deal_id desc, invested_aed desc, id'
    _rec_name = 'partner_id'

    partner_id = fields.Many2one(
        'msr.trade.partner', required=True, ondelete='restrict', index=True)
    date = fields.Date(related='deal_id.date', store=True)
    state = fields.Selection(related='deal_id.state', store=True)
    currency_aed_id = fields.Many2one(related='deal_id.currency_aed_id')
    invested_aed = fields.Monetary(
        string='Invested (AED)', currency_field='currency_aed_id')
    percentage = fields.Float(
        string='Share %', digits=(16, 2), compute='_compute_share',
        store=True, group_operator=None)
    amount_aed = fields.Monetary(
        string='Profit Share (AED)', currency_field='currency_aed_id',
        compute='_compute_share', store=True,
        help='Share of the final profit. Zero until the trade is closed.')
    expected_amount_aed = fields.Monetary(
        string='Expected Share (AED)', currency_field='currency_aed_id',
        compute='_compute_share', store=True, group_operator=None)
    expected_known = fields.Boolean(related='deal_id.expected_known')

    _sql_constraints = [
        ('partner_uniq', 'UNIQUE(deal_id, partner_id)',
         'A partner can have only one share in a trade.'),
    ]

    @api.depends('invested_aed', 'deal_id.share_ids.invested_aed',
                 'deal_id.profit_aed', 'deal_id.expected_profit_aed')
    def _compute_share(self):
        self.percentage = 0.0
        self.amount_aed = 0.0
        self.expected_amount_aed = 0.0
        for deal in self.deal_id:
            shares = deal.share_ids
            total = sum(shares.mapped('invested_aed'))
            if not total:
                continue
            final = shares._split_amount(deal.profit_aed)
            expected = shares._split_amount(deal.expected_profit_aed)
            for share in shares & self:
                share.percentage = share.invested_aed / total * 100
                share.amount_aed = final[share]
                share.expected_amount_aed = expected[share]

    def _split_amount(self, amount):
        """Split by invested capital; the parts always add up to amount."""
        aed = self.env.ref('base.AED')
        total = sum(self.mapped('invested_aed'))
        parts = {share: aed.round(amount * share.invested_aed / total)
                 for share in self}
        # The biggest investor absorbs the rounding difference.
        biggest = max(self, key=lambda share: share.invested_aed)
        parts[biggest] = aed.round(
            parts[biggest] + amount - sum(parts.values()))
        return parts
