# -*- coding: utf-8 -*-
from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models


class ManagementDashboard(models.AbstractModel):
    _name = "msr.edupro.dashboard"
    _description = "Management Dashboard"

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    def _sum(self, model, domain, field):
        res = self.env[model]._read_group(domain, [], [f"{field}:sum"])
        return (res[0][0] if res else 0.0) or 0.0

    def _count(self, model, domain):
        return self.env[model].search_count(domain)

    @staticmethod
    def _act(name, model, domain, views=("list", "form"), context=None):
        return {
            "name": name,
            "res_model": model,
            "domain": domain,
            "views": [[False, v] for v in views],
            "context": context or {},
        }

    @staticmethod
    def _pct(cur, prev):
        if not prev:
            return None
        return round((cur - prev) / abs(prev) * 100.0, 1)

    # ------------------------------------------------------------------
    # main entry point
    # ------------------------------------------------------------------
    @api.model
    def get_dashboard_data(self, date_from, date_to):
        date_from = fields.Date.to_date(date_from)
        date_to = fields.Date.to_date(date_to)
        today = fields.Date.context_today(self)
        span = (date_to - date_from).days + 1
        prev_to = date_from - timedelta(days=1)
        prev_from = prev_to - timedelta(days=span - 1)

        companies = self.env.companies
        company = self.env.company
        currency = company.currency_id
        cdom = [("company_id", "in", companies.ids)]
        posted = cdom + [("parent_state", "=", "posted")]

        def period(dfrom, dto, field="date"):
            return [(field, ">=", fields.Date.to_string(dfrom)), (field, "<=", fields.Date.to_string(dto))]

        income_dom = posted + [("account_id.internal_group", "=", "income")]
        expense_dom = posted + [("account_id.internal_group", "=", "expense")]
        pay_dom = cdom + [("state", "=", "posted"), ("payment_type", "=", "inbound"), ("partner_type", "=", "customer")]
        inv_dom = cdom + [("state", "=", "posted"), ("move_type", "in", ("out_invoice", "out_refund"))]
        rec_dom = posted + [("account_id.account_type", "=", "asset_receivable"), ("reconciled", "=", False)]
        overdue_dom = rec_dom + [("date_maturity", "<", fields.Date.to_string(today)), ("amount_residual", ">", 0)]
        cash_dom = posted + [("account_id.account_type", "=", "asset_cash"), ("date", "<=", fields.Date.to_string(date_to))]

        # ---------------- KPIs ----------------
        revenue = -self._sum("account.move.line", income_dom + period(date_from, date_to), "balance")
        revenue_prev = -self._sum("account.move.line", income_dom + period(prev_from, prev_to), "balance")
        expense = self._sum("account.move.line", expense_dom + period(date_from, date_to), "balance")
        expense_prev = self._sum("account.move.line", expense_dom + period(prev_from, prev_to), "balance")
        collections = self._sum("account.payment", pay_dom + period(date_from, date_to), "amount_company_currency_signed")
        collections_prev = self._sum("account.payment", pay_dom + period(prev_from, prev_to), "amount_company_currency_signed")
        invoiced = self._sum("account.move", inv_dom + period(date_from, date_to, "invoice_date"), "amount_total_signed")
        invoiced_prev = self._sum("account.move", inv_dom + period(prev_from, prev_to, "invoice_date"), "amount_total_signed")
        invoice_count = self._count("account.move", inv_dom + [("move_type", "=", "out_invoice")] + period(date_from, date_to, "invoice_date"))
        receivable = self._sum("account.move.line", rec_dom + [("amount_residual", ">", 0)], "amount_residual")
        credits = -self._sum("account.move.line", rec_dom + [("amount_residual", "<", 0)], "amount_residual")
        overdue = self._sum("account.move.line", overdue_dom, "amount_residual")
        overdue_count = len(self.env["account.move.line"]._read_group(overdue_dom, ["partner_id"], ["__count"]))
        cash = self._sum("account.move.line", cash_dom, "balance")
        net_profit = revenue - expense
        net_profit_prev = revenue_prev - expense_prev
        collection_rate = round(collections / invoiced * 100.0, 1) if invoiced else None
        collection_rate_prev = round(collections_prev / invoiced_prev * 100.0, 1) if invoiced_prev else None

        kpis = {
            "revenue": {"value": revenue, "prev": revenue_prev, "delta": self._pct(revenue, revenue_prev)},
            "collections": {"value": collections, "prev": collections_prev, "delta": self._pct(collections, collections_prev)},
            "invoiced": {"value": invoiced, "prev": invoiced_prev, "delta": self._pct(invoiced, invoiced_prev), "count": invoice_count},
            "collection_rate": {"value": collection_rate, "prev": collection_rate_prev,
                                 "delta": round(collection_rate - collection_rate_prev, 1)
                                 if collection_rate is not None and collection_rate_prev is not None else None},
            "expense": {"value": expense, "prev": expense_prev, "delta": self._pct(expense, expense_prev)},
            "net_profit": {"value": net_profit, "prev": net_profit_prev, "delta": self._pct(net_profit, net_profit_prev),
                           "margin": round(net_profit / revenue * 100.0, 1) if revenue else None},
            "receivable": {"value": receivable, "credits": credits, "net": receivable - credits},
            "overdue": {"value": overdue, "customers": overdue_count,
                        "share": round(overdue / receivable * 100.0, 1) if receivable else None},
            "cash": {"value": cash},
        }

        # ---------------- 12-month trend ----------------
        trend_end = date_to.replace(day=1)
        trend_start = trend_end - relativedelta(months=11)
        trend_to = trend_end + relativedelta(months=1, days=-1)
        months = [trend_start + relativedelta(months=i) for i in range(12)]

        def by_month(model, domain, field, sign=1.0, date_field="date"):
            rows = self.env[model]._read_group(
                domain + period(trend_start, trend_to, date_field), [f"{date_field}:month"], [f"{field}:sum"]
            )
            data = {}
            for month, total in rows:
                if month:
                    key = fields.Date.to_date(month).replace(day=1)
                    data[key] = data.get(key, 0.0) + (total or 0.0) * sign
            return [round(data.get(m, 0.0), 2) for m in months]

        trend = {
            "labels": [m.strftime("%b %Y") for m in months],
            "revenue": by_month("account.move.line", income_dom, "balance", -1.0),
            "collections": by_month("account.payment", pay_dom, "amount_company_currency_signed"),
            "expense": by_month("account.move.line", expense_dom, "balance"),
        }

        # ---------------- receivables aging ----------------
        buckets = [
            ("not_due", _("Not due")),
            ("d30", _("1-30 days")),
            ("d60", _("31-60 days")),
            ("d90", _("61-90 days")),
            ("d90p", _("90+ days")),
        ]
        aging = {k: 0.0 for k, _l in buckets}
        for due, total in self.env["account.move.line"]._read_group(rec_dom + [("amount_residual", ">", 0)], ["date_maturity:day"], ["amount_residual:sum"]):
            due = fields.Date.to_date(due) if due else today
            days = (today - due).days
            key = "not_due" if days <= 0 else "d30" if days <= 30 else "d60" if days <= 60 else "d90" if days <= 90 else "d90p"
            aging[key] += total or 0.0
        today_s = fields.Date.to_string(today)

        def ago(days):
            return fields.Date.to_string(today - timedelta(days=days))

        rec_pos = rec_dom + [("amount_residual", ">", 0)]
        aging_domains = {
            "not_due": rec_pos + ["|", ("date_maturity", ">=", today_s), ("date_maturity", "=", False)],
            "d30": rec_pos + [("date_maturity", "<", today_s), ("date_maturity", ">=", ago(30))],
            "d60": rec_pos + [("date_maturity", "<", ago(30)), ("date_maturity", ">=", ago(60))],
            "d90": rec_pos + [("date_maturity", "<", ago(60)), ("date_maturity", ">=", ago(90))],
            "d90p": rec_pos + [("date_maturity", "<", ago(90))],
        }
        aging_out = [
            {"key": k, "label": label, "amount": round(aging[k], 2),
             "action": self._act(_("Receivables: %s", label), "account.move.line", aging_domains[k])}
            for k, label in buckets
        ]
        aging_credit = {
            "amount": round(credits, 2),
            "action": self._act(_("Unapplied customer credits"), "account.move.line",
                                rec_dom + [("amount_residual", "<", 0)], context={"group_by": ["partner_id"]}),
        }

        # ---------------- revenue by fee type ----------------
        fee_rows = self.env["account.move.line"]._read_group(
            income_dom + period(date_from, date_to), ["account_id"], ["balance:sum"], order="balance:sum asc"
        )
        fees = [{"name": acc.name, "code": acc.code, "id": acc.id, "amount": round(-(total or 0.0), 2)} for acc, total in fee_rows if total]
        top_fees = fees[:8]
        other = sum(f["amount"] for f in fees[8:])
        if other:
            top_fees.append({"name": _("Others"), "code": "", "id": False, "amount": round(other, 2)})

        # ---------------- top overdue customers ----------------
        top_overdue = []
        for partner, total, oldest, count in self.env["account.move.line"]._read_group(
            overdue_dom, ["partner_id"], ["amount_residual:sum", "date_maturity:min", "__count"],
            order="amount_residual:sum desc", limit=10,
        ):
            oldest_d = fields.Date.to_date(oldest) if oldest else None
            top_overdue.append({
                "partner": partner.display_name if partner else _("(no partner)"),
                "amount": round(total or 0.0, 2),
                "oldest": fields.Date.to_string(oldest_d) if oldest_d else "",
                "days": (today - oldest_d).days if oldest_d else 0,
                "count": count,
                "action": self._act(partner.display_name if partner else _("Overdue"), "account.move.line",
                                    overdue_dom + [("partner_id", "=", partner.id if partner else False)]),
            })

        # ---------------- outstanding by receivable account (grade) ----------------
        by_grade = [
            {"name": acc.name, "code": acc.code, "amount": round(total or 0.0, 2),
             "action": self._act(_("Outstanding: %s", acc.name), "account.move.line", rec_pos + [("account_id", "=", acc.id)])}
            for acc, total in self.env["account.move.line"]._read_group(
                rec_pos, ["account_id"], ["amount_residual:sum"], order="amount_residual:sum desc")
            if total and abs(total) >= 0.01
        ]

        # ---------------- bank & cash ----------------
        cash_rows = [
            {"name": acc.name, "code": acc.code, "amount": round(total or 0.0, 2),
             "action": self._act(acc.name, "account.move.line", cash_dom + [("account_id", "=", acc.id)])}
            for acc, total in self.env["account.move.line"]._read_group(
                cash_dom, ["account_id"], ["balance:sum"], order="balance:sum desc")
        ]

        # ---------------- collections by journal ----------------
        by_journal = [
            {"name": journal.name, "amount": round(total or 0.0, 2), "count": count,
             "action": self._act(_("Collections: %s", journal.name), "account.payment",
                                 pay_dom + period(date_from, date_to) + [("journal_id", "=", journal.id)])}
            for journal, total, count in self.env["account.payment"]._read_group(
                pay_dom + period(date_from, date_to), ["journal_id"],
                ["amount_company_currency_signed:sum", "__count"], order="amount_company_currency_signed:sum desc")
        ]

        # ---------------- accountant panel ----------------
        week_end = fields.Date.to_string(today + timedelta(days=7))
        draft_inv_dom = cdom + [("state", "=", "draft"), ("move_type", "in", ("out_invoice", "out_refund"))]
        draft_bill_dom = cdom + [("state", "=", "draft"), ("move_type", "in", ("in_invoice", "in_refund"))]
        draft_entry_dom = cdom + [("state", "=", "draft"), ("move_type", "=", "entry"), ("auto_post", "=", "no")]
        scheduled_dom = cdom + [("state", "=", "draft"), ("auto_post", "!=", "no")]
        unrec_pay_dom = cdom + [("state", "=", "posted"), ("is_reconciled", "=", False), ("partner_id", "!=", False)]
        due_week_dom = rec_dom + [("date_maturity", ">=", today_s), ("date_maturity", "<=", week_end)]
        overdue_inv_dom = cdom + [("state", "=", "posted"), ("move_type", "=", "out_invoice"),
                                  ("payment_state", "in", ("not_paid", "partial")),
                                  ("invoice_date_due", "<", today_s)]
        checklist = [
            {"key": "draft_inv", "label": _("Draft customer invoices"), "icon": "fa-file-text-o",
             "count": self._count("account.move", draft_inv_dom),
             "action": self._act(_("Draft customer invoices"), "account.move", draft_inv_dom)},
            {"key": "overdue_inv", "label": _("Overdue invoices"), "icon": "fa-exclamation-triangle",
             "count": self._count("account.move", overdue_inv_dom),
             "amount": self._sum("account.move", overdue_inv_dom, "amount_residual_signed"),
             "action": self._act(_("Overdue invoices"), "account.move", overdue_inv_dom)},
            {"key": "due_week", "label": _("Due in next 7 days"), "icon": "fa-calendar",
             "count": self._count("account.move.line", due_week_dom),
             "amount": self._sum("account.move.line", due_week_dom, "amount_residual"),
             "action": self._act(_("Due in next 7 days"), "account.move.line", due_week_dom)},
            {"key": "unrec_pay", "label": _("Payments not fully matched"), "icon": "fa-chain-broken",
             "count": self._count("account.payment", unrec_pay_dom),
             "action": self._act(_("Payments not fully matched"), "account.payment", unrec_pay_dom)},
            {"key": "draft_bill", "label": _("Draft vendor bills"), "icon": "fa-shopping-cart",
             "count": self._count("account.move", draft_bill_dom),
             "action": self._act(_("Draft vendor bills"), "account.move", draft_bill_dom)},
            {"key": "draft_entry", "label": _("Unposted journal entries"), "icon": "fa-pencil-square-o",
             "count": self._count("account.move", draft_entry_dom),
             "action": self._act(_("Unposted journal entries"), "account.move", draft_entry_dom)},
            {"key": "scheduled", "label": _("Scheduled (auto-post) entries"), "icon": "fa-clock-o",
             "count": self._count("account.move", scheduled_dom),
             "action": self._act(_("Scheduled entries"), "account.move", scheduled_dom)},
        ]
        lock = {
            "fiscal": fields.Date.to_string(company.fiscalyear_lock_date) if company.fiscalyear_lock_date else False,
            "tax": fields.Date.to_string(company.tax_lock_date) if company.tax_lock_date else False,
        }

        # ---------------- optional: students ----------------
        students = False
        if "edupro.student" in self.env:
            Student = self.env["edupro.student"]
            sdom = [("company_id", "in", companies.ids)]
            active_dom = sdom + [("state", "=", "active")]
            new_dom = sdom + period(date_from, date_to, "admission_date")
            grades = [
                {"name": grade.name if grade else _("No grade"), "count": count}
                for grade, count in Student._read_group(active_dom, ["grade_id"], ["__count"])
            ]
            students = {
                "active": Student.search_count(active_dom),
                "total": Student.search_count(sdom),
                "new": Student.search_count(new_dom),
                "grades": sorted(grades, key=lambda g: -g["count"]),
                "action_active": self._act(_("Active students"), "edupro.student", active_dom),
                "action_new": self._act(_("New admissions"), "edupro.student", new_dom),
            }

        # ---------------- optional: assets (OCA account_asset_management) ----------------
        assets = False
        if "account.asset" in self.env and "value_residual" in self.env["account.asset"]._fields:
            adom = [("company_id", "in", companies.ids), ("state", "=", "open")]
            month_end = fields.Date.to_string(today + relativedelta(day=31))
            line_dom = [("asset_id.company_id", "in", companies.ids), ("type", "=", "depreciate"),
                        ("init_entry", "=", False), ("move_check", "=", False), ("line_date", "<=", month_end)]
            assets = {
                "count": self.env["account.asset"].search_count(adom),
                "gross": self._sum("account.asset", adom, "purchase_value"),
                "nbv": self._sum("account.asset", adom, "value_residual"),
                "due_count": self.env["account.asset.line"].search_count(line_dom),
                "due_amount": self._sum("account.asset.line", line_dom, "amount"),
                "action": self._act(_("Assets"), "account.asset", adom),
            }

        # ---------------- click-through actions for KPIs ----------------
        actions = {
            "revenue": self._act(_("Revenue"), "account.move.line", income_dom + period(date_from, date_to),
                                 views=("pivot", "list"), context={"pivot_row_groupby": ["account_id"], "pivot_measures": ["balance"]}),
            "expense": self._act(_("Expenses"), "account.move.line", expense_dom + period(date_from, date_to),
                                 views=("pivot", "list"), context={"pivot_row_groupby": ["account_id"], "pivot_measures": ["balance"]}),
            "collections": self._act(_("Collections"), "account.payment", pay_dom + period(date_from, date_to)),
            "invoiced": self._act(_("Invoices"), "account.move", inv_dom + period(date_from, date_to, "invoice_date")),
            "receivable": self._act(_("Outstanding receivables"), "account.move.line", rec_dom + [("amount_residual", ">", 0)],
                                    context={"group_by": ["partner_id"]}),
            "overdue": self._act(_("Overdue receivables"), "account.move.line", overdue_dom,
                                 context={"group_by": ["partner_id"]}),
            "cash": self._act(_("Bank and cash"), "account.move.line", cash_dom, context={"group_by": ["account_id"]}),
        }

        return {
            "company": ", ".join(companies.mapped("name")),
            "currency": {"symbol": currency.symbol, "name": currency.name, "position": currency.position,
                         "decimals": currency.decimal_places},
            "period": {"from": fields.Date.to_string(date_from), "to": fields.Date.to_string(date_to),
                       "prev_from": fields.Date.to_string(prev_from), "prev_to": fields.Date.to_string(prev_to)},
            "today": today_s,
            "generated": fields.Datetime.to_string(fields.Datetime.context_timestamp(self, fields.Datetime.now())),
            "kpis": kpis,
            "trend": trend,
            "aging": aging_out,
            "aging_credit": aging_credit,
            "fees": top_fees,
            "top_overdue": top_overdue,
            "by_grade": by_grade,
            "cash_rows": cash_rows,
            "by_journal": by_journal,
            "checklist": checklist,
            "lock": lock,
            "students": students,
            "assets": assets,
            "actions": actions,
        }
