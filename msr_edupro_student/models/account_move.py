# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class AccountMove(models.Model):
    _inherit = "account.move"

    student_id = fields.Many2one(
        "edupro.student",
        string="Student",
        index=True,
        copy=True,
        tracking=True,
        domain="[('parent_id', 'child_of', commercial_partner_id), ('company_id', '=', company_id)]",
    )
    student_code = fields.Char(related="student_id.student_code", string="Student ID")
    student_grade_id = fields.Many2one(
        related="student_id.grade_id", string="Grade", store=True
    )

    @api.onchange("partner_id")
    def _onchange_partner_id_student(self):
        if self.student_id and self.student_id.parent_id.commercial_partner_id != self.partner_id.commercial_partner_id:
            self.student_id = False
        if not self.student_id and self.partner_id and self.move_type in ("out_invoice", "out_refund"):
            students = self.partner_id.commercial_partner_id.student_ids.filtered(
                lambda s: s.state in ("draft", "active")
            )
            if len(students) == 1:
                self.student_id = students

    @api.constrains("student_id", "partner_id")
    def _check_student_parent(self):
        """Only checked on draft documents: posted/legacy invoices are kept as they are."""
        if self.env.context.get("edupro_skip_student_check"):
            return
        for move in self.filtered(lambda m: m.student_id and m.state == "draft"):
            if move.student_id.parent_id.commercial_partner_id != move.commercial_partner_id:
                raise ValidationError(
                    _(
                        "Student %(student)s belongs to %(parent)s, not to the invoice customer.",
                        student=move.student_id.display_name,
                        parent=move.student_id.parent_id.display_name,
                    )
                )

    def _reverse_moves(self, default_values_list=None, cancel=False):
        if default_values_list is None:
            default_values_list = [{} for _move in self]
        for move, values in zip(self, default_values_list):
            if move.student_id and "student_id" not in values:
                values["student_id"] = move.student_id.id
        return super()._reverse_moves(default_values_list=default_values_list, cancel=cancel)
