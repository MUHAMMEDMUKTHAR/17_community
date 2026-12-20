/** @odoo-module **/

import { Component, onWillStart, onWillUnmount, useEffect, useRef, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { loadBundle } from "@web/core/assets";
import { _t } from "@web/core/l10n/translation";

const { DateTime } = luxon;

const PALETTE = {
    navy: "#1f3b63",
    blue: "#2f6fb5",
    teal: "#1aa39a",
    green: "#2e9e5b",
    amber: "#e3a21a",
    orange: "#e5733a",
    red: "#d14545",
    grey: "#9aa5b1",
};
const FEE_COLORS = ["#2f6fb5", "#1aa39a", "#e3a21a", "#7b61c4", "#e5733a", "#2e9e5b", "#d14545", "#4fa3d1", "#9aa5b1"];
const AGING_COLORS = ["#2e9e5b", "#e3a21a", "#e5733a", "#d1593a", "#b02e2e"];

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
        this.agingRef = useRef("agingChart");
        this.feeRef = useRef("feeChart");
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

    feeColor(index) {
        return FEE_COLORS[index % FEE_COLORS.length];
    }

    get gradeMax() {
        const rows = this.state.data ? this.state.data.by_grade : [];
        return rows.reduce((a, b) => Math.max(a, b.amount), 0) || 1;
    }

    gradePct(amount) {
        return Math.max(2, Math.round((amount / this.gradeMax) * 1000) / 10);
    }

    studentPct(count) {
        return Math.round((count / this.studentMax) * 1000) / 10;
    }

    get studentMax() {
        const s = this.state.data && this.state.data.students;
        return s ? s.grades.reduce((a, b) => Math.max(a, b.count), 0) || 1 : 1;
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
        if (!d || !window.Chart) {
            return;
        }
        const money = (v) => this.fmtShort(v);
        const tooltipMoney = (ctx) => `${ctx.dataset.label || ctx.label}: ${this.fmt(ctx.parsed.y !== undefined ? ctx.parsed.y : ctx.parsed)}`;

        if (this.trendRef.el) {
            this.charts.push(
                new window.Chart(this.trendRef.el, {
                    type: "bar",
                    data: {
                        labels: d.trend.labels,
                        datasets: [
                            { label: _t("Revenue"), data: d.trend.revenue, backgroundColor: PALETTE.blue, borderRadius: 4, order: 2 },
                            { label: _t("Collections"), data: d.trend.collections, backgroundColor: PALETTE.teal, borderRadius: 4, order: 3 },
                            {
                                label: _t("Expenses"),
                                data: d.trend.expense,
                                type: "line",
                                borderColor: PALETTE.orange,
                                backgroundColor: PALETTE.orange,
                                tension: 0.3,
                                pointRadius: 3,
                                order: 1,
                            },
                        ],
                    },
                    options: {
                        maintainAspectRatio: false,
                        interaction: { mode: "index", intersect: false },
                        plugins: {
                            legend: { position: "top", align: "end", labels: { boxWidth: 12, usePointStyle: true } },
                            tooltip: { callbacks: { label: tooltipMoney } },
                        },
                        scales: {
                            x: { grid: { display: false } },
                            y: { ticks: { callback: money }, grid: { color: "rgba(0,0,0,0.05)" } },
                        },
                    },
                })
            );
        }
        if (this.agingRef.el) {
            this.charts.push(
                new window.Chart(this.agingRef.el, {
                    type: "doughnut",
                    data: {
                        labels: d.aging.map((a) => a.label),
                        datasets: [{ data: d.aging.map((a) => a.amount), backgroundColor: AGING_COLORS, borderWidth: 2 }],
                    },
                    options: {
                        maintainAspectRatio: false,
                        cutout: "68%",
                        plugins: {
                            legend: { display: false },
                            tooltip: { callbacks: { label: (ctx) => `${ctx.label}: ${this.fmt(ctx.parsed)}` } },
                        },
                        onClick: (evt, els) => {
                            if (els.length) {
                                this.open(d.aging[els[0].index].action);
                            }
                        },
                    },
                })
            );
        }
        if (this.feeRef.el && d.fees.length) {
            this.charts.push(
                new window.Chart(this.feeRef.el, {
                    type: "doughnut",
                    data: {
                        labels: d.fees.map((f) => f.name),
                        datasets: [{ data: d.fees.map((f) => f.amount), backgroundColor: FEE_COLORS, borderWidth: 2 }],
                    },
                    options: {
                        maintainAspectRatio: false,
                        cutout: "62%",
                        plugins: {
                            legend: { display: false },
                            tooltip: { callbacks: { label: (ctx) => `${ctx.label}: ${this.fmt(ctx.parsed)}` } },
                        },
                    },
                })
            );
        }
    }
}

registry.category("actions").add("msr_edupro_dashboard.dashboard", ManagementDashboard);
