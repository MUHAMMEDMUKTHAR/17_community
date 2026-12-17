{
    'name': 'Business Dashboard',
    'version': '17.0.1.0.0',
    'category': 'Sales/Sales',
    'summary': 'Sales and accounting dashboard with period filters, comparison, top products and salespeople',
    'description': """
Business Dashboard
==================
One screen for the owner of a shop or a trading company.

* Periods: today, yesterday, this week, this month, last month, last 3 months,
  last 6 months, last 1 year, or any dates.
* Comparison with the period before, or with the same dates last year.
* Sales, gross profit, number of bills, average bill, units sold.
* Sales trend, categories, best selling products, salespeople, best customers.
* Income, expenses, net profit, cash and bank, money to receive and to pay.
* Every figure opens the records behind it.

Sales are posted customer invoices less credit notes. Accounting figures are
shown only to users with accounting rights, and a salesperson without access to
all documents sees only their own sales.
""",
    'author': 'MuhammedMukthar',
    'license': 'LGPL-3',
    'depends': ['sale', 'stock_account'],
    'data': [
        'views/dashboard_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'msr_business_dashboard/static/src/dashboard/*',
        ],
    },
    'installable': True,
    'application': True,
}
