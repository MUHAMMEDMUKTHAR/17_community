from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from .trade_log import check_text


class TradeLoan(models.Model):
    _name = 'msr.trade.loan'
    _description = 'Loan'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    name = fields.Char(
        string='Reference', readonly=True, copy=False, default='New')
    lender_type = fields.Selection(
        [('partner', 'A partner'), ('other', 'Someone else')],
        string='Borrowed From', required=True, default='partner',
        tracking=True)
    lender_partner_id = fields.Many2one(
        'msr.trade.partner', string='Lending Partner', ondelete='restrict',
        index=True, tracking=True)
    lender_name = fields.Char(string="Lender's Name", tracking=True)
    lender_phone = fields.Char(string="Lender's Phone", tracking=True)
    care_of_partner_id = fields.Many2one(
        'msr.trade.partner', string='Care Of', ondelete='restrict',
        index=True, tracking=True,
        help='The partner through whom the money was borrowed.')
    lender = fields.Char(compute='_compute_lender', store=True)
    company_id = fields.Many2one(
        'res.company', required=True, default=lambda self: self.env.company)
    date = fields.Date(
        string='Borrowed On', required=True, tracking=True,
        default=fields.Date.context_today)
    due_date = fields.Date(
        string='Return By', tracking=True,
        help='The date on which the money was promised back.')
    currency_id = fields.Many2one(
        'res.currency', required=True, tracking=True,
        default=lambda self: self.env.ref('base.AED'),
        domain=lambda self: [('id', 'in', (
            self.env.ref('base.AED') + self.env.ref('base.INR')).ids)])
    is_inr = fields.Boolean(compute='_compute_is_inr')
    amount = fields.Monetary(
        string='Amount Borrowed', required=True, tracking=True)
    rate = fields.Float(
        string='INR per 1 AED', digits=(16, 4), tracking=True,
        help='Only for INR: the rate at which the rupees became dirhams.')
    currency_aed_id = fields.Many2one(
        'res.currency', compute='_compute_currency_aed_id',
        default=lambda self: self.env.ref('base.AED'))
    amount_aed = fields.Monetary(
        string='Borrowed (AED)', currency_field='currency_aed_id',
        compute='_compute_amount_aed', store=True)
    repayment_ids = fields.One2many(
        'msr.trade.loan.repayment', 'loan_id', string='Repayments')
    repaid = fields.Monetary(
        string='Returned', compute='_compute_balance', store=True)
    balance = fields.Monetary(
        string='Still to Return', compute='_compute_balance', store=True)
    balance_aed = fields.Monetary(
        string='Still to Return (AED)', currency_field='currency_aed_id',
        compute='_compute_balance', store=True)
    state = fields.Selection(
        [('open', 'Not Returned'), ('partial', 'Partly Returned'),
         ('repaid', 'Returned')],
        string='Status', compute='_compute_balance', store=True,
        tracking=True)
    date_repaid = fields.Date(
        string='Fully Returned On', compute='_compute_balance', store=True)
    is_overdue = fields.Boolean(compute='_compute_is_overdue')
    note = fields.Text(tracking=True)

    _sql_constraints = [
        ('amount_positive', 'CHECK(amount > 0)',
         'The borrowed amount must be greater than zero.'),
    ]

    @api.depends('company_id')
    def _compute_currency_aed_id(self):
        self.currency_aed_id = self.env.ref('base.AED')

    @api.depends('lender_type', 'lender_partner_id.name', 'lender_name')
    def _compute_lender(self):
        for loan in self:
            loan.lender = (
                loan.lender_partner_id.name if loan.lender_type == 'partner'
                else loan.lender_name)

    @api.depends('name', 'lender')
    def _compute_display_name(self):
        for loan in self:
            loan.display_name = ' - '.join(
                filter(None, [loan.name, loan.lender]))

    @api.depends('currency_id')
    def _compute_is_inr(self):
        inr = self.env.ref('base.INR')
        for loan in self:
            loan.is_inr = loan.currency_id == inr

    @api.depends('amount', 'currency_id', 'rate')
    def _compute_amount_aed(self):
        aed = self.env.ref('base.AED')
        for loan in self:
            amount = loan.amount
            if loan.is_inr:
                amount = amount / loan.rate if loan.rate > 0 else 0.0
            loan.amount_aed = aed.round(amount)

    @api.depends('amount', 'amount_aed', 'repayment_ids.amount',
                 'repayment_ids.date')
    def _compute_balance(self):
        aed = self.env.ref('base.AED')
        for loan in self:
            loan.repaid = sum(loan.repayment_ids.mapped('amount'))
            loan.balance = aed.round(loan.amount - loan.repaid)
            loan.balance_aed = aed.round(
                loan.amount_aed * loan.balance / loan.amount
            ) if loan.amount else 0.0
            dates = [line.date for line in loan.repayment_ids if line.date]
            if loan.amount and loan.balance <= 0:
                loan.state = 'repaid'
            else:
                loan.state = 'partial' if loan.repaid else 'open'
            loan.date_repaid = (
                max(dates) if dates and loan.state == 'repaid' else False)

    @api.depends('due_date', 'state')
    def _compute_is_overdue(self):
        today = fields.Date.context_today(self)
        for loan in self:
            loan.is_overdue = bool(
                loan.due_date and loan.state != 'repaid'
                and loan.due_date < today)

    @api.onchange('lender_type')
    def _onchange_lender_type(self):
        if self.lender_type == 'partner':
            self.lender_name = self.lender_phone = False
            self.care_of_partner_id = False
        else:
            self.lender_partner_id = False

    @api.constrains('lender_type', 'lender_partner_id', 'lender_name',
                    'care_of_partner_id')
    def _check_lender(self):
        check_text(self, 'lender_name')
        for loan in self:
            if loan.lender_type == 'partner' and not loan.lender_partner_id:
                raise ValidationError(_('Choose the partner who lent.'))
            if loan.lender_type == 'other' and not (
                    loan.lender_name and loan.care_of_partner_id):
                raise ValidationError(_(
                    "Enter the lender's name and the partner through whom "
                    "the money was borrowed (Care Of)."))

    @api.onchange('rate')
    def _onchange_rate(self):
        return self.env['msr.trade.conversion']._rate_warning(self.rate)

    @api.constrains('currency_id', 'rate')
    def _check_currency(self):
        aed = self.env.ref('base.AED')
        for loan in self:
            if loan.currency_id != aed and not loan.is_inr:
                raise ValidationError(_('Use AED or INR for loans.'))
            if loan.is_inr and loan.rate < 1:
                raise ValidationError(_(
                    'Enter the rate as INR per 1 AED, for example 25.50.'))
            if loan.repayment_ids and any(
                    line.rate < 1 for line in loan.repayment_ids
                    if loan.is_inr):
                raise ValidationError(_(
                    'Every repayment of an INR loan needs its rate.'))

    @api.constrains('amount', 'date', 'due_date')
    def _check_repayments(self):
        for loan in self:
            if loan.due_date and loan.due_date < loan.date:
                raise ValidationError(_(
                    'Return By cannot be before the date of borrowing.'))
            if loan.balance < 0:
                raise ValidationError(_(
                    '%(loan)s: only %(currency)s %(amount)s was borrowed, '
                    'so more than that cannot be returned.',
                    loan=loan.display_name, currency=loan.currency_id.name,
                    amount=f'{loan.amount:,.2f}'))
            if any(line.date < loan.date for line in loan.repayment_ids):
                raise ValidationError(_(
                    '%s: money cannot be returned before it was borrowed.',
                    loan.display_name))

    def action_repay(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Return Loan'),
            'res_model': 'msr.trade.loan.repayment',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_loan_id': self.id,
                'default_amount': self.balance,
                'default_rate': self.rate,
            },
        }

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            company_id = vals.get('company_id') or self.env.company.id
            vals['name'] = self.env['ir.sequence'].with_company(
                company_id).next_by_code('msr.trade.loan') or 'New'
        loans = super(TradeLoan, self.with_context(
            trade_skip_log=True)).create(vals_list).with_env(self.env)
        Log = self.env['msr.trade.loan.repayment']
        for loan in loans:
            Log._log_post([(loan, text) for text in [
                Log._log_line(_('Borrowed'), '%s %s, %s' % (
                    loan.currency_id.name, f'{loan.amount:,.2f}',
                    loan.lender)),
                *loan.repayment_ids._log_added()]])
        return loans

    @api.ondelete(at_uninstall=False)
    def _unlink_except_repaid(self):
        if self.repayment_ids:
            raise UserError(_(
                'A loan with repayments cannot be deleted. Remove the '
                'repayments first if they are wrong.'))


class TradeLoanRepayment(models.Model):
    _name = 'msr.trade.loan.repayment'
    _description = 'Loan Repayment'
    _inherit = ['msr.trade.log.mixin']
    _order = 'date, id'
    _rec_name = 'loan_id'
    _log_parent = 'loan_id'
    _log_fields = ('date', 'amount', 'rate', 'note')

    loan_id = fields.Many2one(
        'msr.trade.loan', string='Loan', required=True, ondelete='cascade',
        index=True)
    company_id = fields.Many2one(related='loan_id.company_id', store=True)
    date = fields.Date(
        string='Returned On', required=True,
        default=fields.Date.context_today)
    currency_id = fields.Many2one(related='loan_id.currency_id')
    is_inr = fields.Boolean(related='loan_id.is_inr')
    amount = fields.Monetary(string='Amount Returned', required=True)
    rate = fields.Float(string='INR per 1 AED', digits=(16, 4))
    currency_aed_id = fields.Many2one(related='loan_id.currency_aed_id')
    amount_aed = fields.Monetary(
        string='Returned (AED)', currency_field='currency_aed_id',
        compute='_compute_amount_aed', store=True)
    note = fields.Char()

    _sql_constraints = [
        ('amount_positive', 'CHECK(amount > 0)',
         'The returned amount must be greater than zero.'),
    ]

    def _log_name(self):
        return _('Repayment')

    @api.depends('amount', 'rate', 'loan_id.currency_id')
    def _compute_amount_aed(self):
        aed = self.env.ref('base.AED')
        for line in self:
            amount = line.amount
            if line.is_inr:
                amount = amount / line.rate if line.rate > 0 else 0.0
            line.amount_aed = aed.round(amount)

    @api.onchange('rate')
    def _onchange_rate(self):
        return self.env['msr.trade.conversion']._rate_warning(self.rate)

    @api.constrains('amount', 'date', 'rate', 'loan_id')
    def _check_loan(self):
        self.loan_id._check_repayments()
        self.loan_id._check_currency()
