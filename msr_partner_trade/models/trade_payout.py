from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class TradePayout(models.Model):
    _name = 'msr.trade.payout'
    _description = 'Profit Withdrawal'
    _inherit = ['msr.trade.log.mixin']
    _order = 'date desc, id desc'
    _rec_name = 'partner_id'
    _log_parent = 'partner_id'
    _log_fields = ('payout_type', 'date', 'amount', 'rate', 'note')

    partner_id = fields.Many2one(
        'msr.trade.partner', required=True, ondelete='restrict', index=True)
    company_id = fields.Many2one(related='partner_id.company_id', store=True)
    date = fields.Date(required=True, default=fields.Date.context_today)
    payout_type = fields.Selection(
        [('withdraw', 'Withdrawn'), ('reinvest', 'Reinvested'),
         ('loss', 'Loss Deducted')],
        string='Type', required=True, default='withdraw',
        help='Withdrawn: the partner took the money.\n'
             'Reinvested: the profit is added to the investment of the '
             'partner from this date.\n'
             'Loss Deducted: the share of the losses was kept back from the '
             'investment when the partner left.')
    currency_id = fields.Many2one(
        'res.currency', required=True,
        default=lambda self: self.env.ref('base.AED'),
        domain=lambda self: [('id', 'in', (
            self.env.ref('base.AED') + self.env.ref('base.INR')).ids)])
    is_inr = fields.Boolean(compute='_compute_is_inr')
    amount = fields.Monetary(required=True)
    rate = fields.Float(
        string='INR per 1 AED', digits=(16, 4),
        help='Only when the partner was paid in rupees.')
    currency_aed_id = fields.Many2one(related='partner_id.currency_aed_id')
    amount_aed = fields.Monetary(
        string='Amount (AED)', currency_field='currency_aed_id',
        compute='_compute_amount_aed', store=True)
    note = fields.Char()
    investment_ids = fields.One2many('msr.trade.investment', 'payout_id')
    profit_balance_aed = fields.Monetary(
        string='Balance After This (AED)',
        related='partner_id.profit_balance_aed',
        currency_field='currency_aed_id')

    _sql_constraints = [
        ('amount_positive', 'CHECK(amount > 0)',
         'The amount must be greater than zero.'),
    ]

    @api.depends('currency_id')
    def _compute_is_inr(self):
        inr = self.env.ref('base.INR')
        for payout in self:
            payout.is_inr = payout.currency_id == inr

    @api.depends('amount', 'currency_id', 'rate', 'payout_type')
    def _compute_amount_aed(self):
        aed = self.env.ref('base.AED')
        for payout in self:
            amount = payout.amount
            if payout.is_inr:
                amount = amount / payout.rate if payout.rate > 0 else 0.0
            sign = -1 if payout.payout_type == 'loss' else 1
            payout.amount_aed = aed.round(amount) * sign

    @api.onchange('rate')
    def _onchange_rate(self):
        return self.env['msr.trade.conversion']._rate_warning(self.rate)

    @api.constrains('currency_id', 'rate', 'payout_type')
    def _check_currency(self):
        aed = self.env.ref('base.AED')
        for payout in self:
            if payout.currency_id != aed and not payout.is_inr:
                raise ValidationError(_('Use AED or INR for withdrawals.'))
            if payout.is_inr and payout.payout_type != 'withdraw':
                raise ValidationError(_('Use AED for this type.'))
            if payout.is_inr and payout.rate < 1:
                raise ValidationError(_(
                    'Enter the rate as INR per 1 AED, for example 25.50.'))

    @api.constrains('amount', 'currency_id', 'rate', 'partner_id',
                    'payout_type')
    def _check_balance(self):
        # Two withdrawals at the same moment do not see each other. Touching
        # the partner makes the second one start again and see the first.
        self.env.cr.execute(
            'UPDATE msr_trade_partner SET write_date = write_date '
            'WHERE id IN %s', [tuple(self.partner_id.ids)])
        for payout in self.filtered(lambda p: p.payout_type == 'loss'):
            if payout.currency_aed_id.compare_amounts(
                    payout.partner_id.profit_balance_aed, 0) > 0:
                raise ValidationError(_(
                    'Only an actual loss can be deducted.'))
        for partner in self.partner_id:
            if partner.currency_aed_id.compare_amounts(
                    partner.profit_balance_aed, 0) < 0:
                raise ValidationError(_(
                    '%(partner)s has AED %(available)s of profit from '
                    'closed trades, but the withdrawals come to AED '
                    '%(taken)s.', partner=partner.name,
                    available=f'{partner.profit_closed_aed:,.2f}',
                    taken=f'{partner.profit_taken_aed:,.2f}'))

    def _sync_investment(self):
        for payout in self.with_context(
                trade_from_payout=True, trade_skip_log=True):
            vals = {
                'partner_id': payout.partner_id.id,
                'date': payout.date,
                'amount': payout.amount,
                'currency_id': payout.currency_id.id,
            }
            if payout.payout_type != 'reinvest':
                payout.investment_ids.unlink()
            elif payout.investment_ids:
                payout.investment_ids.write(vals)
            else:
                payout.investment_ids.create(dict(
                    vals, payout_id=payout.id, note=_('Reinvested profit')))

    @api.model_create_multi
    def create(self, vals_list):
        payouts = super().create(vals_list)
        payouts._sync_investment()
        return payouts

    def write(self, vals):
        res = super().write(vals)
        if {'partner_id', 'date', 'amount', 'currency_id',
                'payout_type'} & set(vals):
            self._sync_investment()
        return res

    def unlink(self):
        self.investment_ids.with_context(
            trade_from_payout=True, trade_skip_log=True).unlink()
        return super().unlink()
