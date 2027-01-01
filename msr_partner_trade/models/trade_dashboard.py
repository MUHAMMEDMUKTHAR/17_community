from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.tools.misc import format_date


class TradeDashboard(models.AbstractModel):
    _name = 'msr.trade.dashboard'
    _description = 'Partner Trade Dashboard'

    @api.model
    def _day(self, date):
        # 10 Dec 2026: cannot be misread, whatever the language setting.
        return format_date(
            self.env, date, date_format='d MMM yyyy') if date else ''

    @api.model
    def _period_domain(self, period):
        today = fields.Date.context_today(self)
        month = today.replace(day=1)
        if period == 'month':
            return [('date', '>=', month)]
        if period == 'last_month':
            return [('date', '>=', month - relativedelta(months=1)),
                    ('date', '<', month)]
        if period == 'year':
            return [('date', '>=', today.replace(month=1, day=1))]
        return []

    @api.model
    def get_data(self, period='all'):
        """Everything the dashboard shows, for the current company.

        The period limits the trades by purchase date. Cash, partner balances
        and loans are always as of now.
        """
        company = self.env.company
        domain = [('company_id', '=', company.id)]
        trades = domain + [('state', '!=', 'cancel')]
        Deal = self.env['msr.trade.deal']
        return {
            'company': company.name,
            'can_edit': self.env.user.has_group(
                'msr_partner_trade.group_trade_manager'),
            'trades': self._trade_figures(
                Deal.search(trades + self._period_domain(period))),
            'has_trades': bool(Deal.search_count(trades, limit=1)),
            'cash': company._trade_cash_aed(),
            'partners': self._partner_rows(domain),
            'loans': self._loan_rows(domain),
            'to_convert': self._to_convert_rows(domain),
            'open_trades': self._open_trade_rows(domain),
            'months': self._month_rows(domain),
        }

    @api.model
    def _trade_figures(self, deals):
        closed = deals.filtered(lambda deal: deal.state == 'done')
        sale = sale_cost = 0.0
        without_rate = 0
        for deal in deals.filtered('sale_inr'):
            # Real average rate once rupees are converted, else the expected.
            rate = (deal.converted_inr / deal.received_aed
                    if deal.received_aed else deal.expected_rate)
            if rate <= 0:
                without_rate += 1
                continue
            sale += deal.sale_inr / rate
            sale_cost += deal.sale_expense_inr / rate
        purchase_cost = sum(deals.mapped('purchase_expense_aed'))
        return {
            'count': len(deals),
            'closed_count': len(closed),
            'profit': sum(closed.mapped('profit_aed')),
            'purchase': sum(deals.mapped('purchase_aed')),
            'purchase_cost': purchase_cost,
            'sale_inr': sum(deals.mapped('sale_inr')),
            'sale_cost_inr': sum(deals.mapped('sale_expense_inr')),
            'sale': sale,
            'sale_cost': sale_cost,
            'expense': purchase_cost + sale_cost,
            'without_rate': without_rate,
        }

    @api.model
    def _partner_rows(self, domain):
        return [{
            'id': partner.id,
            'name': partner.name,
            'leaving': partner.is_leaving,
            'percentage': partner.percentage,
            'invested': partner.invested_aed,
            'profit': partner.profit_closed_aed,
            'taken': partner.profit_taken_aed,
            'balance': partner.profit_balance_aed,
        } for partner in self.env['msr.trade.partner'].search(
            domain).sorted(lambda p: (-p.invested_aed, p.name))]

    @api.model
    def _loan_rows(self, domain):
        loans = self.env['msr.trade.loan'].search(
            domain + [('state', '!=', 'repaid')], order='due_date, date, id')
        return [{
            'id': loan.id,
            'lender': loan.lender,
            'care_of': loan.care_of_partner_id.name or '',
            'date': self._day(loan.date),
            'due_date': self._day(loan.due_date),
            'overdue': loan.is_overdue,
            'currency': loan.currency_id.name,
            'amount': loan.amount,
            'balance': loan.balance,
            'balance_aed': loan.balance_aed,
        } for loan in loans]

    @api.model
    def _to_convert_rows(self, domain):
        """Trades with rupees not converted yet, whatever the period."""
        deals = self.env['msr.trade.deal'].search(
            domain + [('state', '=', 'open'), ('balance_inr', '>=', 0.01)],
            order='balance_inr desc, id')
        return [{
            'id': deal.id,
            'name': deal.name,
            'title': deal.title,
            'balance': deal.balance_inr,
            'converted': deal.converted_inr,
            'net_sale': deal.net_sale_inr,
        } for deal in deals]

    @api.model
    def _open_trade_rows(self, domain):
        deals = self.env['msr.trade.deal'].search(
            domain + [('state', '=', 'open')])
        steps = {
            'purchase': _('Enter the sale'),
            'sale': _('Convert to AED'),
            'convert': _('Convert the rest to AED'),
            'ready': _('Close the trade'),
        }
        labels = dict(
            deals._fields['stage']._description_selection(self.env))
        return [{
            'id': deal.id,
            'title': deal.title,
            'date': self._day(deal.date),
            'stage': deal.stage,
            'stage_label': labels[deal.stage],
            'next': steps[deal.stage],
            'cost': deal.cost_aed,
            'balance_inr': deal.balance_inr,
        } for deal in deals]

    @api.model
    def _month_rows(self, domain):
        """Profit of closed trades for the last six purchase months."""
        current = fields.Date.context_today(self).replace(day=1)
        months = [current - relativedelta(months=n) for n in range(5, -1, -1)]
        deals = self.env['msr.trade.deal'].search(
            domain + [('state', '=', 'done'), ('date', '>=', months[0])])
        return [{
            'label': format_date(self.env, month, date_format='MMM'),
            'title': format_date(self.env, month, date_format='MMMM yyyy'),
            'profit': sum(deals.filtered(
                lambda deal: deal.date.replace(day=1) == month
            ).mapped('profit_aed')),
            'count': len(deals.filtered(
                lambda deal: deal.date.replace(day=1) == month)),
        } for month in months]
