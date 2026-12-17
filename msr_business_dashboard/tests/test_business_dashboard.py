from datetime import date

from freezegun import freeze_time

from odoo import Command
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged

TODAY = '2026-12-17'  # a Thursday


@tagged('post_install', '-at_install')
class TestBusinessDashboard(AccountTestInvoicingCommon):

    @classmethod
    def setUpClass(cls, chart_template_ref=None):
        super().setUpClass(chart_template_ref=chart_template_ref)
        cls.company = cls.company_data['company']
        cls.Dashboard = cls.env['msr.business.dashboard']
        cls.env.user.groups_id += cls.env.ref('account.group_account_manager') + cls.env.ref('sales_team.group_sale_manager')
        groups = 'sales_team.group_sale_salesman'
        cls.anna = new_test_user(cls.env, 'dash_anna', groups, company_id=cls.company.id, company_ids=[Command.set(cls.company.ids)])
        cls.biju = new_test_user(cls.env, 'dash_biju', groups, company_id=cls.company.id, company_ids=[Command.set(cls.company.ids)])
        cls.chief = new_test_user(
            cls.env, 'dash_chief', 'sales_team.group_sale_manager', company_id=cls.company.id, company_ids=[Command.set(cls.company.ids)])
        cls.company.anglo_saxon_accounting = True
        Account = cls.env['account.account']
        stock = {
            name: Account.create({'name': name, 'code': 'DSH%s' % index, 'account_type': 'asset_current', 'reconcile': True})
            for index, name in enumerate(('input', 'output', 'valuation'))
        }
        cls.category = cls.env['product.category'].create({
            'name': 'Tools', 'property_cost_method': 'average', 'property_valuation': 'real_time',
            'property_stock_account_input_categ_id': stock['input'].id,
            'property_stock_account_output_categ_id': stock['output'].id,
            'property_stock_valuation_account_id': stock['valuation'].id,
        })
        cls.drill = cls.env['product.product'].create({
            'name': 'Drill', 'detailed_type': 'product', 'categ_id': cls.category.id, 'standard_price': 60, 'taxes_id': False,
        })
        cls.bit = cls.env['product.product'].create({
            'name': 'Bit', 'detailed_type': 'product', 'categ_id': cls.category.id, 'standard_price': 2, 'taxes_id': False,
        })
        cls.service = cls.env['product.product'].create({'name': 'Fitting', 'detailed_type': 'service', 'taxes_id': False})

    def _invoice(self, day, lines, user=None, move_type='out_invoice', post=True, **values):
        move = self.env['account.move'].create({
            'move_type': move_type, 'partner_id': self.partner_a.id,
            'invoice_date': day, 'date': day, 'invoice_date_due': values.pop('due', day), 'invoice_payment_term_id': False,
            'invoice_user_id': (user or self.env.user).id,
            'invoice_line_ids': [Command.create({
                'product_id': product.id, 'quantity': quantity, 'price_unit': price, 'tax_ids': [Command.clear()], **extra,
            }) for product, quantity, price, extra in [(*line, {})[:4] for line in lines]],
            **values,
        })
        if post:
            move.action_post()
        return move

    def _data(self, period='this_month', compare='previous', user=None, **kwargs):
        dashboard = self.Dashboard.with_user(user) if user else self.Dashboard
        return dashboard.with_company(self.company).get_data(period, compare, **kwargs)

    # ---------------------------------------------------------------- periods

    @freeze_time(TODAY)
    def test_periods(self):
        day = date
        expected = {
            'today': ((day(2026, 12, 17), day(2026, 12, 17)), (day(2026, 12, 16), day(2026, 12, 16))),
            'yesterday': ((day(2026, 12, 16), day(2026, 12, 16)), (day(2026, 12, 15), day(2026, 12, 15))),
            'this_month': ((day(2026, 12, 1), day(2026, 12, 17)), (day(2026, 11, 1), day(2026, 11, 17))),
            'last_month': ((day(2026, 11, 1), day(2026, 11, 30)), (day(2026, 10, 1), day(2026, 10, 31))),
            'last_3_months': ((day(2026, 9, 18), day(2026, 12, 17)), (day(2026, 6, 18), day(2026, 9, 17))),
            'last_6_months': ((day(2026, 6, 18), day(2026, 12, 17)), (day(2025, 12, 18), day(2026, 6, 17))),
            'last_year': ((day(2025, 12, 18), day(2026, 12, 17)), (day(2024, 12, 18), day(2025, 12, 17))),
        }
        for period, ranges in expected.items():
            with self.subTest(period=period):
                self.assertEqual(self.Dashboard._get_ranges(period, 'previous'), ranges)
        self.assertIsNone(self.Dashboard._get_ranges('today', 'none')[1])
        self.assertEqual(
            self.Dashboard._get_ranges('last_month', 'last_year')[1], (day(2025, 11, 1), day(2025, 11, 30)))

    @freeze_time(TODAY)
    def test_week_follows_the_language(self):
        lang = self.env['res.lang']._lang_get(self.env.user.lang or 'en_US')
        for week_start, first in (('1', 14), ('7', 13), ('6', 12), ('4', 17), ('5', 11)):
            lang.week_start = week_start
            current, other = self.Dashboard._get_ranges('this_week', 'previous')
            self.assertEqual(current, (date(2026, 12, first), date(2026, 12, 17)))
            self.assertEqual((current[0] - other[0]).days, 7)
            self.assertEqual((current[1] - other[1]).days, 7)

    def test_month_ends_and_leap_years(self):
        with freeze_time('2027-03-31'):
            self.assertEqual(self.Dashboard._get_ranges('this_month', 'previous')[1], (date(2027, 2, 1), date(2027, 2, 28)))
        with freeze_time('2027-03-05'):
            self.assertEqual(self.Dashboard._get_ranges('last_month', 'previous')[1], (date(2027, 1, 1), date(2027, 1, 31)))
        with freeze_time('2028-02-29'):
            self.assertEqual(self.Dashboard._get_ranges('today', 'last_year')[1], (date(2027, 2, 28), date(2027, 2, 28)))

    def test_custom_period(self):
        ranges = self.Dashboard._get_ranges('custom', 'previous', '2026-12-10', '2026-12-14')
        self.assertEqual(ranges, ((date(2026, 12, 10), date(2026, 12, 14)), (date(2026, 12, 5), date(2026, 12, 9))))
        for wrong in (('2026-12-14', '2026-12-10'), (False, '2026-12-10'), ('2026-12-10', False), ('2000-01-01', '2026-01-01')):
            with self.assertRaises(UserError):
                self.Dashboard._get_ranges('custom', 'previous', *wrong)
        with self.assertRaises(UserError):
            self.Dashboard._get_ranges('tomorrow', 'previous')

    def test_buckets_cover_every_day_once(self):
        for start, end, size, count in (
            ('2026-12-01', '2026-12-17', 'day', 17), ('2026-09-18', '2026-12-17', 'week', 13),
            ('2025-12-18', '2026-12-17', 'month', 13), ('2026-12-17', '2026-12-17', 'day', 7),
        ):
            current, other = self.Dashboard._get_ranges('custom', 'previous', start, end)
            found, buckets, others = self.Dashboard._get_buckets(current, other)
            self.assertEqual((found, len(buckets), len(others)), (size, count, count))
            self.assertEqual(buckets[-1][1], current[1])
            for before, after in zip(buckets, buckets[1:]):
                self.assertEqual((after[0] - before[1]).days, 1)

    @freeze_time(TODAY)
    def test_longer_month_is_compared_to_its_last_day(self):
        self._invoice('2026-10-31', [(self.service, 1, 80)])
        self._invoice('2026-11-30', [(self.service, 1, 50)])
        data = self._data('last_month')
        trend = data['sales']['trend']
        self.assertEqual(len(trend['labels']), 31)
        self.assertEqual(trend['series'][0][29:], [50, 0])
        self.assertEqual(trend['other_series'][0][29:], [0, 80])
        self.assertFalse(trend['ranges'][30])
        self.assertAlmostEqual(sum(trend['other_series'][0]), data['sales']['other']['net'])

    # ---------------------------------------------------------------- sales

    @freeze_time(TODAY)
    def test_sales_figures(self):
        self._invoice('2026-12-02', [(self.drill, 2, 100), (self.bit, 10, 5)], self.anna)
        self._invoice('2026-12-17', [(self.drill, 1, 110), (self.service, 1, 40)], self.biju)
        self._invoice('2026-12-10', [(self.drill, 1, 100)], self.anna, 'out_refund')
        self._invoice('2026-12-10', [(self.drill, 50, 100)], self.anna, post=False)
        self._invoice('2026-11-05', [(self.drill, 1, 100)], self.anna)
        self._invoice('2026-11-25', [(self.drill, 9, 100)], self.anna)  # after 17 November: not compared

        data = self._data()
        totals = data['sales']['totals']
        self.assertAlmostEqual(totals['net'], 300)       # 250 + 150 - 100
        self.assertAlmostEqual(totals['returns'], 100)
        self.assertEqual(totals['bills'], 2)
        self.assertAlmostEqual(totals['average'], 200)   # 400 / 2
        self.assertAlmostEqual(totals['units'], 13)      # 12 + 2 - 1
        self.assertAlmostEqual(totals['profit'], 160)    # 300 - (120 + 20 + 60 - 60)
        self.assertAlmostEqual(totals['margin'], 160 / 3)
        self.assertAlmostEqual(data['sales']['other']['net'], 100)

        trend = data['sales']['trend']
        self.assertEqual(len(trend['labels']), 17)
        self.assertAlmostEqual(sum(trend['series'][0]), 300)
        self.assertAlmostEqual(trend['series'][0][1], 250)
        self.assertAlmostEqual(sum(trend['other_series'][0]), 100)
        self.assertAlmostEqual(trend['other_series'][0][4], 100)

        products = data['sales']['products']
        self.assertEqual([row['name'] for row in products['amount']], ['Drill', 'Bit', 'Fitting'])
        self.assertEqual([row['name'] for row in products['quantity']], ['Bit', 'Drill', 'Fitting'])
        self.assertEqual([row['name'] for row in products['profit']], ['Drill', 'Fitting', 'Bit'])
        drill = products['amount'][0]
        self.assertAlmostEqual(drill['amount'], 210)
        self.assertAlmostEqual(drill['quantity'], 2)
        self.assertAlmostEqual(drill['profit'], 90)
        self.assertAlmostEqual(drill['other'], 100)

        people = {row['id']: row for row in data['sales']['salespeople']}
        self.assertAlmostEqual(people[self.anna.id]['amount'], 150)
        self.assertAlmostEqual(people[self.anna.id]['profit'], 70)
        self.assertEqual(people[self.anna.id]['bills'], 1)
        self.assertAlmostEqual(people[self.biju.id]['amount'], 150)
        self.assertAlmostEqual(people[self.anna.id]['other'], 100)
        self.assertAlmostEqual(sum(row['amount'] for row in data['sales']['categories']), 300)
        self.assertAlmostEqual(data['sales']['customers'][0]['amount'], 300)

    @freeze_time(TODAY)
    def test_one_day_shows_the_week_before(self):
        self._invoice('2026-12-17', [(self.drill, 1, 100)])
        self._invoice('2026-12-16', [(self.drill, 1, 70)])
        data = self._data('today')
        self.assertAlmostEqual(data['sales']['totals']['net'], 100)
        self.assertAlmostEqual(data['sales']['other']['net'], 70)
        self.assertTrue(data['sales']['trend']['week_context'])
        self.assertEqual(data['sales']['trend']['series'][0], [0, 0, 0, 0, 0, 70, 100])

    @freeze_time(TODAY)
    def test_units_and_currency(self):
        dozen = self.env.ref('uom.product_uom_dozen')
        self._invoice('2026-12-05', [(self.bit, 2, 60, {'product_uom_id': dozen.id})])
        foreign = self.currency_data['currency']
        move = self._invoice('2026-12-06', [(self.service, 1, 300)], currency_id=foreign.id)
        data = self._data()
        bits = next(row for row in data['sales']['products']['quantity'] if row['name'] == 'Bit')
        self.assertAlmostEqual(bits['quantity'], 24)
        self.assertNotAlmostEqual(move.amount_untaxed_signed, 300)
        self.assertAlmostEqual(data['sales']['totals']['net'], 120 + move.amount_untaxed_signed)

    @freeze_time(TODAY)
    def test_advance_is_not_a_sale(self):
        advance = self.env['account.account'].create({
            'name': 'Advances', 'code': 'DSHADV', 'account_type': 'liability_current'})
        self._invoice('2026-12-05', [(self.service, 1, 5000, {'account_id': advance.id})])
        totals = self._data()['sales']['totals']
        self.assertEqual((totals['net'], totals['bills']), (0, 0))

    @freeze_time(TODAY)
    def test_taxes_are_left_out(self):
        tax = self.company_data['default_tax_sale']
        move = self._invoice('2026-12-05', [(self.service, 1, 100, {'tax_ids': [Command.set(tax.ids)]})])
        self.assertGreater(move.amount_total, 100)
        self.assertAlmostEqual(self._data()['sales']['totals']['net'], 100)

    @freeze_time(TODAY)
    def test_empty_database(self):
        data = self._data()
        self.assertEqual(data['sales']['totals']['net'], 0)
        self.assertEqual(data['sales']['totals']['average'], 0)
        self.assertEqual(data['sales']['products']['amount'], [])
        self.assertEqual(data['accounting']['receivable']['total'], 0)
        self.assertFalse(self._data(compare='none')['compare'])

    @freeze_time(TODAY)
    def test_other_company_is_left_out(self):
        other = self.company_data_2
        self.env['account.move'].with_company(other['company']).create({
            'move_type': 'out_invoice', 'partner_id': self.partner_a.id, 'invoice_date': '2026-12-05',
            'invoice_line_ids': [Command.create({
                'name': 'x', 'quantity': 1, 'price_unit': 900, 'tax_ids': False,
                'account_id': other['default_account_revenue'].id})],
        }).action_post()
        self.assertEqual(self._data()['sales']['totals']['net'], 0)

    # ---------------------------------------------------------------- accounting

    @freeze_time(TODAY)
    def test_accounting_figures(self):
        invoice = self._invoice('2026-12-02', [(self.drill, 2, 100)], due='2026-12-10')
        self._invoice('2026-08-01', [(self.service, 1, 500)], due='2026-08-31')
        bill = self._invoice('2026-12-03', [(self.service, 1, 75)], move_type='in_invoice', due='2026-12-31')
        register = self.env['account.payment.register'].with_context(active_model='account.move', active_ids=invoice.ids)
        bank = self.company_data['default_journal_bank']
        bank.inbound_payment_method_line_ids.payment_account_id = bank.default_account_id
        register.create({'amount': 50, 'payment_date': '2026-12-04', 'journal_id': bank.id}).action_create_payments()

        books = self._data()['accounting']
        self.assertAlmostEqual(books['totals']['income'], 200)
        self.assertAlmostEqual(books['totals']['expense'], 195)  # 120 cost of goods + 75 bill
        self.assertAlmostEqual(books['totals']['profit'], 5)
        self.assertAlmostEqual(sum(row['amount'] for row in books['expenses']), 195)
        self.assertAlmostEqual(sum(books['trend']['series'][0]), 200)
        self.assertAlmostEqual(sum(books['trend']['series'][1]), 195)
        self.assertAlmostEqual(books['money']['total'], 50)
        self.assertEqual([(row['id'], row['amount']) for row in books['payments']['received']], [(bank.id, 50)])
        self.assertEqual(books['payments']['paid'], [])

        action = self.Dashboard.with_company(self.company).open_records('payment_received', '2026-12-01', '2026-12-17', bank.id)
        self.assertAlmostEqual(sum(self.env['account.payment'].search(action['domain']).mapped('amount')), 50)

        receivable = books['receivable']
        self.assertAlmostEqual(receivable['total'], 650)
        self.assertAlmostEqual(receivable['overdue'], 650)
        ages = {row['key']: row['amount'] for row in receivable['ages']}
        self.assertAlmostEqual(ages['days_30'], 150)
        self.assertAlmostEqual(ages['older'], 500)
        payable = books['payable']
        self.assertAlmostEqual(payable['total'], bill.amount_residual)
        self.assertAlmostEqual(payable['overdue'], 0)

    # ---------------------------------------------------------------- access

    @freeze_time(TODAY)
    def test_access(self):
        self._invoice('2026-12-02', [(self.drill, 1, 100)], self.anna)
        self._invoice('2026-12-02', [(self.drill, 1, 300)], self.biju)

        own = self._data(user=self.anna)
        self.assertNotIn('accounting', own)
        self.assertAlmostEqual(own['sales']['totals']['net'], 100)
        self.assertNotIn('profit', own['sales']['totals'])
        self.assertNotIn('profit', own['sales']['products'])
        self.assertNotIn('profit', own['sales']['products']['amount'][0])
        self.assertEqual([row['id'] for row in own['sales']['salespeople']], [self.anna.id])
        self.assertNotIn('profit', own['sales']['salespeople'][0])

        chief = self._data(user=self.chief)
        self.assertNotIn('accounting', chief)
        self.assertAlmostEqual(chief['sales']['totals']['net'], 400)
        self.assertAlmostEqual(chief['sales']['totals']['profit'], 280)

        Anna = self.Dashboard.with_user(self.anna).with_company(self.company)
        for kind in ('income', 'money', 'receivable', 'account', 'payment_received'):
            with self.assertRaises(AccessError):
                Anna.open_records(kind, '2026-12-01', '2026-12-17')
        stranger = new_test_user(self.env, 'dash_stranger', 'base.group_user')
        with self.assertRaises(AccessError):
            self._data(user=stranger)
        with self.assertRaises(AccessError):
            self.Dashboard.with_user(stranger).open_records('sales', '2026-12-01', '2026-12-17')

    @freeze_time(TODAY)
    def test_records_behind_the_figures(self):
        sale = self._invoice('2026-12-02', [(self.drill, 1, 100)], self.anna)
        other = self._invoice('2026-12-03', [(self.bit, 1, 5)], self.biju)
        refund = self._invoice('2026-12-04', [(self.bit, 1, 5)], self.biju, 'out_refund')

        def moves(kind, record_id=False):
            action = self.Dashboard.with_company(self.company).open_records(kind, '2026-12-01', '2026-12-17', record_id)
            return self.env[action['res_model']].search(action['domain'])

        self.assertEqual(moves('sales'), sale + other + refund)
        self.assertEqual(moves('returns'), refund)
        self.assertEqual(moves('product', self.drill.id), sale)
        self.assertEqual(moves('salesperson', self.biju.id), other + refund)
        self.assertAlmostEqual(-sum(moves('income').mapped('balance')), 100)
        result = -sum(moves('result').mapped('balance'))
        self.assertAlmostEqual(result, self._data()['accounting']['totals']['profit'])
        self.assertAlmostEqual(sum(moves('receivable').mapped('amount_residual')), 100)
