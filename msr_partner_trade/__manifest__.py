{
    'name': 'Partner Trade Profit (Dubai - India)',
    'version': '17.0.1.0.0',
    'category': 'Sales',
    'summary': 'Partner investments, AED purchases, INR sales, currency '
               'conversion and profit sharing',
    'description': """
Internal profit tracking for a partnership that buys goods in Dubai (AED) and
sells them in India (INR).

* Partner investments and automatic share percentage
* Purchases and purchase expenses in AED, typed as plain text
* Sales and sale expenses in INR
* INR to AED conversion, each with its own rate
* Profit in AED divided between the partners
* PDF reports for the partners

Works without the Accounting, Sales, Purchase or Inventory apps.
""",
    'author': 'MuhammedMukthar',
    'license': 'LGPL-3',
    'depends': ['mail'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/data.xml',
        'report/trade_reports.xml',
        'views/trade_deal_views.xml',
        'views/trade_partner_views.xml',
        'views/menus.xml',
    ],
    'demo': ['demo/demo.xml'],
    'application': True,
}
