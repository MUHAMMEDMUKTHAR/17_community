{
    'name': 'Direct Invoice Delivery',
    'version': '17.0.1.1.0',
    'category': 'Inventory/Delivery',
    'summary': 'Create the delivery order when an invoice without a sales order is confirmed',
    'description': """
Direct Invoice Delivery
=======================
Counter sales are often invoiced directly, without a quotation or a sales
order. Odoo then never moves the goods out of stock. This module creates the
delivery order when such an invoice is confirmed.

* Invoices that come from a sales order are never delivered a second time.
* A Delivery button on every customer invoice and credit note opens its transfers.
* Credit notes bring the goods back with a return receipt.
* Resetting an invoice to draft and confirming it again only moves the difference.
* The cost of goods sold matches the value of the delivered goods.
* Optional automatic validation of the delivery.
""",
    'author': 'MuhammedMukthar',
    'license': 'LGPL-3',
    'depends': ['sale_stock'],
    'data': [
        'views/account_move_views.xml',
        'views/stock_picking_views.xml',
        'views/res_config_settings_views.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': False,
}
