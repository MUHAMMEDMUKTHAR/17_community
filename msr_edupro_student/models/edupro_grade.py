# -*- coding: utf-8 -*-
from odoo import fields, models


class EduproGrade(models.Model):
    _name = "edupro.grade"
    _description = "Grade"
    _order = "sequence, name"

    name = fields.Char(required=True, translate=True)
    code = fields.Char()
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    partner_category_id = fields.Many2one(
        "res.partner.category",
        string="Contact Tag",
        help="Contact tag used for this grade (kept for reporting on contacts).",
    )
    receivable_account_id = fields.Many2one(
        "account.account",
        string="Receivable Account",
        company_dependent=True,
        domain="[('account_type', '=', 'asset_receivable'), ('deprecated', '=', False)]",
        help="Grade-wise receivable account suggested for parents of this grade.",
    )
    student_ids = fields.One2many("edupro.student", "grade_id")
    student_count = fields.Integer(compute="_compute_student_count")

    _sql_constraints = [("name_uniq", "unique(name)", "This grade already exists.")]

    def _compute_student_count(self):
        data = self.env["edupro.student"]._read_group(
            [("grade_id", "in", [i for i in self.ids if isinstance(i, int)])], ["grade_id"], ["__count"]
        )
        counts = {grade.id: count for grade, count in data}
        for grade in self:
            grade.student_count = counts.get(grade.id, 0)
