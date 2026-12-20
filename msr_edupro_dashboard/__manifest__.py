# -*- coding: utf-8 -*-
{
    "name": "EDU PRO Management Dashboard",
    "version": "17.0.1.1.0",
    "summary": "Management and accountant dashboard: revenue, collections, receivables, cash, students, assets",
    "description": """
Management Dashboard
====================
One screen for owners, management and accountants:

* KPIs with comparison to the previous period: revenue, collections, invoiced,
  collection rate, expenses, net profit, outstanding and overdue receivables,
  cash and bank.
* 12-month revenue / collections / expenses trend, receivables aging,
  revenue by fee type.
* Top overdue customers, outstanding by grade (receivable account),
  bank and cash balances, collections by journal.
* Accountant panel: drafts, unreconciled payments, due this week, scheduled
  entries, lock dates, assets.
* Students (with msr_edupro_student) and assets (with OCA
  account_asset_management) when those modules are installed.
* Every figure opens the records behind it.
""",
    "author": "MuhammedMukthar",
    "category": "Accounting/Accounting",
    "license": "LGPL-3",
    "depends": ["account", "web"],
    "data": [
        "security/dashboard_security.xml",
        "views/dashboard_menus.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "msr_edupro_dashboard/static/src/dashboard/dashboard.scss",
            "msr_edupro_dashboard/static/src/dashboard/dashboard.js",
            "msr_edupro_dashboard/static/src/dashboard/dashboard.xml",
        ],
    },
    "installable": True,
    "application": True,
}
