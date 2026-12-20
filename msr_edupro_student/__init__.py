# -*- coding: utf-8 -*-
import logging

from . import models

_logger = logging.getLogger(__name__)


def post_init_hook(env):
    """Copy data from the no-code ``x_students`` model, when it exists.

    * One ``edupro.grade`` per contact tag used as a grade.
    * One ``edupro.student`` per ``x_students`` record.
    * ``account.move.student_id`` filled from ``x_studio_student``.
    * The no-code views that showed ``x_students`` fields on contacts,
      invoices and the invoice PDF are archived (data is kept).
    """
    if "x_students" not in env:
        return
    Old = env["x_students"].with_context(active_test=False)
    fields = Old._fields
    Grade = env["edupro.grade"]
    Student = env["edupro.student"]
    grade_map = {}
    student_map = {}
    for old in Old.search([]):
        grade = False
        tag = old.x_studio_grade if "x_studio_grade" in fields else False
        if tag:
            if tag.id not in grade_map:
                grade_map[tag.id] = Grade.search([("name", "=", tag.name)], limit=1) or Grade.create(
                    {"name": tag.name, "partner_category_id": tag.id}
                )
            grade = grade_map[tag.id]
        vals = {
            "name": old.x_name,
            "student_code": (old.x_studio_student_id if "x_studio_student_id" in fields else False) or "/",
            "parent_id": old.x_studio_parent_guardian.id,
            "grade_id": grade.id if grade else False,
            "course": old.x_studio_course if "x_studio_course" in fields else False,
            "batch": old.x_studio_batch if "x_studio_batch" in fields else False,
            "academic_year": old.x_studio_academic_year if "x_studio_academic_year" in fields else False,
            "admission_date": old.x_studio_admission_date if "x_studio_admission_date" in fields else False,
            "state": (old.x_studio_enrollment_status if "x_studio_enrollment_status" in fields else False) or "draft",
            "legacy_partner_id": old.x_studio_legacy_billing_contact.id
            if "x_studio_legacy_billing_contact" in fields
            else False,
            "notes": old.x_studio_notes if "x_studio_notes" in fields else False,
            "active": old.x_active if "x_active" in fields else True,
        }
        student_map[old.id] = Student.create(vals)

    Move = env["account.move"].with_context(edupro_skip_student_check=True)
    mismatched = []
    if "x_studio_student" in Move._fields:
        for move in Move.with_context(active_test=False).search([("x_studio_student", "!=", False)]):
            new = student_map.get(move.x_studio_student.id)
            if new:
                # student_id is not a protected accounting field: writable on posted moves
                move.write({"student_id": new.id})
                if new.parent_id.commercial_partner_id != move.commercial_partner_id:
                    mismatched.append(move.name)

    old_views = env["ir.ui.view"].search(
        [
            "|",
            "|",
            ("arch_db", "ilike", "x_studio_student"),
            ("arch_db", "ilike", "x_studio_student_ids"),
            ("model", "=", "x_students"),
        ]
    )
    old_views.write({"active": False})
    old_menus = env["ir.ui.menu"].search([("action", "like", "ir.actions.act_window,%")]).filtered(
        lambda m: m.action and getattr(m.action, "res_model", False) == "x_students"
    )
    old_menus.write({"active": False})
    if mismatched:
        _logger.warning(
            "msr_edupro_student: student parent differs from invoice customer on %s", ", ".join(mismatched)
        )
    _logger.info(
        "msr_edupro_student: migrated %s students, %s grades; archived %s old views",
        len(student_map),
        len(grade_map),
        len(old_views),
    )
