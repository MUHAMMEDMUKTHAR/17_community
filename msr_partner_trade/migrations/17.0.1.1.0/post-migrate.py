from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Open trades no longer store a (negative) profit."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    deals = env['msr.trade.deal'].search([])
    env.add_to_compute(deals._fields['profit_aed'], deals)
    shares = env['msr.trade.share'].search([])
    env.add_to_compute(shares._fields['amount_aed'], shares)
    env.flush_all()
