# -*- coding: utf-8 -*-
{
    "name": "EDU PRO Student Master",
    "version": "17.0.1.0.1",
    "summary": "Student master linked to parents, invoices and the UAE invoice PDF",
    "description": """
EDU PRO Student Master
======================
* Student records (student ID, parent / guardian, grade, course, batch,
  academic year, admission date, enrollment status) per company.
* Grade master.
* Students tab on contacts, Student field on customer invoices / credit notes
  (filtered by the invoice customer), Student name and ID on the invoice PDF
  (standard and UAE bilingual layouts).
* Migrates data from the no-code ``x_students`` model when present.
""",
    "author": "MuhammedMukthar",
    "category": "Accounting/Accounting",
    "license": "LGPL-3",
    "depends": ["account", "mail", "l10n_gcc_invoice"],
    "data": [
        "security/student_security.xml",
        "security/ir.model.access.csv",
        "data/student_sequence.xml",
        "views/edupro_grade_views.xml",
        "views/edupro_student_views.xml",
        "views/res_partner_views.xml",
        "views/account_move_views.xml",
        "views/menus.xml",
        "report/report_invoice.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": False,
}
