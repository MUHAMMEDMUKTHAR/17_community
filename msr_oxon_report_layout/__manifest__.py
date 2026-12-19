{
    'name': 'OXON Report Layout',
    'version': '17.0.1.6.0',
    'category': 'Accounting/Accounting',
    'summary': 'Branded, ink-saving A4 layout with a light watermark for invoices, quotations, orders and delivery slips',
    'description': """
OXON Report Layout
==================
Adds an "OXON" document layout to Odoo. Every document that uses the company
layout (invoice, credit note, quotation, sales order, request for quotation,
purchase order, delivery slip) gets the same simple header and footer: white
paper, a pale watermark of the OXON mark, thin rules and light tints, to save ink. The header takes the logo,
name and address from the company record. A logo on a dark background is turned
into a version for white paper.
""",
    'author': 'MuhammedMukthar',
    'license': 'LGPL-3',
    'depends': ['l10n_in', 'sale_stock', 'purchase_stock'],
    'data': [
        'views/res_company_views.xml',
        'views/print_button_views.xml',
        'views/report_layout.xml',
        'views/report_documents.xml',
        'data/report_layout_data.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'msr_oxon_report_layout/static/src/print_preview/*',
        ],
        'web.report_assets_common': [
            'msr_oxon_report_layout/static/src/scss/report_layout.scss',
        ],
    },
    'post_init_hook': 'post_init_hook',
    'uninstall_hook': 'uninstall_hook',
    'installable': True,
    'application': False,
}
