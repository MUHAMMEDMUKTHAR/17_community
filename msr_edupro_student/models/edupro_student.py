# -*- coding: utf-8 -*-
from odoo import _, api, fields, models


class EduproStudent(models.Model):
    _name = "edupro.student"
    _description = "Student"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "student_code, name"
    _rec_names_search = ["name", "student_code"]

    name = fields.Char(string="Student Name", required=True, tracking=True)
    student_code = fields.Char(
        string="Student ID", required=True, copy=False, default="/", tracking=True, index=True
    )
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        "res.company", required=True, default=lambda self: self.env.company, index=True
    )
    parent_id = fields.Many2one(
        "res.partner",
        string="Parent / Guardian",
        required=True,
        ondelete="restrict",
        tracking=True,
        index=True,
        domain="['|', ('company_id', '=', False), ('company_id', '=', company_id)]",
    )
    parent_email = fields.Char(related="parent_id.email", string="Parent Email")
    parent_phone = fields.Char(related="parent_id.phone", string="Parent Phone")
    legacy_partner_id = fields.Many2one("res.partner", string="Legacy Billing Contact")
    grade_id = fields.Many2one("edupro.grade", string="Grade", tracking=True, index=True)
    course = fields.Char()
    batch = fields.Char()
    academic_year = fields.Char(help="e.g. 2026-2027")
    admission_date = fields.Date()
    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("active", "Active"),
            ("completed", "Completed"),
            ("withdrawn", "Withdrawn"),
            ("inactive", "Inactive"),
        ],
        string="Enrollment Status",
        required=True,
        default="draft",
        tracking=True,
    )
    notes = fields.Text()
    invoice_ids = fields.One2many("account.move", "student_id", string="Invoices")
    invoice_count = fields.Integer(compute="_compute_invoice_stats")
    amount_due = fields.Monetary(compute="_compute_invoice_stats", string="Amount Due")
    currency_id = fields.Many2one(related="company_id.currency_id")

    _sql_constraints = [
        (
            "student_code_company_uniq",
            "unique(student_code, company_id)",
            "The Student ID must be unique per company.",
        )
    ]

    @api.depends("invoice_ids.state", "invoice_ids.amount_residual_signed")
    def _compute_invoice_stats(self):
        for student in self:
            invoices = student.invoice_ids.filtered(
                lambda m: m.state == "posted" and m.move_type in ("out_invoice", "out_refund")
            )
            student.invoice_count = len(student.invoice_ids)
            student.amount_due = sum(invoices.mapped("amount_residual_signed"))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get("student_code") or vals["student_code"] == "/":
                company = self.env["res.company"].browse(vals.get("company_id")) or self.env.company
                vals["student_code"] = (
                    self.env["ir.sequence"].with_company(company).next_by_code("edupro.student") or "/"
                )
        return super().create(vals_list)

    @api.depends("name", "student_code")
    def _compute_display_name(self):
        for student in self:
            student.display_name = (
                f"[{student.student_code}] {student.name}"
                if student.student_code and student.student_code != "/"
                else student.name
            )

    def action_set_active(self):
        self.write({"state": "active"})

    def action_view_invoices(self):
        self.ensure_one()
        action = self.env["ir.actions.actions"]._for_xml_id("account.action_move_out_invoice_type")
        action.update(
            {
                "domain": [("student_id", "=", self.id)],
                "context": {
                    "default_move_type": "out_invoice",
                    "default_partner_id": self.parent_id.id,
                    "default_student_id": self.id,
                },
                "name": _("Invoices of %s", self.name),
            }
        )
        return action
