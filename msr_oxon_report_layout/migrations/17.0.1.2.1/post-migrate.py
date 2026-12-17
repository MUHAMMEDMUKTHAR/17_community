from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Make the print logo of existing companies.

    Odoo does not compute a new stored field by itself on upgrade when its value is
    kept as an attachment.
    """
    env = api.Environment(cr, SUPERUSER_ID, {})
    env['res.company'].search([])._oxon_fill_print_logo()
