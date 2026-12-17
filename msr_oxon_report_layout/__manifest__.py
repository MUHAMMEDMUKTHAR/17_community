{
    'name': 'OXON Report Layout',
    'version': '17.0.1.0.0',
    'category': 'Accounting/Accounting',
    'summary': 'Branded A4 layout with a full-page background for invoices, quotations, orders and delivery slips',
    'description': """
OXON Report Layout
==================
Adds an "OXON" document layout to Odoo. Every document that uses the company
layout (invoice, credit note, quotation, sales order, request for quotation,
purchase order, delivery slip) gets the same branded header, footer and
full-page A4 background. The header takes the logo, name and address from the
company record.
""",
    'author': 'MuhammedMukthar',
    'license': 'LGPL-3',
    'depends': ['l10n_in', 'sale_stock', 'purchase_stock'],
    'data': [
        'views/report_layout.xml',
        'views/report_documents.xml',
        'data/report_layout_data.xml',
    ],
    'assets': {
        'web.report_assets_common': [
            'msr_oxon_report_layout/static/src/scss/report_layout.scss',
        ],
    },
    'post_init_hook': 'post_init_hook',
    'uninstall_hook': 'uninstall_hook',
    'installable': True,
    'application': False,
}
