from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestPartnerTrade(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # A company of its own keeps demo and real data out of the totals.
        cls.company = cls.env['res.company'].create({'name': 'Trade Test'})
        cls.env.user.company_ids += cls.company
        cls.env.user.company_id = cls.company
        cls.env = cls.env(context=dict(
            cls.env.context, allowed_company_ids=cls.company.ids))
        cls.Deal = cls.env['msr.trade.deal']
        cls.a = cls._partner('A', 12000)
        cls.b = cls._partner('B', 8000)

    @classmethod
    def _partner(cls, name, amount, **vals):
        return cls.env['msr.trade.partner'].create({
            'name': name,
            'investment_ids': [(0, 0, dict(
                {'date': '2026-01-01', 'amount': amount}, **vals))],
        })

    def _deal(self, rate=25, sale=300000, **vals):
        return self.Deal.create(dict({
            'title': 'Goods', 'date': '2026-02-01',
            'purchase_line_ids': [(0, 0, {'name': 'Goods', 'amount': 10000})],
            'purchase_expense_ids': [
                (0, 0, {'name': name, 'amount': 100})
                for name in ('Transport', 'Packing', 'Export')],
            'sale_line_ids': [(0, 0, {'name': 'Goods', 'amount': sale})],
            'sale_expense_ids': [
                (0, 0, {'name': 'Commission', 'amount': 5000})],
            'conversion_ids': [
                (0, 0, {'amount_inr': sale - 5000, 'rate': rate})],
        }, **vals))

    def _shares(self, deal):
        return {
            s.partner_id.name: (
                round(s.percentage, 2),
                s.amount_aed if deal.state == 'done'
                else s.expected_amount_aed)
            for s in deal.share_ids}

    def test_requested_example(self):
        deal = self._deal()
        self.assertEqual(deal.cost_aed, 10300)
        self.assertEqual(deal.net_sale_inr, 295000)
        self.assertEqual(deal.received_aed, 11800)
        self.assertEqual(deal.expected_profit_aed, 1500)
        self.assertEqual(deal.profit_aed, 0)
        self.assertEqual(
            self._shares(deal), {'A': (60, 900), 'B': (40, 600)})
        self.assertEqual(self.a.percentage, 60)
        self.assertEqual(self.a.profit_closed_aed, 0)
        deal.action_close()
        self.assertEqual(self.a.profit_closed_aed, 900)

    def test_form_entry(self):
        form = Form(self.Deal)
        form.title = 'Form'
        for field, name, amount in (
                ('purchase_line_ids', 'Goods', 10000),
                ('purchase_expense_ids', 'Packing', 300),
                ('sale_line_ids', 'Goods', 300000),
                ('sale_expense_ids', 'Commission', 5000)):
            with getattr(form, field).new() as line:
                line.name = name
                line.amount = amount
        with form.conversion_ids.new() as line:
            self.assertEqual(line.amount_inr, 295000)
            line.rate = 25
        self.assertEqual(form.expected_profit_aed, 1500)
        deal = form.save()
        self.assertEqual(deal.expected_profit_aed, 1500)
        self.assertEqual(len(deal.sale_expense_ids), 1)
        with Form(deal) as form:
            with form.purchase_expense_ids.new() as line:
                line.name = 'Export'
                line.amount = 100
        self.assertEqual(
            self._shares(deal), {'A': (60, 840), 'B': (40, 560)})

    def test_several_conversions(self):
        deal = self._deal(conversion_ids=[
            (0, 0, {'amount_inr': 100000, 'rate': 25}),
            (0, 0, {'amount_inr': 95000, 'rate': 25.5})])
        self.assertEqual(deal.received_aed, 4000 + 3725.49)
        self.assertEqual(deal.balance_inr, 100000)
        with self.assertRaises(UserError):
            deal.action_close()
        with self.assertRaises(ValidationError):
            deal.conversion_ids = [
                (0, 0, {'amount_inr': 100001, 'rate': 25})]

    def test_loss_and_rounding(self):
        self._partner('C', 10000)
        self.a.investment_ids.amount = 10000
        self.b.investment_ids.amount = 10000
        deal = self._deal(sale=255000)
        self.assertEqual(deal.expected_profit_aed, -300)
        deal.purchase_expense_ids[0].amount = 100.01
        deal.action_close()
        self.assertAlmostEqual(deal.profit_aed, -300.01)
        self.assertAlmostEqual(
            sum(deal.share_ids.mapped('amount_aed')), -300.01)

    def test_investment_date_and_freeze(self):
        deal = self._deal()
        late = self._partner('Late', 20000, date='2026-03-01')
        self.assertNotIn(late, deal.share_ids.partner_id)
        self.a.investment_ids = [
            (0, 0, {'date': '2026-01-15', 'amount': 4000})]
        self.assertEqual(self._shares(deal)['A'][0], 66.67)
        deal.action_close()
        self.a.investment_ids = [
            (0, 0, {'date': '2026-01-16', 'amount': 16000})]
        self.assertEqual(self._shares(deal)['A'][0], 66.67)
        deal.action_reopen()
        self.assertEqual(self._shares(deal)['A'][0], 80)

    def test_closed_is_locked(self):
        deal = self._deal()
        deal.action_close()
        for action in (
                lambda: deal.write({'title': 'X'}),
                lambda: deal.purchase_line_ids.write({'amount': 1}),
                lambda: deal.conversion_ids.write({'rate': 30}),
                lambda: deal.sale_line_ids.unlink(),
                lambda: self.env['msr.trade.line'].create({
                    'deal_id': deal.id, 'line_type': 'sale',
                    'name': 'X', 'amount': 1}),
                lambda: deal.unlink(),
                lambda: self.a.unlink()):
            with self.assertRaises(UserError), self.cr.savepoint():
                action()

    def test_inr_investment_and_withdrawal(self):
        c = self._partner(
            'C', 50000, currency_id=self.env.ref('base.INR').id, rate=25)
        self.assertEqual(c.invested_aed, 2000)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            c.investment_ids = [(0, 0, {'move_type': 'out', 'amount': 2001})]
        with self.assertRaises(ValidationError), self.cr.savepoint():
            c.active = False
        c.investment_ids = [(0, 0, {'move_type': 'out', 'amount': 2000})]
        c.active = False
        self.assertEqual(self.a.percentage, 60)

    def test_delete_partner_refreshes_open_trade(self):
        deal = self._deal()
        self.b.unlink()
        self.assertEqual(self._shares(deal), {'A': (100, 1500)})

    def test_wrong_rate(self):
        with self.assertRaises(ValidationError):
            self._deal(rate=0.04)

    def test_access(self):
        deal = self._deal()
        viewer = new_test_user(
            self.env, 'trade_viewer',
            groups='msr_partner_trade.group_trade_viewer',
            company_id=self.company.id)
        other = new_test_user(
            self.env, 'trade_none', groups='base.group_user',
            company_id=self.company.id)
        self.assertEqual(deal.with_user(viewer).expected_profit_aed, 1500)
        with self.assertRaises(AccessError):
            deal.with_user(viewer).action_close()
        with self.assertRaises(AccessError):
            deal.with_user(other).read(['profit_aed'])
        outsider = new_test_user(
            self.env, 'trade_outsider',
            groups='msr_partner_trade.group_trade_manager',
            company_id=self.env.ref('base.main_company').id,
            company_ids=[(6, 0, self.env.ref('base.main_company').ids)])
        self.assertFalse(self.Deal.with_user(outsider).with_context(
            allowed_company_ids=self.env.ref('base.main_company').ids
        ).search([('id', '=', deal.id)]))

    def test_reports(self):
        deal = self._deal()
        deal.action_close()
        for report, record, text in (
                ('report_trade_deal', deal, '1,500.00'),
                ('report_trade_partner', self.a, '900.00')):
            html = self.env['ir.actions.report']._render_qweb_html(
                'msr_partner_trade.%s' % report, record.ids)[0].decode()
            self.assertIn(text, html)

    def test_stage_and_expected_profit(self):
        deal = self._deal(
            sale_line_ids=[], sale_expense_ids=[], conversion_ids=[])
        self.assertEqual(deal.stage, 'purchase')
        self.assertFalse(deal.expected_known)
        self.assertEqual((deal.profit_aed, deal.expected_profit_aed), (0, 0))
        self.assertEqual(
            set(deal.share_ids.mapped('expected_amount_aed')), {0})
        deal.sale_line_ids = [
            (0, 0, {'date': '2026-02-10', 'name': 'x', 'amount': 295000})]
        self.assertEqual(deal.stage, 'sale')
        deal.expected_rate = 25
        self.assertEqual(deal.expected_profit_aed, 1500)
        deal.conversion_ids = [(0, 0, {
            'date': '2026-02-11', 'amount_inr': 100000, 'rate': 20})]
        self.assertEqual(deal.stage, 'convert')
        self.assertEqual(deal.expected_rate, 20)
        self.assertEqual(deal.expected_profit_aed, 5000 + 9750 - 10300)
        deal.conversion_ids = [(0, 0, {
            'date': '2026-02-12', 'amount_inr': 195000, 'rate': 25})]
        self.assertEqual(deal.stage, 'ready')
        deal.action_close()
        self.assertEqual(deal.stage, 'done')
        self.assertEqual(deal.profit_aed, 5000 + 7800 - 10300)
        self.assertEqual(deal.expected_profit_aed, 0)

    def test_dates(self):
        for field in ('sale_line_ids', 'conversion_ids'):
            deal = self._deal()
            with self.assertRaises(ValidationError), self.cr.savepoint():
                deal[field].date = '2026-01-31'
        with self.assertRaises(ValidationError), self.cr.savepoint():
            deal.date = '2100-01-01'

    def test_cash(self):
        self.assertEqual(self.company._trade_cash_aed(), 20000)
        deal = self._deal(
            sale_line_ids=[], sale_expense_ids=[], conversion_ids=[])
        self.assertEqual(deal.available_cash_aed, 9700)
        second = self._deal(
            sale_line_ids=[], sale_expense_ids=[], conversion_ids=[])
        self.assertEqual(second.available_cash_aed, -600)

    def test_profit_withdrawal(self):
        Payout = self.env['msr.trade.payout']
        deal = self._deal()
        with self.assertRaises(ValidationError), self.cr.savepoint():
            Payout.create({'partner_id': self.a.id, 'amount': 1})
        deal.action_close()
        cash = self.company._trade_cash_aed()
        Payout.create({'partner_id': self.a.id, 'amount': 300})
        inr = Payout.create({
            'partner_id': self.a.id, 'amount': 5000, 'rate': 25,
            'currency_id': self.env.ref('base.INR').id})
        self.assertEqual(inr.amount_aed, 200)
        self.assertEqual(self.a.profit_taken_aed, 500)
        self.assertEqual(self.a.profit_balance_aed, 400)
        self.assertEqual(self.a.invested_aed, 12000)
        self.assertEqual(self.company._trade_cash_aed(), cash - 500)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            Payout.create({'partner_id': self.a.id, 'amount': 400.01})
        action = self.a.action_withdraw_profit()
        form = Form(Payout.with_context(**action['context']))
        self.assertEqual(form.amount, 400)
        form.save()
        self.assertEqual(self.a.profit_balance_aed, 0)
        with self.assertRaises(UserError), self.cr.savepoint():
            self.a.unlink()

    def test_reinvest(self):
        deal = self._deal()
        deal.action_close()
        cash = self.company._trade_cash_aed()
        payout = self.env['msr.trade.payout'].create({
            'partner_id': self.b.id, 'amount': 600, 'date': '2026-03-01',
            'payout_type': 'reinvest'})
        self.assertEqual(self.b.invested_aed, 8600)
        self.assertEqual(self.b.profit_balance_aed, 0)
        self.assertEqual(self.company._trade_cash_aed(), cash)
        self.assertEqual(self._shares(deal)['B'], (40, 600))
        later = self._deal(date='2026-03-02', sale_line_ids=[
            (0, 0, {'date': '2026-03-03', 'name': 'x', 'amount': 300000})],
            conversion_ids=[])
        self.assertEqual(
            later.share_ids.filtered(
                lambda s: s.partner_id == self.b).invested_aed, 8600)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            payout.investment_ids.amount = 1
        payout.amount = 100
        self.assertEqual(self.b.invested_aed, 8100)
        payout.unlink()
        self.assertEqual(self.b.invested_aed, 8000)
        self.assertEqual(self.b.profit_balance_aed, 600)

    def test_changes_are_logged(self):
        deal = self._deal()
        count = len(deal.message_ids)
        deal.purchase_line_ids.amount = 9000
        body = deal.message_ids[0].body
        self.assertIn('AED 10,000.00 → AED 9,000.00', body)
        deal.sale_expense_ids.unlink()
        self.assertEqual(len(deal.message_ids), count + 2)
        self.assertIn('Removed', deal.message_ids[0].body)

    def _loan(self, **vals):
        return self.env['msr.trade.loan'].create(dict({
            'lender_type': 'other', 'lender_name': 'Rashid',
            'care_of_partner_id': self.a.id, 'amount': 1000,
            'date': '2026-02-01', 'due_date': '2026-03-01'}, **vals))

    def test_loan_outside_lender(self):
        cash = self.company._trade_cash_aed()
        loan = self._loan()
        self.assertEqual(loan.lender, 'Rashid')
        self.assertEqual(loan.state, 'open')
        self.assertTrue(loan.is_overdue)
        self.assertEqual(self.company._trade_cash_aed(), cash + 1000)
        # A loan never changes the capital or the share.
        self.assertEqual(self.a.percentage, 60)
        loan.repayment_ids = [(0, 0, {'date': '2026-02-10', 'amount': 400})]
        self.assertEqual((loan.state, loan.balance), ('partial', 600))
        self.assertFalse(loan.date_repaid)
        form = Form(self.env['msr.trade.loan.repayment'].with_context(
            **loan.action_repay()['context']))
        self.assertEqual(form.amount, 600)
        form.date = '2026-02-20'
        form.save()
        self.assertEqual((loan.state, loan.balance), ('repaid', 0))
        self.assertEqual(str(loan.date_repaid), '2026-02-20')
        self.assertFalse(loan.is_overdue)
        self.assertEqual(self.company._trade_cash_aed(), cash)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            loan.repayment_ids = [(0, 0, {'amount': 1})]
        with self.assertRaises(UserError), self.cr.savepoint():
            loan.unlink()

    def test_loan_rules(self):
        for vals in ({'lender_name': False}, {'care_of_partner_id': False},
                     {'lender_type': 'partner'}, {'due_date': '2026-01-31'},
                     {'currency_id': self.env.ref('base.INR').id}):
            with self.assertRaises(ValidationError), self.cr.savepoint():
                self._loan(**vals)
        loan = self._loan()
        with self.assertRaises(ValidationError), self.cr.savepoint():
            loan.repayment_ids = [
                (0, 0, {'date': '2026-01-31', 'amount': 1})]

    def test_loan_inr_from_partner(self):
        cash = self.company._trade_cash_aed()
        loan = self._loan(
            lender_type='partner', lender_partner_id=self.b.id,
            lender_name=False, care_of_partner_id=False, amount=50000,
            currency_id=self.env.ref('base.INR').id, rate=25)
        self.assertEqual((loan.lender, loan.amount_aed), ('B', 2000))
        loan.repayment_ids = [
            (0, 0, {'date': '2026-02-10', 'amount': 25000, 'rate': 20})]
        self.assertEqual((loan.balance, loan.balance_aed), (25000, 1000))
        self.assertEqual(self.company._trade_cash_aed(), cash + 2000 - 1250)

    def test_loan_from_trade_shortage(self):
        empty = {'sale_line_ids': [], 'sale_expense_ids': [],
                 'conversion_ids': []}
        self._deal(**empty)
        deal = self._deal(**empty)
        context = deal.action_record_loan()['context']
        self.assertEqual(context['default_amount'], 600)
        form = Form(self.env['msr.trade.loan'].with_context(**context))
        form.lender_partner_id = self.a
        form.save()
        deal.invalidate_recordset()
        self.assertEqual(deal.available_cash_aed, 0)
        self.assertEqual(len(deal.loan_ids), 1)

    def test_dashboard(self):
        Dashboard = self.env['msr.trade.dashboard']
        empty = Dashboard.get_data()
        self.assertEqual(empty['trades']['count'], 0)
        deal = self._deal()
        deal.action_close()
        self._deal(sale_line_ids=[], sale_expense_ids=[], conversion_ids=[])
        self.env['msr.trade.payout'].create(
            {'partner_id': self.a.id, 'amount': 300})
        self._loan()
        paid = self._loan(lender_name='Old lender')
        paid.repayment_ids = [(0, 0, {'date': '2026-02-02', 'amount': 1000})]
        data = Dashboard.get_data()
        trades = data['trades']
        self.assertEqual(trades['profit'], 1500)
        self.assertEqual(trades['purchase'], 20000)
        self.assertEqual(trades['purchase_cost'], 600)
        self.assertEqual(trades['sale_inr'], 300000)
        self.assertEqual(trades['sale_cost_inr'], 5000)
        self.assertEqual(trades['sale'], 12000)
        self.assertEqual(trades['expense'], 800)
        self.assertEqual(
            [(p['name'], p['profit'], p['taken'], p['balance'])
             for p in data['partners']],
            [('A', 900, 300, 600), ('B', 600, 0, 600)])
        self.assertEqual([l['lender'] for l in data['loans']], ['Rashid'])
        self.assertTrue(data['loans'][0]['overdue'])
        self.assertEqual(len(data['open_trades']), 1)
        self.assertEqual(data['cash'], self.company._trade_cash_aed())
        self.assertEqual(len(data['months']), 6)
        for period in ('month', 'last_month', 'year'):
            Dashboard.get_data(period)
        viewer = new_test_user(
            self.env, 'dash_viewer', company_id=self.company.id,
            groups='msr_partner_trade.group_trade_viewer')
        data = Dashboard.with_user(viewer).get_data()
        self.assertFalse(data['can_edit'])
        other = new_test_user(
            self.env, 'dash_none', company_id=self.company.id,
            groups='base.group_user')
        with self.assertRaises(AccessError):
            Dashboard.with_user(other).get_data()
