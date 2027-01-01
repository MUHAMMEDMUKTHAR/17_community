from itertools import groupby

from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools.misc import format_date

from .trade_log import check_text


class TradePartner(models.Model):
    _name = 'msr.trade.partner'
    _description = 'Business Partner'
    _inherit = ['mail.thread']
    _order = 'name'

    name = fields.Char(required=True, tracking=True)
    phone = fields.Char(tracking=True)
    email = fields.Char(tracking=True)
    note = fields.Text(tracking=True)
    active = fields.Boolean(default=True, tracking=True)
    company_id = fields.Many2one(
        'res.company', required=True, default=lambda self: self.env.company)
    currency_aed_id = fields.Many2one(
        'res.currency', compute='_compute_currency_aed_id',
        default=lambda self: self.env.ref('base.AED'))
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

    payout_ids = fields.One2many(
        'msr.trade.payout', 'partner_id', string='Profit Withdrawals')
    profit_taken_aed = fields.Monetary(
        string='Profit Taken (AED)', currency_field='currency_aed_id',
        compute='_compute_profit_balance_aed',
        help='Withdrawn + reinvested.')
    profit_balance_aed = fields.Monetary(
        string='Profit Balance (AED)', currency_field='currency_aed_id',
        compute='_compute_profit_balance_aed',
        help='Profit of closed trades that the partner has not taken yet.')

    is_leaving = fields.Boolean(
        string='Leaving', readonly=True, copy=False, tracking=True,
        help='Paid out, but still has a share in trades that are open.')
    open_trade_names = fields.Char(compute='_compute_open_trade_names')
    share_history = fields.Html(compute='_compute_share_history')

    @api.depends('company_id')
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

    @api.depends('profit_closed_aed', 'payout_ids.amount_aed')
    def _compute_profit_balance_aed(self):
        for partner in self:
            partner.profit_taken_aed = sum(
                partner.payout_ids.mapped('amount_aed'))
            partner.profit_balance_aed = (
                partner.profit_closed_aed - partner.profit_taken_aed)

    @api.constrains('name')
    def _check_name(self):
        check_text(self, 'name')

    @api.constrains('active', 'invested_aed')
    def _check_archive(self):
        for partner in self:
            if not partner.active and partner.currency_aed_id.compare_amounts(
                    partner.invested_aed, 0) != 0:
                raise ValidationError(_(
                    '%s still has money invested. Use the Make Inactive '
                    'button to pay it back.', partner.name))
            if not partner.active and partner.currency_aed_id.compare_amounts(
                    partner.profit_balance_aed, 0) != 0:
                raise ValidationError(_(
                    '%s still has a profit balance. Use the Make Inactive '
                    'button to settle it.', partner.name))
            if not partner.active and partner._get_unpaid_loans():
                raise ValidationError(_(
                    'A loan from %s is not returned yet.', partner.name))
            if not partner.active and partner._get_open_deals():
                raise ValidationError(_(
                    '%(partner)s has a share in open trades: %(trades)s.',
                    partner=partner.name,
                    trades=partner.open_trade_names))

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

    def _get_unpaid_loans(self):
        return self.env['msr.trade.loan'].search([
            ('lender_type', '=', 'partner'),
            ('lender_partner_id', 'in', self.ids), ('state', '!=', 'repaid')])

    def _get_open_deals(self):
        return self.share_ids.filtered(
            lambda share: share.state == 'open').deal_id

    @api.depends('share_ids.state')
    def _compute_open_trade_names(self):
        for partner in self:
            partner.open_trade_names = ', '.join(
                partner._get_open_deals().mapped('name'))

    @api.depends('invested_aed', 'company_id')
    def _compute_share_history(self):
        """Share % from each date on which anybody's investment changed."""
        aed = self.env.ref('base.AED')
        header = Markup(
            '<table class="table table-sm"><thead><tr><th>%s</th>'
            '<th class="text-end">%s</th><th class="text-end">%s</th>'
            '<th class="text-end">%s</th></tr></thead><tbody>') % (
                _('From'), _('Invested (AED)'), _('All Partners (AED)'),
                _('Share %'))
        row = Markup(
            '<tr><td class="text-nowrap">%s</td><td class="text-end">%s</td>'
            '<td class="text-end">%s</td>'
            '<td class="text-end text-nowrap">%s</td></tr>')
        for partner in self:
            lines = self.env['msr.trade.investment'].search(
                [('company_id', '=', partner.company_id.id)], order='date')
            own = total = 0.0
            last = None
            rows = []
            for date, group in groupby(lines, lambda line: line.date):
                for line in group:
                    total += line.signed_amount_aed
                    if line.partner_id == partner._origin:
                        own += line.signed_amount_aed
                share = (own / total * 100
                         if aed.compare_amounts(total, 0) > 0 else 0.0)
                current = (round(share, 2), aed.round(own))
                if current != (last or (0.0, 0.0)):
                    rows.append(row % (
                        format_date(self.env, date, date_format='d MMM yyyy'),
                        f'{own:,.2f}', f'{total:,.2f}', f'{share:.2f} %'))
                last = current
            partner.share_history = (
                header + Markup('').join(reversed(rows))
                + Markup('</tbody></table>')) if rows else False

    def action_add_investment(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Add Investment'),
            'res_model': 'msr.trade.investment',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_partner_id': self.id, 'default_move_type': 'in'},
        }

    def action_make_inactive(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Make Inactive'),
            'res_model': 'msr.trade.partner.exit',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_partner_id': self.id},
        }

    def action_withdraw_profit(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Withdraw Profit'),
            'res_model': 'msr.trade.payout',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_partner_id': self.id,
                'default_amount': max(self.profit_balance_aed, 0.0),
            },
        }

    @api.model_create_multi
    def create(self, vals_list):
        partners = super(TradePartner, self.with_context(
            trade_skip_log=True)).create(vals_list).with_env(self.env)
        for partner in partners:
            partner.investment_ids._log_post([
                (partner, text)
                for text in partner.investment_ids._log_added()])
        return partners

    @api.ondelete(at_uninstall=False)
    def _unlink_except_closed_trades(self):
        if self.payout_ids or self.share_ids.filtered(
                lambda share: share.state == 'done'):
            raise ValidationError(_(
                'A partner who has a share in a closed trade or has taken '
                'profit cannot be deleted.'))

    def unlink(self):
        companies = self.company_id
        open_deals = self._get_open_deals()
        self.share_ids.with_context(trade_allow_cancelled=True).unlink()
        open_deals._log_shares()
        res = super().unlink()
        self.env['msr.trade.deal']._refresh_open_deals(companies)
        return res


class TradeInvestment(models.Model):
    _name = 'msr.trade.investment'
    _description = 'Partner Investment'
    _order = 'date desc, id desc'
    _rec_name = 'partner_id'
    _inherit = ['msr.trade.log.mixin']
    _log_parent = 'partner_id'
    _log_fields = ('move_type', 'date', 'amount', 'rate', 'note')

    partner_id = fields.Many2one(
        'msr.trade.partner', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='partner_id.company_id', store=True)
    date = fields.Date(required=True, default=fields.Date.context_today)
    move_type = fields.Selection(
        [('in', 'Investment'), ('out', 'Capital Withdrawal')], string='Type',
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
    payout_id = fields.Many2one(
        'msr.trade.payout', string='Reinvested Profit', readonly=True,
        ondelete='restrict', index=True)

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

    @api.onchange('rate')
    def _onchange_rate(self):
        return self.env['msr.trade.conversion']._rate_warning(self.rate)

    @api.constrains('currency_id', 'rate')
    def _check_rate(self):
        allowed = self.env.ref('base.AED') + self.env.ref('base.INR')
        for line in self:
            if line.currency_id not in allowed:
                raise ValidationError(_('Use AED or INR for investments.'))
            if line.is_inr and line.rate < 1:
                raise ValidationError(_(
                    'Enter the rate as INR per 1 AED, for example 25.50.'))

    @api.constrains('amount', 'currency_id', 'rate', 'move_type', 'date',
                    'partner_id')
    def _check_balance(self):
        for partner in self.partner_id:
            partner._check_running_balance()

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        # A partner who invests again is not leaving any more.
        lines.filtered(lambda line: line.move_type == 'in').partner_id.filtered(
            'is_leaving').is_leaving = False
        self.env['msr.trade.deal']._refresh_open_deals(lines.company_id)
        return lines

    def write(self, vals):
        self._check_not_from_payout()
        companies = self.company_id
        res = super().write(vals)
        self.env['msr.trade.deal']._refresh_open_deals(
            companies | self.company_id)
        return res

    def unlink(self):
        self._check_not_from_payout()
        companies = self.company_id
        partners = self.partner_id
        res = super().unlink()
        for partner in partners:
            partner._check_running_balance()
        self.env['msr.trade.deal']._refresh_open_deals(companies)
        return res

    def _check_not_from_payout(self):
        if self.payout_id and not self.env.context.get('trade_from_payout'):
            raise ValidationError(_(
                'This investment comes from reinvested profit. Change it '
                'under Profit Withdrawals.'))


class ResCompany(models.Model):
    _inherit = 'res.company'

    def _trade_cash_aed(self, skip_deal=None):
        """AED at hand: what came in (partners, loans, trades) minus what
        went out."""
        self.ensure_one()
        domain = [('company_id', '=', self.id)]

        def total(model, field, extra=()):
            return self.env[model]._read_group(
                domain + list(extra), [], [f'{field}:sum'])[0][0] or 0.0

        skip = [('state', '!=', 'cancel')]
        if skip_deal:
            skip.append(('id', '!=', skip_deal.id))
        # Reinvested profit is counted as an investment and as a payout, so
        # it does not change the cash.
        return (
            total('msr.trade.investment', 'signed_amount_aed')
            + total('msr.trade.deal', 'received_aed', skip)
            - total('msr.trade.deal', 'cost_aed', skip)
            - total('msr.trade.payout', 'amount_aed')
            + total('msr.trade.loan', 'amount_aed')
            - total('msr.trade.loan.repayment', 'amount_aed'))
