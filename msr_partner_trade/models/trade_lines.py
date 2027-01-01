from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class TradeLineMixin(models.AbstractModel):
    _name = 'msr.trade.line.mixin'
    _description = 'Trade Line Lock'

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

    line_type = fields.Selection([
        ('purchase', 'Purchase'),
        ('purchase_expense', 'Purchase Expense'),
        ('sale', 'Sale'),
        ('sale_expense', 'Sale Expense'),
    ], required=True, readonly=True)
    date = fields.Date(required=True, default=fields.Date.context_today)
    name = fields.Text(string='Description', required=True)
    currency_id = fields.Many2one(
        'res.currency', compute='_compute_currency_id')
    amount = fields.Monetary(required=True)

    _sql_constraints = [
        ('amount_positive', 'CHECK(amount > 0)',
         'The amount must be greater than zero.'),
    ]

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
         'The converted amount must be greater than zero.'),
    ]

    @api.depends('amount_inr', 'rate')
    def _compute_amount_aed(self):
        aed = self.env.ref('base.AED')
        for line in self:
            line.amount_aed = aed.round(
                line.amount_inr / line.rate) if line.rate > 0 else 0.0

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
        compute='_compute_share', store=True)

    _sql_constraints = [
        ('partner_uniq', 'UNIQUE(deal_id, partner_id)',
         'A partner can have only one share in a trade.'),
    ]

    @api.depends('invested_aed', 'deal_id.share_ids.invested_aed',
                 'deal_id.profit_aed')
    def _compute_share(self):
        aed = self.env.ref('base.AED')
        self.percentage = 0.0
        self.amount_aed = 0.0
        for deal in self.deal_id:
            shares = deal.share_ids
            total = sum(shares.mapped('invested_aed'))
            if not total:
                continue
            amounts = [aed.round(deal.profit_aed * share.invested_aed / total)
                       for share in shares]
            # The biggest investor absorbs the rounding difference, so the
            # shares always add up to the profit.
            biggest = max(range(len(shares)),
                          key=lambda i: shares[i].invested_aed)
            amounts[biggest] += deal.profit_aed - sum(amounts)
            for share, amount in zip(shares, amounts):
                if share in self:
                    share.percentage = share.invested_aed / total * 100
                    share.amount_aed = aed.round(amount)
