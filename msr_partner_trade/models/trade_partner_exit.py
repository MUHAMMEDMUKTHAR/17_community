from odoo import _, api, fields, models
from odoo.exceptions import UserError


class TradePartnerExit(models.TransientModel):
    _name = 'msr.trade.partner.exit'
    _description = 'Settle and Make Partner Inactive'

    partner_id = fields.Many2one(
        'msr.trade.partner', required=True, readonly=True,
        ondelete='cascade')
    date = fields.Date(
        string='Paid On', required=True, default=fields.Date.context_today)
    note = fields.Char()
    currency_aed_id = fields.Many2one(related='partner_id.currency_aed_id')
    capital_aed = fields.Monetary(
        string='Investment', currency_field='currency_aed_id',
        compute='_compute_due')
    profit_aed = fields.Monetary(
        string='Profit Not Taken', currency_field='currency_aed_id',
        compute='_compute_due',
        help='Negative: the share of the losses, deducted from the '
             'investment.')
    loan_aed = fields.Monetary(
        string='Loans From This Partner', currency_field='currency_aed_id',
        compute='_compute_due')
    total_aed = fields.Monetary(
        string='Total to Pay', currency_field='currency_aed_id',
        compute='_compute_due')
    cash_aed = fields.Monetary(
        string='Cash Available', currency_field='currency_aed_id',
        compute='_compute_due')
    open_deal_ids = fields.Many2many(
        'msr.trade.deal', compute='_compute_due', string='Open Trades')
    care_of_count = fields.Integer(compute='_compute_due')

    @api.depends('partner_id')
    def _compute_due(self):
        for wizard in self:
            partner = wizard.partner_id
            loans = partner._get_unpaid_loans()
            wizard.capital_aed = partner.invested_aed
            wizard.profit_aed = partner.profit_balance_aed
            wizard.loan_aed = sum(loans.mapped('balance_aed'))
            wizard.total_aed = (
                wizard.capital_aed + wizard.profit_aed + wizard.loan_aed)
            wizard.cash_aed = partner.company_id._trade_cash_aed()
            wizard.open_deal_ids = partner._get_open_deals()
            wizard.care_of_count = self.env['msr.trade.loan'].search_count([
                ('care_of_partner_id', '=', partner.id),
                ('state', '!=', 'repaid')])

    def action_confirm(self):
        self.ensure_one()
        partner = self.partner_id
        aed = self.currency_aed_id
        capital, profit = self.capital_aed, self.profit_aed
        if aed.compare_amounts(capital + profit, 0) < 0:
            raise UserError(_(
                'The losses of %(partner)s are AED %(amount)s more than the '
                'investment. Record what the partner pays in as an investment '
                'first.', partner=partner.name, amount=f'{-(capital + profit):,.2f}'))
        note = self.note or _('Final settlement')
        vals = {'partner_id': partner.id, 'date': self.date, 'note': note}
        if aed.compare_amounts(profit, 0):
            self.env['msr.trade.payout'].create(dict(
                vals, amount=abs(profit),
                payout_type='withdraw' if profit > 0 else 'loss'))
        if aed.compare_amounts(capital, 0):
            self.env['msr.trade.investment'].create(dict(
                vals, amount=capital, move_type='out'))
        self.env['msr.trade.loan.repayment'].create([{
            'loan_id': loan.id,
            'date': self.date,
            'amount': loan.balance,
            'rate': loan.rate,
            'note': note,
        } for loan in partner._get_unpaid_loans()])
        if partner._get_open_deals():
            # The share in these trades is only known when they are closed.
            partner.is_leaving = True
        else:
            partner.write({'active': False, 'is_leaving': False})
        return {'type': 'ir.actions.act_window_close'}
