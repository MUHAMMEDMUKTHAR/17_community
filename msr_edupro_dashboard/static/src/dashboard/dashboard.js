/** @odoo-module **/

import { Component, onWillStart, onWillUnmount, useEffect, useRef, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { loadBundle } from "@web/core/assets";
import { _t } from "@web/core/l10n/translation";

const { DateTime } = luxon;

// categorical slots 1-3 (validated CVD-safe set); status colours for aging
const COLORS = { revenue: "#257de0", expense: "#f47230", collections: "#00b894" };
const AGING_COLORS = ["#0aac23", "#fbb315", "#f18a59", "#dc3c3d", "#a8282a"];

export class ManagementDashboard extends Component {
    static template = "msr_edupro_dashboard.Dashboard";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.actionService = useService("action");
        this.periods = [
            { key: "this_month", label: _t("This Month") },
            { key: "last_month", label: _t("Last Month") },
            { key: "this_quarter", label: _t("This Quarter") },
            { key: "this_year", label: _t("This Year") },
            { key: "last_year", label: _t("Last Year") },
            { key: "custom", label: _t("Custom") },
        ];
        const range = this.computeRange("this_year");
        this.state = useState({
            period: "this_year",
            dateFrom: range.from,
            dateTo: range.to,
            data: null,
            loading: true,
            error: false,
        });
        this.trendRef = useRef("trendChart");
        this.colors = COLORS;
        this.charts = [];

        onWillStart(async () => {
            await loadBundle("web.chartjs_lib");
            await this.load();
        });
        useEffect(
            () => {
                this.renderCharts();
            },
            () => [this.state.data]
        );
        onWillUnmount(() => this.destroyCharts());
    }

    // ------------------------------------------------------------------
    // periods
    // ------------------------------------------------------------------
    computeRange(key) {
        const now = DateTime.local();
        let from, to;
        switch (key) {
            case "this_month":
                from = now.startOf("month");
                to = now.endOf("month");
                break;
            case "last_month":
                from = now.minus({ months: 1 }).startOf("month");
                to = now.minus({ months: 1 }).endOf("month");
                break;
            case "this_quarter":
                from = now.startOf("quarter");
                to = now.endOf("quarter");
                break;
            case "last_year":
                from = now.minus({ years: 1 }).startOf("year");
                to = now.minus({ years: 1 }).endOf("year");
                break;
            case "this_year":
            default:
                from = now.startOf("year");
                to = now.endOf("year");
        }
        return { from: from.toISODate(), to: to.toISODate() };
    }

    async setPeriod(key) {
        this.state.period = key;
        if (key !== "custom") {
            const r = this.computeRange(key);
            this.state.dateFrom = r.from;
            this.state.dateTo = r.to;
            await this.load();
        }
    }

    async onCustomDate(field, ev) {
        this.state[field] = ev.target.value;
        if (this.state.dateFrom && this.state.dateTo && this.state.dateFrom <= this.state.dateTo) {
            await this.load();
        }
    }

    async load() {
        this.state.loading = true;
        this.state.error = false;
        try {
            this.state.data = await this.orm.call("msr.edupro.dashboard", "get_dashboard_data", [
                this.state.dateFrom,
                this.state.dateTo,
            ]);
            this.state.loadedAt = DateTime.local().toFormat("dd LLL yyyy, HH:mm");
        } catch (e) {
            this.state.error = (e && e.data && e.data.message) || String(e);
        } finally {
            this.state.loading = false;
        }
    }

    // ------------------------------------------------------------------
    // formatting
    // ------------------------------------------------------------------
    get cur() {
        return (this.state.data && this.state.data.currency) || { symbol: "", position: "before", decimals: 2, name: "" };
    }

    fmt(value, decimals) {
        const d = decimals === undefined ? this.cur.decimals : decimals;
        const n = Number(value || 0).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
        const code = this.cur.name || this.cur.symbol;
        return this.cur.position === "after" ? `${n} ${code}` : `${code} ${n}`;
    }

    fmtShort(value) {
        const v = Number(value || 0);
        const abs = Math.abs(v);
        const code = this.cur.name || this.cur.symbol;
        let s;
        if (abs >= 1e6) {
            s = (v / 1e6).toLocaleString("en-US", { maximumFractionDigits: 2 }) + "M";
        } else if (abs >= 1e4) {
            s = (v / 1e3).toLocaleString("en-US", { maximumFractionDigits: 1 }) + "K";
        } else {
            s = v.toLocaleString("en-US", { maximumFractionDigits: 0 });
        }
        return `${code} ${s}`;
    }

    fmtDate(iso) {
        return iso ? DateTime.fromISO(iso).toFormat("dd LLL yyyy") : "";
    }

    deltaClass(delta, inverse) {
        if (delta === null || delta === undefined) {
            return "o_msr_delta_none";
        }
        const good = inverse ? delta < 0 : delta > 0;
        return delta === 0 ? "o_msr_delta_none" : good ? "o_msr_delta_up" : "o_msr_delta_down";
    }

    deltaText(delta, unit) {
        if (delta === null || delta === undefined) {
            return _t("no comparison");
        }
        const arrow = delta > 0 ? "▲" : delta < 0 ? "▼" : "•";
        return `${arrow} ${Math.abs(delta).toLocaleString("en-US", { maximumFractionDigits: 1 })}${unit || "%"}`;
    }

    get periodLabel() {
        const d = this.state.data;
        if (!d) {
            return "";
        }
        return `${this.fmtDate(d.period.from)} – ${this.fmtDate(d.period.to)}`;
    }

    get prevLabel() {
        const d = this.state.data;
        return d ? `${_t("vs")} ${this.fmtDate(d.period.prev_from)} – ${this.fmtDate(d.period.prev_to)}` : "";
    }

    get agingTotal() {
        return (this.state.data ? this.state.data.aging : []).reduce((a, b) => a + b.amount, 0);
    }

    agingPct(amount) {
        const t = this.agingTotal;
        return t ? Math.max(0, Math.round((amount / t) * 1000) / 10) : 0;
    }

    agingColor(index) {
        return AGING_COLORS[index % AGING_COLORS.length];
    }

    get feeTotal() {
        return (this.state.data ? this.state.data.fees : []).reduce((a, b) => a + b.amount, 0);
    }

    get feeMax() {
        return (this.state.data ? this.state.data.fees : []).reduce((a, b) => Math.max(a, b.amount), 0) || 1;
    }

    feePct(amount) {
        const t = this.feeTotal;
        return t ? Math.round((amount / t) * 1000) / 10 : 0;
    }

    get gradeMax() {
        const rows = this.state.data ? this.state.data.by_grade : [];
        return rows.reduce((a, b) => Math.max(a, b.amount), 0) || 1;
    }

    get studentMax() {
        const s = this.state.data && this.state.data.students;
        return s ? s.grades.reduce((a, b) => Math.max(a, b.count), 0) || 1 : 1;
    }

    barPct(value, max) {
        return Math.max(1.5, Math.min(100, Math.round((value / (max || 1)) * 1000) / 10));
    }

    fmtDateTime(s) {
        return s ? DateTime.fromSQL(s).toFormat("dd LLL yyyy, HH:mm") : "";
    }

    sparkPath(values) {
        const v = (values || []).map((x) => Number(x || 0));
        if (v.length < 2) {
            return "";
        }
        const min = Math.min(...v);
        const max = Math.max(...v);
        const range = max - min || 1;
        const step = 100 / (v.length - 1);
        return v
            .map((x, i) => `${i ? "L" : "M"}${(i * step).toFixed(2)},${(22 - ((x - min) / range) * 20).toFixed(2)}`)
            .join(" ");
    }

    get performanceKpis() {
        const d = this.state.data;
        const k = d.kpis;
        const t = d.trend;
        const net = t.revenue.map((r, i) => r - t.expense[i]);
        return [
            { key: "rev", label: _t("Revenue"), value: this.fmt(k.revenue.value, 0), delta: k.revenue.delta,
              sub: `${_t("prev")} ${this.fmtShort(k.revenue.prev)}`, spark: t.revenue, color: COLORS.revenue, click: "revenue",
              hint: _t("Income accounts, posted entries, excluding VAT") },
            { key: "exp", label: _t("Expenses"), value: this.fmt(k.expense.value, 0), delta: k.expense.delta, inverse: true,
              sub: `${_t("prev")} ${this.fmtShort(k.expense.prev)}`, spark: t.expense, color: COLORS.expense, click: "expense",
              hint: _t("Expense accounts, posted entries") },
            { key: "net", label: _t("Net profit"), value: this.fmt(k.net_profit.value, 0), delta: k.net_profit.delta,
              tone: k.net_profit.value < 0 ? "bad" : "",
              sub: k.net_profit.margin !== null ? `${_t("margin")} ${k.net_profit.margin}%` : "", spark: net, color: "#191919",
              hint: _t("Revenue minus expenses") },
            { key: "col", label: _t("Collections"), value: this.fmt(k.collections.value, 0), delta: k.collections.delta,
              sub: `${_t("prev")} ${this.fmtShort(k.collections.prev)}`, spark: t.collections, color: COLORS.collections,
              click: "collections", hint: _t("Posted customer receipts") },
        ];
    }

    get positionKpis() {
        const k = this.state.data.kpis;
        return [
            { key: "rec", label: _t("Outstanding fees"), value: this.fmt(k.receivable.value, 0), click: "receivable",
              sub: k.receivable.credits ? `${_t("net of credits")} ${this.fmtShort(k.receivable.net)}` : _t("open invoices"),
              hint: _t("Open customer invoice balances, before unapplied credits") },
            { key: "ovd", label: _t("Overdue"), value: this.fmt(k.overdue.value, 0), click: "overdue",
              tone: k.overdue.value > 0 ? "bad" : "",
              sub: k.overdue.share !== null ? `${k.overdue.share}% ${_t("of outstanding")} · ${k.overdue.customers} ${_t("customers")}` : "",
              hint: _t("Open balances past their due date") },
            { key: "rate", label: _t("Collection rate"),
              value: k.collection_rate.value !== null ? `${k.collection_rate.value}%` : "–",
              delta: k.collection_rate.delta, unit: _t(" pts"), click: "invoiced",
              sub: `${_t("of")} ${this.fmtShort(k.invoiced.value)} ${_t("invoiced")} (${k.invoiced.count})`,
              hint: _t("Collections ÷ invoiced amount (incl. VAT) in the period") },
            { key: "cash", label: _t("Bank & cash"), value: this.fmt(k.cash.value, 0), click: "cash",
              sub: `${_t("at")} ${this.fmtDate(this.state.data.period.to)}`, hint: _t("Balance of bank and cash accounts") },
        ];
    }

    // ------------------------------------------------------------------
    // navigation
    // ------------------------------------------------------------------
    open(action) {
        if (!action) {
            return;
        }
        this.actionService.doAction({
            type: "ir.actions.act_window",
            name: action.name,
            res_model: action.res_model,
            domain: action.domain,
            views: action.views,
            context: action.context || {},
            target: "current",
        });
    }

    openKpi(key) {
        this.open(this.state.data && this.state.data.actions[key]);
    }

    // ------------------------------------------------------------------
    // charts
    // ------------------------------------------------------------------
    destroyCharts() {
        for (const c of this.charts) {
            c.destroy();
        }
        this.charts = [];
    }

    renderCharts() {
        this.destroyCharts();
        const d = this.state.data;
        if (!d || !window.Chart || !this.trendRef.el) {
            return;
        }
        const ink2 = "#666666";
        this.charts.push(
            new window.Chart(this.trendRef.el, {
                type: "bar",
                data: {
                    labels: d.trend.labels.map((l) => l.replace(/ (\d{2})(\d{2})$/, " $2")),
                    datasets: [
                        { label: _t("Revenue"), data: d.trend.revenue, backgroundColor: COLORS.revenue,
                          borderRadius: { topLeft: 4, topRight: 4 }, borderSkipped: "bottom",
                          maxBarThickness: 18, categoryPercentage: 0.7, barPercentage: 0.9, order: 2 },
                        { label: _t("Collections"), data: d.trend.collections, backgroundColor: COLORS.collections,
                          borderRadius: { topLeft: 4, topRight: 4 }, borderSkipped: "bottom",
                          maxBarThickness: 18, categoryPercentage: 0.7, barPercentage: 0.9, order: 3 },
                        { label: _t("Expenses"), data: d.trend.expense, type: "line", borderColor: COLORS.expense,
                          backgroundColor: COLORS.expense, borderWidth: 2, tension: 0, pointRadius: 4,
                          pointBorderColor: "#fff", pointBorderWidth: 2, pointHoverRadius: 6, order: 1 },
                    ],
                },
                options: {
                    maintainAspectRatio: false,
                    interaction: { mode: "index", intersect: false },
                    plugins: {
                        legend: { display: false },
                        tooltip: {
                            backgroundColor: "#191919", padding: 10, boxPadding: 4, usePointStyle: true,
                            callbacks: {
                                label: (ctx) => ` ${ctx.dataset.label}: ${this.fmt(ctx.parsed.y, 0)}`,
                                footer: (items) => {
                                    const i = items[0].dataIndex;
                                    return `${_t("Net")}: ${this.fmt(d.trend.revenue[i] - d.trend.expense[i], 0)}`;
                                },
                            },
                        },
                    },
                    scales: {
                        x: { grid: { display: false }, border: { color: "#d9d9d9" }, ticks: { color: ink2 } },
                        y: { beginAtZero: true, border: { display: false }, grid: { color: "#efefef" },
                             ticks: { color: ink2, maxTicksLimit: 6, callback: (v) => this.fmtShort(v) } },
                    },
                    onClick: () => {},
                },
            })
        );
    }
}

registry.category("actions").add("msr_edupro_dashboard.dashboard", ManagementDashboard);
