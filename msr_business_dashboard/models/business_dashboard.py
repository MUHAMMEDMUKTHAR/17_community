from collections import defaultdict
from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools.misc import format_date

PERIODS = (
    'today', 'yesterday', 'this_week', 'this_month', 'last_month',
    'last_3_months', 'last_6_months', 'last_year', 'custom',
)
SALE_TYPES = ('out_invoice', 'out_receipt', 'out_refund')
INCOME_TYPES = ('income', 'income_other')
EXPENSE_TYPES = ('expense', 'expense_direct_cost', 'expense_depreciation')
AGES = ('not_due', 'days_30', 'days_60', 'days_90', 'older')
MAX_DAYS = 366 * 5
TOP = 8


class BusinessDashboard(models.AbstractModel):
    _name = 'msr.business.dashboard'
    _description = 'Business Dashboard'

    # ------------------------------------------------------------------
    # Entry point
    # ------------------------------------------------------------------

    @api.model
    def get_data(self, period='this_month', compare='previous', date_from=False, date_to=False):
        """Everything the screen shows for one period.

        :param period: one of ``PERIODS``
        :param compare: ``previous`` (the period before), ``last_year`` or ``none``
        :param date_from: first day, for the ``custom`` period
        :param date_to: last day, for the ``custom`` period
        """
        access = self._get_access()
        current, other = self._get_ranges(period, compare, date_from, date_to)
        company = self.env.company
        result = {
            'access': access,
            'company': company.name,
            'currency': {
                'symbol': company.currency_id.symbol or company.currency_id.name,
                'position': company.currency_id.position,
                'digits': company.currency_id.decimal_places,
                'indian': company.currency_id.name == 'INR',
            },
            'period': self._describe(current),
            'compare': other and self._describe(other) or False,
            'sales': self._get_sales(access, current, other),
        }
        if access['accounting']:
            result['accounting'] = self._get_accounting(current, other)
        return result

    @api.model
    def _get_access(self):
        """What the user may see. All figures are read with sudo, so this is the only gate."""
        user = self.env.user
        accounting = (
            user.has_group('account.group_account_manager')
            or user.has_group('account.group_account_readonly')
        )
        if not accounting and not user.has_group('sales_team.group_sale_salesman'):
            raise AccessError(_("You need sales or accounting rights to open the dashboard."))
        return {
            'accounting': accounting,
            'all_sales': accounting or user.has_group('sales_team.group_sale_salesman_all_leads'),
            'profit': accounting or user.has_group('sales_team.group_sale_manager'),
        }

    # ------------------------------------------------------------------
    # Periods
    # ------------------------------------------------------------------

    @api.model
    def _get_ranges(self, period, compare, date_from=False, date_to=False):
        """Return ``(first day, last day)`` of the period and of its comparison (or None)."""
        if period not in PERIODS or compare not in ('previous', 'last_year', 'none'):
            raise UserError(_("Unknown period or comparison."))
        today = fields.Date.context_today(self)
        month = today.replace(day=1)
        if period == 'today':
            start, end, step = today, today, relativedelta(days=1)
        elif period == 'yesterday':
            start = end = today - timedelta(days=1)
            step = relativedelta(days=1)
        elif period == 'this_week':
            week_start = int(self.env['res.lang']._lang_get(self.env.user.lang or 'en_US').week_start or 1)
            start = today - timedelta(days=(today.isoweekday() - week_start) % 7)
            end, step = today, relativedelta(days=7)
        elif period == 'this_month':
            start, end, step = month, today, relativedelta(months=1)
        elif period == 'last_month':
            start, end = month - relativedelta(months=1), month - timedelta(days=1)
            step = relativedelta(months=1)
        elif period in ('last_3_months', 'last_6_months', 'last_year'):
            step = relativedelta(months={'last_3_months': 3, 'last_6_months': 6, 'last_year': 12}[period])
            start, end = today - step + timedelta(days=1), today
        else:
            start, end = fields.Date.to_date(date_from), fields.Date.to_date(date_to)
            if not start or not end:
                raise UserError(_("Choose the first and the last day."))
            if start > end:
                raise UserError(_("The first day must be before the last day."))
            if (end - start).days >= MAX_DAYS:
                raise UserError(_("Choose a period of at most 5 years."))
            step = relativedelta(days=(end - start).days + 1)

        if compare == 'none':
            return (start, end), None
        if compare == 'last_year':
            year = relativedelta(years=1)
            return (start, end), (start - year, end - year)
        other_start, other_end = start - step, end - step
        if period == 'last_month' or period in ('last_3_months', 'last_6_months', 'last_year'):
            # Whole months: the comparison ends right before the period starts
            other_end = start - timedelta(days=1)
        return (start, end), (other_start, other_end)

    @api.model
    def _describe(self, dates):
        start, end = dates
        label = format_date(self.env, start, date_format='d MMM yyyy')
        if end != start:
            label = '%s – %s' % (label, format_date(self.env, end, date_format='d MMM yyyy'))
        return {'from': fields.Date.to_string(start), 'to': fields.Date.to_string(end), 'label': label}

    @api.model
    def _get_buckets(self, current, other):
        """Split the period into the bars of a chart.

        :return: ``(size, buckets, other_buckets)``. A bucket is ``(first day, last day)``.
            Both lists have the same length. Where one period is longer than the other (a month
            of 31 days beside one of 30), the shorter list ends with None.
        """
        def split(start, end, size):
            buckets, day = [], start
            while day <= end:
                if size == 'month':
                    last = day + relativedelta(day=31)
                else:
                    last = day + timedelta(days=6 if size == 'week' else 0)
                buckets.append((day, min(last, end)))
                day = min(last, end) + timedelta(days=1)
            return buckets

        start, end = current
        days = (end - start).days + 1
        if days == 1:
            # One bar says nothing: show the week that leads up to the day
            start = end - timedelta(days=6)
            other = other and (other[1] - timedelta(days=6), other[1])
        size = 'day' if days <= 31 else 'week' if days <= 120 else 'month'
        buckets = split(start, end, size)
        others = split(*other, size) if other else []
        length = max(len(buckets), len(others))
        buckets += [None] * (length - len(buckets))
        others += [None] * (length - len(others))
        return size, buckets, others

    @api.model
    def _bucket_label(self, bucket, size):
        start, end = bucket
        if size == 'month':
            return format_date(self.env, start, date_format='MMM yyyy')
        return format_date(self.env, start, date_format='d MMM')

    @api.model
    def _fill_buckets(self, buckets, by_day):
        return [
            sum(amount for day, amount in by_day.items() if bucket and bucket[0] <= day <= bucket[1])
            for bucket in buckets
        ]

    @api.model
    def _make_trend(self, current, other, read_days):
        """Series of amounts per bucket. ``read_days(range)`` returns one dict per series."""
        size, buckets, others = self._get_buckets(current, other)

        def fill(some_buckets):
            known = [bucket for bucket in some_buckets if bucket]
            if not known:
                return []
            return [self._fill_buckets(some_buckets, days) for days in read_days((known[0][0], known[-1][1]))]

        return {
            'size': size,
            'week_context': current[0] == current[1],
            'labels': [self._bucket_label(bucket or other_bucket, size) for bucket, other_bucket in zip(buckets, others)],
            'ranges': [bucket and self._describe(bucket) or False for bucket in buckets],
            'other_ranges': [bucket and self._describe(bucket) or False for bucket in others],
            'series': fill(buckets),
            'other_series': fill(others),
        }

    # ------------------------------------------------------------------
    # Sales
    # ------------------------------------------------------------------

    @api.model
    def _sale_accounts(self):
        """Accounts that count as sales. Advances booked on a liability account are left out."""
        return self._accounts(INCOME_TYPES)

    @api.model
    def _accounts(self, types):
        return self.env['account.account'].sudo().search([
            ('company_id', '=', self.env.company.id), ('account_type', 'in', types),
        ])

    @api.model
    def _sale_domain(self, access, dates, accounts=None):
        """Domain on the invoice report for the sales of a period."""
        accounts = self._sale_accounts() if accounts is None else accounts
        domain = [
            ('company_id', '=', self.env.company.id),
            ('move_type', 'in', SALE_TYPES),
            ('state', '=', 'posted'),
            ('account_id', 'in', accounts.ids),
            ('invoice_date', '>=', dates[0]),
            ('invoice_date', '<=', dates[1]),
        ]
        if not access['all_sales']:
            domain.append(('invoice_user_id', '=', self.env.uid))
        return domain

    @api.model
    def _cost_domain(self, access, dates):
        """Domain on journal items for the cost of the goods sold on invoices."""
        domain = [
            ('company_id', '=', self.env.company.id),
            ('parent_state', '=', 'posted'),
            ('display_type', '=', 'cogs'),
            ('move_id.move_type', 'in', SALE_TYPES),
            ('account_id', 'in', self._accounts(EXPENSE_TYPES).ids),
            ('invoice_date', '>=', dates[0]),
            ('invoice_date', '<=', dates[1]),
        ]
        if not access['all_sales']:
            domain.append(('move_id.invoice_user_id', '=', self.env.uid))
        return domain

    @api.model
    def _get_sales_totals(self, access, dates):
        Report = self.env['account.invoice.report'].sudo()
        domain = self._sale_domain(access, dates)
        net, units = Report._read_group(domain, [], ['price_subtotal:sum', 'quantity:sum'])[0]
        billed, bills = Report._read_group(
            domain + [('move_type', '!=', 'out_refund')], [], ['price_subtotal:sum', 'move_id:count_distinct'])[0]
        net, units, billed, bills = net or 0, units or 0, billed or 0, bills or 0
        totals = {
            'net': net,
            'returns': billed - net,
            'bills': bills,
            'average': billed / bills if bills else 0,
            'units': units,
        }
        if access['profit']:
            cost = self.env['account.move.line'].sudo()._read_group(
                self._cost_domain(access, dates), [], ['balance:sum'])[0][0] or 0
            totals['profit'] = net - cost
            totals['margin'] = (net - cost) / net * 100 if net else 0
        return totals

    @api.model
    def _get_sales(self, access, current, other):
        totals = self._get_sales_totals(access, current)
        return {
            'totals': totals,
            'other': self._get_sales_totals(access, other) if other else False,
            'trend': self._make_trend(current, other, lambda dates: self._read_sale_days(access, dates)),
            'products': self._get_products(access, current, other),
            'categories': self._get_categories(access, current),
            'salespeople': self._get_salespeople(access, current, other),
            'customers': self._get_customers(access, current),
        }

    @api.model
    def _read_sale_days(self, access, dates):
        rows = self.env['account.invoice.report'].sudo()._read_group(
            self._sale_domain(access, dates), ['invoice_date:day'], ['price_subtotal:sum'])
        return [{day: amount or 0 for day, amount in rows}]

    @api.model
    def _get_products(self, access, current, other):
        """The best products by amount, by quantity and by profit."""
        rows = self._read_products(access, current)
        before = self._read_products(access, other) if other else {}
        rows = {product: row for product, row in rows.items() if product}
        keys = ['amount', 'quantity'] + (['profit'] if access['profit'] else [])
        total = sum(row['amount'] for row in rows.values())
        result = {}
        for key in keys:
            best = sorted(rows.items(), key=lambda item: (-item[1][key], item[0].id))
            result[key] = [{
                'id': product.id,
                'name': product.name,
                'code': product.default_code or '',
                'uom': product.uom_id.name,
                'share': row['amount'] / total * 100 if total > 0 else 0,
                'other': before[product][key] if product in before else 0,
                **row,
            } for product, row in best[:TOP] if row[key] > 0]
        result['count'] = len([row for row in rows.values() if row['quantity'] > 0])
        return result

    @api.model
    def _read_products(self, access, dates):
        rows = {
            product: {'amount': amount or 0, 'quantity': quantity or 0}
            for product, amount, quantity in self.env['account.invoice.report'].sudo()._read_group(
                self._sale_domain(access, dates), ['product_id'], ['price_subtotal:sum', 'quantity:sum'])
        }
        if access['profit']:
            costs = dict(self.env['account.move.line'].sudo()._read_group(
                self._cost_domain(access, dates), ['product_id'], ['balance:sum']))
            for product, row in rows.items():
                row['profit'] = row['amount'] - (costs.get(product) or 0)
        return rows

    @api.model
    def _get_categories(self, access, dates):
        rows = self.env['account.invoice.report'].sudo()._read_group(
            self._sale_domain(access, dates), ['product_categ_id'], ['price_subtotal:sum'])
        return self._limit([
            {'id': category.id, 'name': category.name or _('Other sales'), 'amount': amount or 0}
            for category, amount in rows
        ], 5)

    @api.model
    def _limit(self, rows, size):
        """Largest amounts first; what does not fit is added up in one last row."""
        rows = sorted((row for row in rows if row['amount']), key=lambda row: -row['amount'])
        if len(rows) > size:
            rest = sum(row['amount'] for row in rows[size - 1:])
            rows = rows[:size - 1] + [{'id': False, 'name': _('Others'), 'amount': rest, 'others': True}]
        return rows

    @api.model
    def _get_salespeople(self, access, current, other):
        Report = self.env['account.invoice.report'].sudo()

        def read(dates):
            domain = self._sale_domain(access, dates)
            amounts = Report._read_group(domain, ['invoice_user_id'], ['price_subtotal:sum'])
            bills = dict(Report._read_group(
                domain + [('move_type', '!=', 'out_refund')], ['invoice_user_id'], ['move_id:count_distinct']))
            return {user: (amount or 0, bills.get(user, 0)) for user, amount in amounts}

        rows = read(current)
        before = read(other) if other else {}
        total = sum(amount for amount, bills in rows.values())
        result = []
        for user, (amount, bills) in sorted(rows.items(), key=lambda item: (-item[1][0], item[0].id)):
            row = {
                'id': user.id,
                'name': user.name or _('No salesperson'),
                'amount': amount,
                'bills': bills,
                'share': amount / total * 100 if total > 0 else 0,
                'other': before[user][0] if user in before else 0,
            }
            if access['profit']:
                cost = self.env['account.move.line'].sudo()._read_group(
                    self._cost_domain(access, current) + [('move_id.invoice_user_id', '=', user.id)],
                    [], ['balance:sum'])[0][0] or 0
                row['profit'] = amount - cost
            result.append(row)
        return result

    @api.model
    def _get_customers(self, access, dates):
        rows = self.env['account.invoice.report'].sudo()._read_group(
            self._sale_domain(access, dates), ['commercial_partner_id'],
            ['price_subtotal:sum', 'move_id:count_distinct'])
        best = sorted(rows, key=lambda row: (-(row[1] or 0), row[0].id))[:6]
        return [
            {'id': partner.id, 'name': partner.name or _('No customer'), 'amount': amount, 'bills': bills}
            for partner, amount, bills in best if amount and amount > 0
        ]

    # ------------------------------------------------------------------
    # Accounting
    # ------------------------------------------------------------------

    @api.model
    def _item_domain(self, accounts, dates=None):
        domain = [
            ('company_id', '=', self.env.company.id),
            ('parent_state', '=', 'posted'),
            ('account_id', 'in', accounts.ids),
        ]
        if dates:
            domain += [('date', '>=', dates[0]), ('date', '<=', dates[1])]
        return domain

    @api.model
    def _get_accounting(self, current, other):
        Item = self.env['account.move.line'].sudo()
        income, expense = self._accounts(INCOME_TYPES), self._accounts(EXPENSE_TYPES)

        def totals(dates):
            earned = -(Item._read_group(self._item_domain(income, dates), [], ['balance:sum'])[0][0] or 0)
            spent = Item._read_group(self._item_domain(expense, dates), [], ['balance:sum'])[0][0] or 0
            return {'income': earned, 'expense': spent, 'profit': earned - spent}

        def days(dates):
            earned = Item._read_group(self._item_domain(income, dates), ['date:day'], ['balance:sum'])
            spent = Item._read_group(self._item_domain(expense, dates), ['date:day'], ['balance:sum'])
            return [{day: -(amount or 0) for day, amount in earned}, {day: amount or 0 for day, amount in spent}]

        expenses = Item._read_group(self._item_domain(expense, current), ['account_id'], ['balance:sum'])
        return {
            'totals': totals(current),
            'other': totals(other) if other else False,
            'trend': self._make_trend(current, None, days),
            'expenses': self._limit([
                {'id': account.id, 'name': account.name, 'amount': amount or 0} for account, amount in expenses
            ], 7),
            'money': self._get_money(),
            'payments': self._get_payments(current),
            'receivable': self._get_open_items('asset_receivable', 1),
            'payable': self._get_open_items('liability_payable', -1),
        }

    @api.model
    def _get_money(self):
        """Balance of each cash and bank account today."""
        accounts = self._accounts(('asset_cash',))
        today = fields.Date.context_today(self)
        rows = self.env['account.move.line'].sudo()._read_group(
            self._item_domain(accounts) + [('date', '<=', today)], ['account_id'], ['balance:sum'])
        rows = [{'id': account.id, 'name': account.name, 'amount': amount or 0} for account, amount in rows]
        return {
            'total': sum(row['amount'] for row in rows),
            'accounts': sorted((row for row in rows if row['amount']), key=lambda row: -row['amount']),
        }

    @api.model
    def _get_payments(self, dates):
        """Money received from customers and paid to suppliers, per journal."""
        Payment = self.env['account.payment'].sudo()
        domain = [
            ('company_id', '=', self.env.company.id), ('state', '=', 'posted'),
            ('is_internal_transfer', '=', False),
            ('date', '>=', dates[0]), ('date', '<=', dates[1]),
        ]
        result = {}
        for name, partner_type, sign in (('received', 'customer', 1), ('paid', 'supplier', -1)):
            rows = Payment._read_group(
                domain + [('partner_type', '=', partner_type)], ['journal_id'],
                ['amount_company_currency_signed:sum', '__count'])
            result[name] = sorted((
                {'id': journal.id, 'name': journal.name, 'amount': sign * (amount or 0), 'count': count}
                for journal, amount, count in rows
            ), key=lambda row: -row['amount'])
        return result

    @api.model
    def _get_open_items(self, account_type, sign):
        """Unpaid amounts today: total, overdue, per age and the largest partners."""
        today = fields.Date.context_today(self)
        Item = self.env['account.move.line'].sudo()
        domain = self._item_domain(self._accounts((account_type,))) + [
            ('reconciled', '=', False), ('amount_residual', '!=', 0),
        ]
        ages = defaultdict(float)
        for item_date, due_date, amount in Item._read_group(
                domain, ['date:day', 'date_maturity:day'], ['amount_residual:sum']):
            late = (today - (due_date or item_date)).days
            age = AGES[0 if late <= 0 else 1 if late <= 30 else 2 if late <= 60 else 3 if late <= 90 else 4]
            ages[age] += sign * amount
        partners = Item._read_group(domain, ['partner_id'], ['amount_residual:sum'])
        partners = sorted((
            {'id': partner.id, 'name': partner.name or _('No partner'), 'amount': sign * amount}
            for partner, amount in partners
        ), key=lambda row: (-row['amount'], row['id']))
        return {
            'total': sum(ages.values()),
            'overdue': sum(amount for age, amount in ages.items() if age != 'not_due'),
            'ages': [{'key': age, 'amount': ages[age]} for age in AGES],
            'partners': [row for row in partners if row['amount'] > 0][:5],
        }

    # ------------------------------------------------------------------
    # Records behind a figure
    # ------------------------------------------------------------------

    @api.model
    def open_records(self, kind, date_from=False, date_to=False, record_id=False):
        """Action with the records behind a figure. Normal access rights apply to the list."""
        access = self._get_access()
        dates = (fields.Date.to_date(date_from), fields.Date.to_date(date_to))
        if kind in ('sales', 'returns', 'product', 'category', 'salesperson', 'customer'):
            return self._open_invoices(access, kind, dates, record_id)
        if not access['accounting']:
            raise AccessError(_("You need accounting rights to open these records."))
        if kind in ('income', 'expense', 'result', 'account', 'money'):
            types = {'income': INCOME_TYPES, 'expense': EXPENSE_TYPES, 'money': ('asset_cash',)}
            accounts = self.env['account.account'].browse(record_id) if record_id else self._accounts(
                types.get(kind, INCOME_TYPES + EXPENSE_TYPES))
            domain = self._item_domain(accounts, dates if dates[0] else None)
            return self._list_action(_('Journal Items'), 'account.move.line', domain, {'search_default_group_by_account': 1})
        if kind in ('payment_received', 'payment_paid'):
            domain = [
                ('company_id', '=', self.env.company.id), ('state', '=', 'posted'),
                ('is_internal_transfer', '=', False), ('journal_id', '=', record_id),
                ('partner_type', '=', 'customer' if kind == 'payment_received' else 'supplier'),
                ('date', '>=', dates[0]), ('date', '<=', dates[1]),
            ]
            return self._list_action(_('Payments'), 'account.payment', domain)
        if kind in ('receivable', 'payable'):
            types = ('asset_receivable',) if kind == 'receivable' else ('liability_payable',)
            domain = self._item_domain(self._accounts(types)) + [('reconciled', '=', False), ('amount_residual', '!=', 0)]
            if record_id:
                domain.append(('partner_id', '=', record_id))
            return self._list_action(
                _('To Receive') if kind == 'receivable' else _('To Pay'), 'account.move.line', domain,
                {'search_default_group_by_partner': 1})
        raise UserError(_("Nothing to open."))

    @api.model
    def _open_invoices(self, access, kind, dates, record_id):
        domain = self._sale_domain(access, dates)
        field = {
            'product': 'product_id', 'category': 'product_categ_id',
            'salesperson': 'invoice_user_id', 'customer': 'commercial_partner_id',
        }.get(kind)
        if field:
            domain.append((field, '=', record_id))
        elif kind == 'returns':
            domain.append(('move_type', '=', 'out_refund'))
        moves = self.env['account.invoice.report'].sudo()._read_group(domain, [], ['move_id:array_agg'])[0][0]
        action = self._list_action(_('Customer Invoices'), 'account.move', [('id', 'in', list(set(moves or [])))])
        action['context'] = {'create': False}
        action['views'] = [
            (self.env.ref('account.view_out_invoice_tree').id, 'tree'), (False, 'form'),
        ]
        return action

    @api.model
    def _list_action(self, name, model, domain, context=None):
        return {
            'type': 'ir.actions.act_window',
            'name': name,
            'res_model': model,
            'views': [(False, 'tree'), (False, 'form')],
            'domain': domain,
            'context': {'create': False, **(context or {})},
            'target': 'current',
        }
