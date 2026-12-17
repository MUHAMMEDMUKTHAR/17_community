from . import models

LAYOUT = 'msr_oxon_report_layout.external_layout_oxon'


def post_init_hook(env):
    """Use the OXON layout for the main company as soon as the module is installed."""
    env.company.external_report_layout_id = env.ref(LAYOUT)
    env['res.company'].search([])._oxon_fill_print_logo()


def uninstall_hook(env):
    """Put Odoo's standard layout back on the companies that used the OXON one."""
    companies = env['res.company'].sudo().search([
        ('external_report_layout_id', '=', env.ref(LAYOUT).id),
    ])
    companies.external_report_layout_id = env.ref('web.external_layout_standard')
