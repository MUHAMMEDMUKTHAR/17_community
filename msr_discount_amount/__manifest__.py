{
    'name': 'Discount Amount',
    'version': '17.0.1.0.1',
    'category': 'Sales/Sales',
    'summary': 'Discount as an amount or a percentage on order and invoice lines, and a discount button on invoices',
    'description': """
Discount Amount
===============
* Order and invoice lines get a "Disc. Amount" field beside "Disc.%". Entering one
  fills in the other. The one entered last is kept when the quantity or the price
  changes.
* Customer invoices get the "Discount" button of sales orders: a percentage on all
  lines, a global percentage or a fixed amount.
* Printed quotations, orders and invoices show the discount amount of each line and
  the total discount.

The discount is deducted from the sales income (net), as in standard Odoo. The
percentage is kept with ten decimals, so that an amount entered by hand gives
exactly that amount, to the paisa.
""",
    'author': 'MuhammedMukthar',
    'license': 'LGPL-3',
    'depends': ['sale', 'account'],
    'data': [
        'security/ir.model.access.csv',
        'views/sale_order_views.xml',
        'views/account_move_views.xml',
        'wizard/account_move_discount_views.xml',
        'report/report_templates.xml',
    ],
    'post_init_hook': '_enable_line_discounts',
    'installable': True,
}
