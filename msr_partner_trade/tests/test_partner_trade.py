from odoo import fields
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
                if field != 'sale_line_ids':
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

    def _exit(self, partner, **vals):
        wizard = self.env['msr.trade.partner.exit'].with_context(
            **partner.action_make_inactive()['context']).create(vals)
        return wizard

    def test_partners_joining_later(self):
        """4 partners; one joins mid-month, one more the next month."""
        (self.a | self.b).investment_ids.write({'amount': 2500})
        for name in ('C', 'D'):
            self._partner(name, 2500)
        first = self._deal(date='2026-01-05')
        self._partner('E', 2500, date='2026-01-15')
        second = self._deal(date='2026-01-20')
        self._partner('F', 2500, date='2026-02-10')
        third = self._deal(date='2026-02-12')
        for deal, count, percentage in (
                (first, 4, 25), (second, 5, 20), (third, 6, 16.67)):
            shares = self._shares(deal)
            self.assertEqual(len(shares), count)
            self.assertEqual({s[0] for s in shares.values()}, {percentage})
            self.assertAlmostEqual(sum(s[1] for s in shares.values()), 1500)
        # A invests more: only trades bought from that date change.
        self.a.investment_ids = [
            (0, 0, {'date': '2026-02-20', 'amount': 10000})]
        fourth = self._deal(date='2026-02-21')
        self.assertEqual(self._shares(fourth)['A'], (50, 750))
        self.assertEqual(self._shares(third)['A'][0], 16.67)
        history = self.a.share_history
        for text in ('5 ', '15 Jan 2026', '10 Feb 2026', '20 Feb 2026',
                     '25.00 %', '20.00 %', '16.67 %', '50.00 %'):
            self.assertIn(text, history)

    def test_add_investment_button(self):
        form = Form(self.env['msr.trade.investment'].with_context(
            **self.a.action_add_investment()['context']))
        form.amount = 8000
        form.save()
        self.assertEqual(self.a.invested_aed, 20000)

    def test_make_inactive(self):
        deal = self._deal()
        deal.action_close()
        loan = self._loan(
            lender_type='partner', lender_partner_id=self.b.id,
            lender_name=False, care_of_partner_id=False)
        cash = self.company._trade_cash_aed()
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.b.active = False
        wizard = self._exit(self.b)
        self.assertEqual(
            (wizard.capital_aed, wizard.profit_aed, wizard.loan_aed,
             wizard.total_aed), (8000, 600, 1000, 9600))
        wizard.action_confirm()
        self.assertFalse(self.b.active)
        self.assertEqual(self.b.invested_aed, 0)
        self.assertEqual(self.b.profit_balance_aed, 0)
        self.assertEqual(loan.state, 'repaid')
        self.assertEqual(self.company._trade_cash_aed(), cash - 9600)
        self.assertEqual(self.a.percentage, 100)
        # The closed trade still shows the old share.
        self.assertEqual(self._shares(deal)['B'], (40, 600))
        with self.assertRaises(UserError), self.cr.savepoint():
            deal.action_reopen()
        self.b.toggle_active()
        self.assertTrue(self.b.active)

    def test_make_inactive_with_open_trade(self):
        deal = self._deal()
        self._exit(self.b).action_confirm()
        self.assertTrue(self.b.active and self.b.is_leaving)
        self.assertEqual(self.b.invested_aed, 0)
        self.assertEqual(self._shares(deal)['B'], (40, 600))
        later = self._deal(date='2100-01-01', sale_line_ids=[],
                           sale_expense_ids=[], conversion_ids=[])
        self.assertNotIn('B', self._shares(later))
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.b.active = False
        deal.action_close()
        wizard = self._exit(self.b)
        self.assertEqual(wizard.total_aed, 600)
        wizard.action_confirm()
        self.assertFalse(self.b.active)
        self.assertFalse(self.b.is_leaving)

    def test_make_inactive_after_loss(self):
        self._deal(sale=255000).action_close()
        self.assertEqual(self.b.profit_balance_aed, -120)
        cash = self.company._trade_cash_aed()
        wizard = self._exit(self.b)
        self.assertEqual(wizard.total_aed, 7880)
        wizard.action_confirm()
        self.assertFalse(self.b.active)
        self.assertEqual(self.b.profit_balance_aed, 0)
        self.assertEqual(self.company._trade_cash_aed(), cash - 7880)

    def test_leave_on_purchase_date(self):
        deal = self._deal()
        self._exit(self.b, date='2026-02-01').action_confirm()
        self.assertEqual(self._shares(deal)['B'], (40, 600))
        self.assertTrue(self.b.is_leaving)

    def test_cancel(self):
        cash = self.company._trade_cash_aed()
        deal = self._deal()
        self.assertEqual(self.company._trade_cash_aed(), cash + 1500)
        deal.action_cancel()
        self.assertEqual((deal.state, deal.stage), ('cancel', 'cancel'))
        self.assertEqual(self.company._trade_cash_aed(), cash)
        self.assertFalse(deal.expected_known)
        self.assertEqual(
            set(deal.share_ids.mapped('expected_amount_aed')), {0})
        data = self.env['msr.trade.dashboard'].get_data()
        self.assertEqual(data['trades']['count'], 0)
        self.assertEqual(data['open_trades'], [])
        for action in (
                lambda: deal.write({'title': 'X'}),
                lambda: deal.purchase_line_ids.write({'amount': 1}),
                lambda: deal.action_close()):
            with self.assertRaises(UserError), self.cr.savepoint():
                action()
        # A cancelled trade does not hold a partner back.
        self._exit(self.b).action_confirm()
        self.assertFalse(self.b.active)
        self.b.active = True
        deal.action_reopen()
        self.assertEqual(deal.stage, 'ready')
        deal.action_close()
        with self.assertRaises(UserError), self.cr.savepoint():
            deal.action_cancel()
        other = self._deal()
        other.action_cancel()
        with self.assertRaises(UserError), self.cr.savepoint():
            other.unlink()

    def test_delete_partner_with_cancelled_trade(self):
        self._deal().action_cancel()
        self.b.unlink()
        self.assertFalse(self.b.exists())

    def test_conversion_amount_follows_sale(self):
        deal = self._deal(
            sale_line_ids=[], sale_expense_ids=[], conversion_ids=[])
        with Form(deal) as form:
            # Rate first, sale afterwards.
            with form.conversion_ids.new() as line:
                line.rate = 25
            with form.sale_line_ids.new() as line:
                line.amount = 300000
            with form.conversion_ids.edit(0) as line:
                self.assertEqual(line.amount_inr, 300000)
        self.assertEqual(deal.stage, 'ready')
        self.assertEqual(deal.received_aed, 12000)
        # An expense added later lowers the converted amount.
        with Form(deal) as form:
            with form.sale_expense_ids.new() as line:
                line.name = 'Commission'
                line.amount = 5000
        self.assertEqual(deal.conversion_ids.amount_inr, 295000)
        # A later sale is converted at its own rate.
        with Form(deal) as form:
            with form.sale_line_ids.new() as line:
                line.amount = 50000
            with form.conversion_ids.new() as line:
                self.assertEqual(line.amount_inr, 50000)
                line.rate = 20
        self.assertEqual(
            deal.conversion_ids.mapped('amount_inr'), [295000, 50000])
        self.assertEqual(deal.received_aed, 11800 + 2500)
        self.assertEqual(deal.stage, 'ready')

    def test_convert_in_parts(self):
        deal = self._deal(conversion_ids=[])
        with Form(deal) as form:
            with form.conversion_ids.new() as line:
                self.assertEqual(line.amount_inr, 295000)
                line.amount_inr = 100000
                line.rate = 25
            self.assertEqual(form.balance_inr, 195000)
        self.assertEqual(deal.stage, 'convert')
        with Form(deal) as form:
            with form.conversion_ids.new() as line:
                self.assertEqual(line.amount_inr, 195000)
                line.rate = 20
        self.assertEqual(deal.received_aed, 4000 + 9750)
        self.assertEqual(deal.stage, 'ready')
        with self.assertRaises(ValidationError), self.cr.savepoint():
            deal.conversion_ids[0].amount_inr = 100001

    def test_stage_buttons(self):
        """Each Next button asks for what the next stage needs."""
        deal = self.Deal.create({'title': 'Steps', 'date': '2026-02-01'})

        def popup(action, **values):
            action = getattr(deal, action)()
            view = self.env['ir.ui.view'].browse(action['views'][0][0])
            form = Form(self.env[action['res_model']].with_context(
                **action['context']), view=view)
            for name, value in values.items():
                setattr(form, name, value)
            form.save()

        popup('action_add_purchase', name='Goods', amount=10000)
        self.assertEqual(deal.stage, 'purchase')
        popup('action_add_sale', amount=300000)
        self.assertEqual(deal.stage, 'sale')
        popup('action_add_conversion', amount_inr=100000, rate=25)
        self.assertEqual(deal.stage, 'convert')
        popup('action_add_conversion', rate=20)
        self.assertEqual(deal.conversion_ids[-1].amount_inr, 200000)
        self.assertEqual(deal.stage, 'ready')
        deal.action_close()
        self.assertEqual(deal.profit_aed, 4000)
        with self.assertRaises(UserError):
            deal.action_add_sale()

    def test_rupees_to_convert(self):
        def rows():
            return [(r['id'], r['balance'], r['converted'], r['net_sale'])
                    for r in self.env[
                        'msr.trade.dashboard'].get_data('month')['to_convert']]
        part = self._deal(conversion_ids=[
            (0, 0, {'amount_inr': 100000, 'rate': 25})])
        none = self._deal(sale=500000, conversion_ids=[])
        self._deal()
        # Largest first, whatever the period chosen on the dashboard.
        self.assertEqual(rows(), [
            (none.id, 495000, 0, 495000), (part.id, 195000, 100000, 295000)])
        none.action_cancel()
        self.assertEqual(rows(), [(part.id, 195000, 100000, 295000)])
        part.write({'conversion_ids': [
            (0, 0, {'amount_inr': 195000, 'rate': 25})]})
        self.assertEqual(rows(), [])

    def _bodies(self, record):
        self.env.flush_all()
        self.env.cr.precommit.run()
        return ' '.join(record.message_ids.mapped(
            lambda m: '%s %s' % (m.body, ' '.join(
                '%s>%s' % (t.field_id.name,
                           t.new_value_char or t.new_value_text
                           or t.new_value_integer or t.new_value_float)
                for t in m.sudo().tracking_value_ids))))

    def test_everything_is_logged(self):
        deal = self._deal(conversion_ids=[])
        body = self._bodies(deal)
        self.assertIn('Purchase, Goods, 1 Feb 2026', body.replace(
            fields.Date.context_today(deal).strftime('%-d %b %Y'),
            '1 Feb 2026'))
        self.assertIn('INR 300,000.00', body)
        deal.note = 'Checked'
        deal.expected_rate = 24
        deal.conversion_ids = [(0, 0, {
            'amount_inr': 295000, 'rate': 25, 'note': 'Exchange'})]
        body = self._bodies(deal)
        for text in ('note>Checked', '→ 24.0000', 'stage>Ready to Close',
                     'AED 11,800.00, Exchange'):
            self.assertIn(text, body)
        deal.conversion_ids.note = 'Bank'
        self.assertIn('Exchange → Bank', self._bodies(deal))
        # A new investment changes the shares of the open trade.
        self.env['msr.trade.investment'].create({
            'partner_id': self.b.id, 'date': '2026-01-15', 'amount': 4000})
        self.assertIn('A 50.00 %, B 50.00 %', self._bodies(deal))
        deal.action_close()
        body = self._bodies(deal)
        self.assertIn('stage>Closed', body)
        self.assertIn('profit_aed>1500', body)

        self.a.write({'phone': '123', 'email': 'a@b.c', 'note': 'Hello'})
        payout = self.env['msr.trade.payout'].create({
            'partner_id': self.a.id, 'amount': 100, 'note': 'Cash'})
        payout.write({'currency_id': self.env.ref('base.INR').id, 'rate': 25})
        body = self._bodies(self.a)
        for text in ('Investment, 1 Jan 2026, AED 12,000.00', 'phone>123',
                     'email>a@b.c', 'note>Hello', 'AED 100.00, Cash',
                     'AED 100.00 → INR 100.00'):
            self.assertIn(text, body)
        payout.partner_id = self.b
        self.assertIn('Removed', self._bodies(self.a))
        self.assertIn('INR 100.00', self._bodies(self.b))

        loan = self._loan()
        self._bodies(loan)
        loan.write({'lender_phone': '555', 'note': 'Urgent'})
        body = self._bodies(loan)
        for text in ('AED 1,000.00, Rashid', 'lender_phone>555',
                     'note>Urgent'):
            self.assertIn(text, body)

    def test_user_without_email(self):
        user = new_test_user(
            self.env, 'no_mail', 'msr_partner_trade.group_trade_manager',
            company_id=self.company.id, company_ids=[(4, self.company.id)])
        user.partner_id.email = False
        deal = self._deal().with_user(user)
        deal.purchase_line_ids.amount = 9000
        deal.action_close()
        self.assertIn('AED 9,000.00', self._bodies(deal))

    def test_empty_texts_and_rates(self):
        deal = self._deal()
        for record, vals in (
                (deal, {'title': '  '}), (self.a, {'name': ' '}),
                (deal.purchase_line_ids, {'name': ' '}),
                (self._loan(), {'lender_name': ' '}),
                (self.a.investment_ids, {
                    'currency_id': self.env.ref('base.INR').id,
                    'rate': 0.04})):
            with self.assertRaises(ValidationError), self.cr.savepoint():
                record.write(vals)
                record.flush_recordset()

    def test_amounts_have_two_decimals(self):
        deal = self._deal(conversion_ids=[])
        deal.purchase_line_ids.amount = 100.555
        deal.flush_recordset()
        deal.invalidate_recordset()
        deal.purchase_line_ids.invalidate_recordset()
        self.assertEqual(deal.purchase_line_ids.amount, 100.56)

    def test_rate_warning(self):
        warn = self.env['msr.trade.conversion']._rate_warning
        self.assertFalse(warn(0) or warn(25.5))
        self.assertIn('around 25', warn(2550)['warning']['message'])
        self._deal(rate=24)
        self.assertFalse(warn(24) or warn(26))
        for rate in (2550, 2.55, 0.04, 30):
            self.assertIn('24.00', warn(rate)['warning']['message'])
        for model in ('conversion', 'investment', 'payout', 'loan',
                      'loan.repayment'):
            record = self.env['msr.trade.' + model].new({'rate': 2550})
            self.assertTrue(record._onchange_rate())

    def test_dashboard_investment(self):
        self.env['msr.trade.investment'].create({
            'partner_id': self.a.id, 'amount': 2000, 'move_type': 'out'})
        rows = self.env['msr.trade.dashboard'].get_data('month')['partners']
        self.assertEqual(
            {row['name']: row['invested'] for row in rows},
            {'A': 10000, 'B': 8000})
