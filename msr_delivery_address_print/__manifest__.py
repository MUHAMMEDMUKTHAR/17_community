{
    'name': 'Delivery Address Print',
    'version': '19.0.1.0.0',
    'summary': 'Print delivery addresses of eCommerce orders in bulk as one PDF (labels for the delivery partner)',
    'category': 'Sales',
    'author': 'MuhammedMukthar',
    'license': 'LGPL-3',
    'depends': ['sale_management', 'website_sale', 'payment'],
    'data': [
        'security/ir.model.access.csv',
        'report/report_delivery_address.xml',
        'wizard/delivery_address_wizard_views.xml',
    ],
    'installable': True,
    'application': False,
}
