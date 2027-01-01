from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class TradePartner(models.Model):
    _name = 'msr.trade.partner'
    _description = 'Business Partner'
    _inherit = ['mail.thread']
    _order = 'name'

    name = fields.Char(required=True, tracking=True)
    phone = fields.Char()
    email = fields.Char()
    note = fields.Text()
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        'res.company', required=True, default=lambda self: self.env.company)
    currency_aed_id = fields.Many2one(
        'res.currency', compute='_compute_currency_aed_id')
    investment_ids = fields.One2many(
        'msr.trade.investment', 'partner_id', string='Investments')
    share_ids = fields.One2many(
        'msr.trade.share', 'partner_id', string='Profit Shares')
    invested_aed = fields.Monetary(
        string='Invested (AED)', currency_field='currency_aed_id',
        compute='_compute_invested_aed', store=True)
    percentage = fields.Float(
        string='Share %', digits=(16, 2), compute='_compute_percentage',
        help='Invested amount of this partner / total invested by all '
             'partners, as of now.')
    profit_closed_aed = fields.Monetary(
        string='Profit, Closed Trades (AED)', currency_field='currency_aed_id',
        compute='_compute_profit_closed_aed')

    def _compute_currency_aed_id(self):
        self.currency_aed_id = self.env.ref('base.AED')

    @api.depends('investment_ids.signed_amount_aed')
    def _compute_invested_aed(self):
        for partner in self:
            partner.invested_aed = sum(
                partner.investment_ids.mapped('signed_amount_aed'))

    @api.depends('invested_aed', 'company_id')
    def _compute_percentage(self):
        totals = {
            company.id: total for company, total in self._read_group(
                [('company_id', 'in', self.company_id.ids)],
                ['company_id'], ['invested_aed:sum'])
        }
        for partner in self:
            total = totals.get(partner.company_id.id)
            partner.percentage = (
                partner.invested_aed / total * 100 if total else 0.0)

    @api.depends('share_ids.amount_aed', 'share_ids.state')
    def _compute_profit_closed_aed(self):
        for partner in self:
            partner.profit_closed_aed = sum(partner.share_ids.filtered(
                lambda share: share.state == 'done').mapped('amount_aed'))

    @api.constrains('active', 'invested_aed')
    def _check_archive(self):
        for partner in self:
            if not partner.active and partner.currency_aed_id.compare_amounts(
                    partner.invested_aed, 0) != 0:
                raise ValidationError(_(
                    '%s still has money invested. Record a withdrawal before '
                    'archiving.', partner.name))

    @api.constrains('company_id')
    def _check_company(self):
        for partner in self:
            if partner.share_ids.filtered(
                    lambda share: share.company_id != partner.company_id):
                raise ValidationError(_(
                    'The company cannot be changed: %s already has trades.',
                    partner.name))

    def _check_running_balance(self):
        """A partner can never withdraw more than what is invested."""
        self.ensure_one()
        balance = 0.0
        # On the same day, investments count before withdrawals.
        for line in self.investment_ids.sorted(
                lambda l: (l.date, l.move_type)):
            balance += line.signed_amount_aed
            if self.currency_aed_id.compare_amounts(balance, 0) < 0:
                raise ValidationError(_(
                    '%(partner)s cannot withdraw more than the invested '
                    'amount (%(date)s).', partner=self.name, date=line.date))

    @api.ondelete(at_uninstall=False)
    def _unlink_except_closed_trades(self):
        if self.share_ids.filtered(lambda share: share.state == 'done'):
            raise ValidationError(_(
                'A partner who has a share in a closed trade cannot be '
                'deleted.'))

    def unlink(self):
        companies = self.company_id
        self.share_ids.unlink()
        res = super().unlink()
        self.env['msr.trade.deal']._refresh_open_deals(companies)
        return res


class TradeInvestment(models.Model):
    _name = 'msr.trade.investment'
    _description = 'Partner Investment'
    _order = 'date desc, id desc'
    _rec_name = 'partner_id'

    partner_id = fields.Many2one(
        'msr.trade.partner', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='partner_id.company_id', store=True)
    date = fields.Date(required=True, default=fields.Date.context_today)
    move_type = fields.Selection(
        [('in', 'Investment'), ('out', 'Withdrawal')], string='Type',
        required=True, default='in')
    amount = fields.Monetary(required=True, currency_field='currency_id')
    currency_id = fields.Many2one(
        'res.currency', required=True,
        default=lambda self: self.env.ref('base.AED'),
        domain=lambda self: [('id', 'in', (
            self.env.ref('base.AED') + self.env.ref('base.INR')).ids)])
    is_inr = fields.Boolean(compute='_compute_is_inr')
    rate = fields.Float(
        string='INR per 1 AED', digits=(16, 4),
        help='Only for INR: how many rupees make one dirham.')
    currency_aed_id = fields.Many2one(related='partner_id.currency_aed_id')
    signed_amount_aed = fields.Monetary(
        string='Amount (AED)', currency_field='currency_aed_id',
        compute='_compute_signed_amount_aed', store=True)
    note = fields.Char()

    _sql_constraints = [
        ('amount_positive', 'CHECK(amount > 0)',
         'The invested amount must be greater than zero.'),
    ]

    @api.depends('currency_id')
    def _compute_is_inr(self):
        inr = self.env.ref('base.INR')
        for line in self:
            line.is_inr = line.currency_id == inr

    @api.depends('amount', 'currency_id', 'rate', 'move_type')
    def _compute_signed_amount_aed(self):
        aed = self.env.ref('base.AED')
        for line in self:
            amount = line.amount
            if line.is_inr:
                amount = line.amount / line.rate if line.rate > 0 else 0.0
            sign = -1 if line.move_type == 'out' else 1
            line.signed_amount_aed = aed.round(amount) * sign

    @api.constrains('currency_id', 'rate')
    def _check_rate(self):
        allowed = self.env.ref('base.AED') + self.env.ref('base.INR')
        for line in self:
            if line.currency_id not in allowed:
                raise ValidationError(_('Use AED or INR for investments.'))
            if line.is_inr and line.rate <= 0:
                raise ValidationError(_(
                    'Enter the conversion rate (INR per 1 AED) for the INR '
                    'investment.'))

    @api.constrains('amount', 'currency_id', 'rate', 'move_type', 'date',
                    'partner_id')
    def _check_balance(self):
        for partner in self.partner_id:
            partner._check_running_balance()

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        self.env['msr.trade.deal']._refresh_open_deals(lines.company_id)
        return lines

    def write(self, vals):
        companies = self.company_id
        res = super().write(vals)
        self.env['msr.trade.deal']._refresh_open_deals(
            companies | self.company_id)
        return res

    def unlink(self):
        companies = self.company_id
        partners = self.partner_id
        res = super().unlink()
        for partner in partners:
            partner._check_running_balance()
        self.env['msr.trade.deal']._refresh_open_deals(companies)
        return res
