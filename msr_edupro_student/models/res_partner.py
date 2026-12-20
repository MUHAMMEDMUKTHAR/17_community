# -*- coding: utf-8 -*-
from odoo import fields, models


class ResPartner(models.Model):
    _inherit = "res.partner"

    student_ids = fields.One2many("edupro.student", "parent_id", string="Students")
    student_count = fields.Integer(compute="_compute_student_count")

    def _compute_student_count(self):
        data = self.env["edupro.student"]._read_group(
            [("parent_id", "in", [i for i in self.ids if isinstance(i, int)])], ["parent_id"], ["__count"]
        )
        counts = {partner.id: count for partner, count in data}
        for partner in self:
            partner.student_count = counts.get(partner.id, 0)

    def action_view_students(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Students",
            "res_model": "edupro.student",
            "view_mode": "tree,form",
            "domain": [("parent_id", "=", self.id)],
            "context": {"default_parent_id": self.id},
        }
