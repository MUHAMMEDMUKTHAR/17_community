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
        return {s.partner_id.name: (round(s.percentage, 2), s.amount_aed)
                for s in deal.share_ids}

    def test_requested_example(self):
        deal = self._deal()
        self.assertEqual(deal.cost_aed, 10300)
        self.assertEqual(deal.net_sale_inr, 295000)
        self.assertEqual(deal.received_aed, 11800)
        self.assertEqual(deal.profit_aed, 1500)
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
        self.assertEqual(form.profit_aed, 1500)
        deal = form.save()
        self.assertEqual(deal.profit_aed, 1500)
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
        self.assertEqual(deal.profit_aed, -300)
        deal.purchase_expense_ids[0].amount = 100.01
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
        self.assertEqual(deal.with_user(viewer).profit_aed, 1500)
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
