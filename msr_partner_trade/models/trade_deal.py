from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from .trade_log import check_text


class TradeDeal(models.Model):
    _name = 'msr.trade.deal'
    _description = 'Trade'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    name = fields.Char(
        string='Reference', readonly=True, copy=False, default='New')
    title = fields.Char(
        string='Description', required=True, tracking=True,
        help='Short text that identifies this trade.')
    date = fields.Date(
        string='Purchase Date', required=True, tracking=True,
        default=fields.Date.context_today,
        help='Investments made up to this date decide the share of each '
             'partner in this trade.')
    company_id = fields.Many2one(
        'res.company', required=True, default=lambda self: self.env.company)
    state = fields.Selection(
        [('open', 'Open'), ('done', 'Closed'), ('cancel', 'Cancelled')], default='open',
        required=True, readonly=True, copy=False)
    stage = fields.Selection(
        [('purchase', 'Purchase'), ('sale', 'Sold'),
         ('convert', 'Converting'), ('ready', 'Ready to Close'),
         ('done', 'Closed'), ('cancel', 'Cancelled')],
        string='Status', compute='_compute_amounts', store=True,
        tracking=True)
    date_closed = fields.Date(readonly=True, copy=False)
    note = fields.Text(tracking=True)
    # The default gives a new, unsaved trade its currency signs.
    currency_aed_id = fields.Many2one(
        'res.currency', compute='_compute_currencies',
        default=lambda self: self.env.ref('base.AED'))
    currency_inr_id = fields.Many2one(
        'res.currency', compute='_compute_currencies',
        default=lambda self: self.env.ref('base.INR'))

    purchase_line_ids = fields.One2many(
        'msr.trade.line', 'deal_id', string='Purchases',
        domain=[('line_type', '=', 'purchase')],
        context={'default_line_type': 'purchase'}, copy=True)
    purchase_expense_ids = fields.One2many(
        'msr.trade.line', 'deal_id', string='Purchase Expenses',
        domain=[('line_type', '=', 'purchase_expense')],
        context={'default_line_type': 'purchase_expense'}, copy=True)
    sale_line_ids = fields.One2many(
        'msr.trade.line', 'deal_id', string='Sales',
        domain=[('line_type', '=', 'sale')],
        context={'default_line_type': 'sale'})
    sale_expense_ids = fields.One2many(
        'msr.trade.line', 'deal_id', string='Sale Expenses',
        domain=[('line_type', '=', 'sale_expense')],
        context={'default_line_type': 'sale_expense'})
    conversion_ids = fields.One2many(
        'msr.trade.conversion', 'deal_id', string='Conversions')
    share_ids = fields.One2many(
        'msr.trade.share', 'deal_id', string='Partner Shares', copy=False)

    purchase_aed = fields.Monetary(
        string='Purchase (AED)', currency_field='currency_aed_id',
        compute='_compute_amounts', store=True)
    purchase_expense_aed = fields.Monetary(
        string='Purchase Expenses (AED)', currency_field='currency_aed_id',
        compute='_compute_amounts', store=True)
    cost_aed = fields.Monetary(
        string='Total Cost (AED)', currency_field='currency_aed_id',
        compute='_compute_amounts', store=True)
    sale_inr = fields.Monetary(
        string='Sales (INR)', currency_field='currency_inr_id',
        compute='_compute_amounts', store=True)
    sale_expense_inr = fields.Monetary(
        string='Sale Expenses (INR)', currency_field='currency_inr_id',
        compute='_compute_amounts', store=True)
    net_sale_inr = fields.Monetary(
        string='Net Sales (INR)', currency_field='currency_inr_id',
        compute='_compute_amounts', store=True)
    converted_inr = fields.Monetary(
        string='Converted (INR)', currency_field='currency_inr_id',
        compute='_compute_amounts', store=True)
    balance_inr = fields.Monetary(
        string='Still to Convert (INR)', currency_field='currency_inr_id',
        compute='_compute_amounts', store=True)
    received_aed = fields.Monetary(
        string='Received (AED)', currency_field='currency_aed_id',
        compute='_compute_amounts', store=True)
    profit_aed = fields.Monetary(
        string='Profit (AED)', currency_field='currency_aed_id',
        compute='_compute_amounts', store=True, tracking=True,
        help='AED received from conversions - purchase - purchase expenses. '
             'Set when the trade is closed.')
    expected_rate = fields.Float(
        string='Expected Rate (INR per 1 AED)', digits=(16, 4),
        compute='_compute_expected_rate', store=True, readonly=False,
        help='Used only to estimate the profit on the rupees that are not '
             'converted yet. Starts with the last rate used.')
    expected_known = fields.Boolean(compute='_compute_amounts', store=True)
    expected_profit_aed = fields.Monetary(
        string='Expected Profit (AED)', currency_field='currency_aed_id',
        compute='_compute_amounts', store=True,
        help='Profit of an open trade if the remaining rupees are converted '
             'at the expected rate.')
    available_cash_aed = fields.Monetary(
        string='Cash Available (AED)', currency_field='currency_aed_id',
        compute='_compute_available_cash_aed',
        help='Investments + loans + AED received - costs of all trades - '
             'profit withdrawals - returned loans.')

    @api.depends('company_id')
    def _compute_currencies(self):
        self.currency_aed_id = self.env.ref('base.AED')
        self.currency_inr_id = self.env.ref('base.INR')

    @api.depends('purchase_line_ids.amount', 'purchase_expense_ids.amount',
                 'sale_line_ids.amount', 'sale_expense_ids.amount',
                 'conversion_ids.amount_inr', 'conversion_ids.amount_aed',
                 'expected_rate', 'state')
    def _compute_amounts(self):
        aed = self.env.ref('base.AED')
        inr = self.env.ref('base.INR')
        for deal in self:
            deal.purchase_aed = sum(deal.purchase_line_ids.mapped('amount'))
            deal.purchase_expense_aed = sum(
                deal.purchase_expense_ids.mapped('amount'))
            deal.cost_aed = deal.purchase_aed + deal.purchase_expense_aed
            deal.sale_inr = sum(deal.sale_line_ids.mapped('amount'))
            deal.sale_expense_inr = sum(
                deal.sale_expense_ids.mapped('amount'))
            deal.net_sale_inr = deal.sale_inr - deal.sale_expense_inr
            deal.converted_inr = sum(deal.conversion_ids.mapped('amount_inr'))
            deal.balance_inr = deal.net_sale_inr - deal.converted_inr
            deal.received_aed = sum(deal.conversion_ids.mapped('amount_aed'))
            closed = deal.state == 'done'
            result = deal.received_aed - deal.cost_aed
            deal.profit_aed = result if closed else 0.0
            pending = inr.compare_amounts(deal.balance_inr, 0) > 0
            deal.expected_known = bool(
                deal.state == 'open' and deal.sale_inr
                and (not pending or deal.expected_rate > 0))
            if deal.expected_known:
                if pending:
                    result += deal.balance_inr / deal.expected_rate
                deal.expected_profit_aed = aed.round(result)
            else:
                deal.expected_profit_aed = 0.0
            if deal.state != 'open':
                deal.stage = deal.state
            elif not deal.purchase_aed or not deal.sale_inr:
                deal.stage = 'purchase'
            elif not pending:
                deal.stage = 'ready'
            else:
                deal.stage = 'convert' if deal.converted_inr else 'sale'

    @api.depends('conversion_ids.rate', 'conversion_ids.date', 'company_id')
    def _compute_expected_rate(self):
        for deal in self:
            used = deal.conversion_ids.filtered(lambda line: line.rate > 0)
            if used:
                deal.expected_rate = used.sorted(
                    lambda line: line.date or fields.Date.today())[-1].rate
            elif not deal.expected_rate:
                deal.expected_rate = self.env['msr.trade.conversion'].search(
                    [('company_id', '=', deal.company_id.id)],
                    order='date desc, id desc', limit=1).rate

    @api.depends('cost_aed', 'received_aed', 'company_id')
    def _compute_available_cash_aed(self):
        for deal in self:
            # Saved figures of everything else + what is on screen here.
            deal.available_cash_aed = deal.company_id._trade_cash_aed(
                skip_deal=deal._origin) + deal.received_aed - deal.cost_aed

    @api.onchange('sale_line_ids', 'sale_expense_ids')
    def _onchange_net_sale(self):
        """Never convert more than was sold."""
        inr = self.env.ref('base.INR')
        left = self.net_sale_inr
        for line in self.conversion_ids:
            # Lines added before the sale was entered take what is left.
            if inr.is_zero(line.amount_inr) or line.amount_inr > left:
                line.amount_inr = max(left, 0.0)
            left -= line.amount_inr
        self.conversion_ids = self.conversion_ids.filtered(
            lambda line: self.net_sale_inr <= 0
            or not inr.is_zero(line.amount_inr))

    @api.constrains('title')
    def _check_title(self):
        check_text(self, 'title')

    @api.constrains('date')
    def _check_line_dates(self):
        for deal in self:
            lines = deal.sale_line_ids.mapped('date') + \
                deal.conversion_ids.mapped('date')
            if lines and min(lines) < deal.date:
                raise ValidationError(_(
                    '%(deal)s: a sale or conversion is dated %(date)s, before '
                    'the purchase date %(purchase)s.', deal=deal.name,
                    date=min(lines), purchase=deal.date))

    @api.constrains('converted_inr', 'net_sale_inr')
    def _check_converted(self):
        for deal in self:
            if deal.converted_inr and deal.currency_inr_id.compare_amounts(
                    deal.converted_inr, deal.net_sale_inr) > 0:
                raise ValidationError(_(
                    '%(deal)s: the converted amount (INR %(converted)s) is '
                    'more than the net sales (INR %(net)s).',
                    deal=deal.name, converted=f'{deal.converted_inr:,.2f}',
                    net=f'{deal.net_sale_inr:,.2f}'))

    @api.depends('name', 'title')
    def _compute_display_name(self):
        for deal in self:
            deal.display_name = ' - '.join(
                filter(None, [deal.name, deal.title]))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            company_id = vals.get('company_id') or self.env.company.id
            vals['name'] = self.env['ir.sequence'].with_company(
                company_id).next_by_code('msr.trade.deal') or 'New'
        # Lines entered together with a new trade are not logged one by one.
        deals = super(TradeDeal, self.with_context(
            trade_skip_log=True)).create(vals_list).with_env(self.env)
        deals._refresh_shares(log=False)
        deals._log_created()
        return deals

    def write(self, vals):
        locked = {'title', 'date', 'company_id', 'purchase_line_ids',
                  'purchase_expense_ids', 'sale_line_ids', 'sale_expense_ids',
                  'conversion_ids', 'share_ids', 'expected_rate'}
        if locked & set(vals):
            self._check_open()
        # Not a tracked field: it also follows every conversion by itself.
        rates = {deal: deal.expected_rate for deal in self} \
            if 'expected_rate' in vals else {}
        res = super().write(vals)
        for deal, rate in rates.items():
            if rate != deal.expected_rate:
                deal._log_text(_('Changed'), _(
                    'Expected rate: %(old).4f → %(new).4f',
                    old=rate, new=deal.expected_rate))
        if {'date', 'company_id'} & set(vals):
            self._refresh_shares()
        return res

    @api.ondelete(at_uninstall=False)
    def _unlink_except_closed(self):
        # Cancelled trades stay as a record.
        kept = self.filtered(lambda deal: deal.state != 'open')
        if kept:
            raise UserError(_(
                'A closed or cancelled trade cannot be deleted: %s.',
                ', '.join(kept.mapped('name'))))

    def _check_open(self):
        cancelled = self.filtered(lambda deal: deal.state == 'cancel')
        if cancelled and not self.env.context.get('trade_allow_cancelled'):
            raise UserError(_(
                '%s is cancelled. Set it back to open before making changes.',
                ', '.join(cancelled.mapped('name'))))
        closed = self.filtered(lambda deal: deal.state == 'done')
        if closed:
            raise UserError(_(
                '%s is closed. Reopen it before making changes.',
                ', '.join(closed.mapped('name'))))

    @api.model
    def _refresh_open_deals(self, companies):
        self.search([
            ('state', '=', 'open'), ('company_id', 'in', companies.ids),
        ])._refresh_shares()

    def _log_text(self, label, text):
        Log = self.env['msr.trade.line']
        Log._log_post([(deal, Log._log_line(label, text)) for deal in self])

    def _log_created(self):
        for deal in self:
            lines = deal.purchase_line_ids | deal.purchase_expense_ids \
                | deal.sale_line_ids | deal.sale_expense_ids
            lines._log_post([(deal, text) for text in (
                lines._log_added() + deal.conversion_ids._log_added())])

    def _log_shares(self):
        for deal in self:
            deal._message_log(body=self.env['msr.trade.line']._log_line(
                _('Partner shares'), ', '.join(
                    '%s %.2f %%' % (share.partner_id.name, share.percentage)
                    for share in deal.share_ids) or _('none')))

    def _refresh_shares(self, log=True):
        """Align the partner capital of open trades with the investments.

        Closed trades keep the shares they were closed with.
        """
        aed = self.env.ref('base.AED')
        for deal in self.filtered(lambda d: d.state == 'open'):
            capital = {
                partner.id: amount
                for partner, amount in self.env[
                    'msr.trade.investment']._read_group(
                        # Money taken out on the purchase date itself was
                        # still part of this purchase.
                        [('company_id', '=', deal.company_id.id),
                         '|', ('date', '<', deal.date),
                         '&', ('date', '=', deal.date),
                         ('move_type', '=', 'in')],
                        ['partner_id'], ['signed_amount_aed:sum'])
                if aed.compare_amounts(amount, 0) > 0
            }
            commands = []
            for share in deal.share_ids:
                amount = capital.pop(share.partner_id.id, None)
                if amount is None:
                    commands.append((2, share.id))
                elif aed.compare_amounts(amount, share.invested_aed):
                    commands.append((1, share.id, {'invested_aed': amount}))
            commands += [
                (0, 0, {'partner_id': partner_id, 'invested_aed': amount})
                for partner_id, amount in capital.items()]
            if commands:
                deal.write({'share_ids': commands})
                if log:
                    deal._log_shares()

    def _check_partners_active(self):
        inactive = self.share_ids.partner_id.filtered(
            lambda partner: not partner.active)
        if inactive:
            raise UserError(_(
                '%s is inactive and fully paid, but has a share in this '
                'trade. Make the partner active again first.',
                ', '.join(inactive.mapped('name'))))

    def action_close(self):
        self._check_open()
        self._refresh_shares()
        self._check_partners_active()
        for deal in self:
            if not deal.purchase_aed or not deal.sale_inr:
                raise UserError(_(
                    '%s: enter the purchase and the sale before closing.',
                    deal.name))
            if deal.currency_inr_id.compare_amounts(deal.balance_inr, 0):
                raise UserError(_(
                    '%(deal)s: INR %(balance)s is not converted to AED yet.',
                    deal=deal.name, balance=f'{deal.balance_inr:,.2f}'))
            if not deal.share_ids:
                raise UserError(_(
                    '%s: no partner has an investment on or before the '
                    'purchase date.', deal.name))
        self.write({
            'state': 'done',
            'date_closed': fields.Date.context_today(self),
        })

    def _line_action(self, title, model, view, context):
        """Pop-up for the data that takes the trade to its next stage."""
        self.ensure_one()
        self._check_open()
        return {
            'type': 'ir.actions.act_window',
            'name': title,
            'res_model': model,
            'views': [(self.env.ref('msr_partner_trade.%s' % view).id,
                       'form')],
            'target': 'new',
            'context': dict(context, default_deal_id=self.id),
        }

    def action_add_purchase(self):
        return self._line_action(
            _('Add Purchase'), 'msr.trade.line', 'view_trade_line_form',
            {'default_line_type': 'purchase'})

    def action_add_sale(self):
        return self._line_action(
            _('Add Sale'), 'msr.trade.line', 'view_trade_line_form',
            {'default_line_type': 'sale'})

    def action_add_conversion(self):
        return self._line_action(
            _('Convert to AED'), 'msr.trade.conversion',
            'view_trade_conversion_form',
            {'default_amount_inr': self.balance_inr})

    def action_cancel(self):
        self._check_open()
        self.write({'state': 'cancel'})

    def action_reopen(self):
        self._check_partners_active()
        self.write({'state': 'open', 'date_closed': False})
        self._refresh_shares()
