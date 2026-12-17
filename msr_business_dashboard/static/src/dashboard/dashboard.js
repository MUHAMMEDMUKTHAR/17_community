/** @odoo-module **/

import { Component, markRaw, onWillStart, useEffect, useRef, useState } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { loadBundle } from "@web/core/assets";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";
import { DashboardChart } from "./dashboard_chart";
import { DashboardFormat } from "./format";

const STORAGE_KEY = "msr_business_dashboard.filters";
const COLORS = {
    main: "#2456c9",
    other: "#b9c3d6",
    accent: "#eb9a00",
    grid: "#e8ecf3",
    text: "#5b6679",
    ink: "#14213d",
    parts: ["#2456c9", "#eb9a00", "#12a594", "#c2417c", "#6e56cf"],
    rest: "#b9c3d6",
};
const FONT = { size: 12 };

export class BusinessDashboard extends Component {
    static template = "msr_business_dashboard.Dashboard";
    static components = { DashboardChart };
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.periods = [
            ["today", _t("Today")],
            ["yesterday", _t("Yesterday")],
            ["this_week", _t("This week")],
            ["this_month", _t("This month")],
            ["last_month", _t("Last month")],
            ["last_3_months", _t("Last 3 months")],
            ["last_6_months", _t("Last 6 months")],
            ["last_year", _t("Last 1 year")],
            ["custom", _t("Custom")],
        ];
        this.paymentGroups = [
            ["received", _t("Received from customers")],
            ["paid", _t("Paid to suppliers")],
        ];
        this.openGroups = [
            ["receivable", _t("To receive from customers")],
            ["payable", _t("To pay to suppliers")],
        ];
        this.ageNames = {
            not_due: _t("Not due yet"),
            days_30: _t("1–30 days late"),
            days_60: _t("31–60 days late"),
            days_90: _t("61–90 days late"),
            older: _t("Over 90 days late"),
        };
        this.state = useState({
            period: "this_month",
            compare: "previous",
            from: "",
            to: "",
            loading: true,
            error: "",
            data: null,
            productKey: "amount",
            trendTable: false,
            profitTable: false,
            charts: {},
            ...this.readFilters(),
        });
        this.request = 0;
        this.periodBar = useRef("periods");
        useEffect(
            () => {
                // On a phone the row of periods scrolls sideways: keep the chosen one in view
                const bar = this.periodBar.el;
                const button = bar && bar.querySelector(".active");
                if (button) {
                    bar.scrollLeft = button.offsetLeft - bar.offsetLeft - (bar.clientWidth - button.offsetWidth) / 2;
                }
            },
            () => [this.state.period]
        );
        onWillStart(async () => {
            await loadBundle("web.chartjs_lib");
            FONT.family = window.getComputedStyle(document.body).fontFamily;
            await this.load();
        });
    }

    // ---------------------------------------------------------------- filters

    readFilters() {
        try {
            const saved = JSON.parse(browser.localStorage.getItem(STORAGE_KEY)) || {};
            const known = ["today", "yesterday", "this_week", "this_month", "last_month",
                "last_3_months", "last_6_months", "last_year", "custom"];
            if (!known.includes(saved.period) || !["previous", "last_year", "none"].includes(saved.compare)) {
                return {};
            }
            if (saved.period === "custom" && !(saved.from && saved.to)) {
                return {};
            }
            return { period: saved.period, compare: saved.compare, from: saved.from || "", to: saved.to || "" };
        } catch {
            return {};
        }
    }

    saveFilters() {
        const { period, compare, from, to } = this.state;
        try {
            browser.localStorage.setItem(STORAGE_KEY, JSON.stringify({ period, compare, from, to }));
        } catch {
            // Private windows can refuse storage; the dashboard works without it
        }
    }

    setPeriod(period) {
        if (period === "custom" && this.state.period !== "custom") {
            // Start from the dates on screen
            this.state.from = this.state.data ? this.state.data.period.from : "";
            this.state.to = this.state.data ? this.state.data.period.to : "";
            this.state.period = period;
            return;
        }
        this.state.period = period;
        if (period !== "custom") {
            this.load();
        }
    }

    onCompareChange(ev) {
        this.state.compare = ev.target.value;
        if (!this.customProblem) {
            this.load();
        }
    }

    get customProblem() {
        const { period, from, to } = this.state;
        if (period !== "custom") {
            return "";
        }
        if (!from || !to) {
            return _t("Choose both dates.");
        }
        return from > to ? _t("The first day must be before the last day.") : "";
    }

    applyCustom() {
        if (!this.customProblem) {
            this.load();
        }
    }

    async load() {
        const request = ++this.request;
        const { period, compare, from, to } = this.state;
        this.state.loading = true;
        this.state.error = "";
        try {
            const data = await this.orm.silent.call("msr.business.dashboard", "get_data", [
                period, compare, from || false, to || false,
            ]);
            if (request !== this.request) {
                return; // a newer choice is on its way
            }
            this.format = new DashboardFormat(data.currency);
            this.state.data = data;
            this.state.charts = this.makeCharts(data);
            this.saveFilters();
        } catch (error) {
            if (request !== this.request) {
                return;
            }
            this.state.error = (error.data && error.data.message) || _t("The figures could not be loaded.");
        } finally {
            if (request === this.request) {
                this.state.loading = false;
            }
        }
    }

    // ---------------------------------------------------------------- figures

    get data() {
        return this.state.data;
    }

    get sales() {
        return this.data.sales;
    }

    get books() {
        return this.data.accounting;
    }

    money(value) {
        return this.format.money(value);
    }

    /** Change against the comparison period, or null without one. */
    change(value, other, upIsGood = true) {
        if (other === undefined || other === null || other === false) {
            return null;
        }
        if (!other) {
            return value ? { icon: "fa-circle", tone: "flat", text: _t("Nothing to compare with") } : null;
        }
        const percent = ((value - other) / Math.abs(other)) * 100;
        if (Math.abs(percent) < 0.05) {
            return { icon: "fa-minus", tone: "flat", text: _t("No change") };
        }
        const up = percent > 0;
        return {
            icon: up ? "fa-arrow-up" : "fa-arrow-down",
            tone: up === upIsGood ? "good" : "bad",
            text: this.format.percent(Math.abs(percent)),
        };
    }

    get saleTiles() {
        const { totals, other } = this.sales;
        const tiles = [];
        const was = (key, text) => (other ? _t("was %s", text(other[key])) : "");
        if (this.data.access.profit) {
            tiles.push({
                key: "profit", icon: "fa-line-chart", label: _t("Gross profit"),
                value: this.money(totals.profit),
                note: _t("%s of sales", this.format.percent(totals.margin)),
                change: this.change(totals.profit, other && other.profit),
                was: was("profit", (value) => this.money(value)),
                title: _t("Sales less the cost of the goods sold"),
            });
        }
        tiles.push(
            {
                key: "bills", icon: "fa-file-text-o", label: _t("Bills"),
                value: this.format.number(totals.bills),
                change: this.change(totals.bills, other && other.bills),
                was: was("bills", (value) => this.format.number(value)),
            },
            {
                key: "average", icon: "fa-shopping-basket", label: _t("Average bill"),
                value: this.money(totals.average),
                change: this.change(totals.average, other && other.average),
                was: was("average", (value) => this.money(value)),
            },
            {
                key: "units", icon: "fa-cubes", label: _t("Units sold"),
                value: this.format.number(totals.units, 2),
                change: this.change(totals.units, other && other.units),
                was: was("units", (value) => this.format.number(value, 2)),
            }
        );
        return tiles;
    }

    get bookTiles() {
        const { totals, other, money, receivable, payable } = this.books;
        const was = (key) => (other ? _t("was %s", this.money(other[key])) : "");
        return [
            {
                key: "income", label: _t("Income"), value: this.money(totals.income),
                change: this.change(totals.income, other && other.income), was: was("income"),
            },
            {
                key: "expense", label: _t("Expenses"), value: this.money(totals.expense),
                change: this.change(totals.expense, other && other.expense, false), was: was("expense"),
                title: _t("Cost of the goods sold and all other expenses"),
            },
            {
                key: "profit", label: _t("Net profit"), value: this.money(totals.profit), negative: totals.profit < 0,
                change: this.change(totals.profit, other && other.profit), was: was("profit"),
            },
            { key: "money", label: _t("Cash and bank"), value: this.money(money.total), today: true, negative: money.total < 0 },
            {
                key: "receivable", label: _t("To receive"), value: this.money(receivable.total), today: true,
                late: receivable.overdue > 0.5 ? _t("%s late", this.money(receivable.overdue)) : "",
            },
            {
                key: "payable", label: _t("To pay"), value: this.money(payable.total), today: true,
                late: payable.overdue > 0.5 ? _t("%s late", this.money(payable.overdue)) : "",
            },
        ];
    }

    get products() {
        return this.sales.products[this.state.productKey] || [];
    }

    productValue(row, key = this.state.productKey) {
        return key === "quantity" ? `${this.format.number(row.quantity, 2)} ${row.uom}` : this.money(row[key]);
    }

    /** Width of a bar in a list, against the first row. */
    barWidth(row, rows, key = "amount") {
        const largest = Math.max(...rows.map((item) => Math.abs(item[key])), 0);
        return largest ? Math.max((Math.abs(row[key]) / largest) * 100, 1.5) : 0;
    }

    get trendTitle() {
        const { trend } = this.sales;
        if (trend.week_context) {
            return _t("Sales, 7 days up to this day");
        }
        return { day: _t("Sales per day"), week: _t("Sales per week"), month: _t("Sales per month") }[trend.size];
    }

    /** False when there is nothing to draw, in this period or in the compared one. */
    hasBars(trend) {
        return trend.series.concat(trend.other_series).some((values) => values.some((value) => value));
    }

    partColor(index, row) {
        return row.others ? COLORS.rest : COLORS.parts[index % COLORS.parts.length];
    }

    initials(name) {
        return name.split(/\s+/).filter(Boolean).slice(0, 2).map((word) => [...word][0]).join("").toUpperCase();
    }

    /** Points of the small line in the first card. */
    get sparkline() {
        const values = this.sales.trend.series[0];
        const top = Math.max(...values, 0);
        const low = Math.min(...values, 0);
        if (values.length < 2 || top === low) {
            return "";
        }
        return values
            .map((value, index) => {
                const x = (index / (values.length - 1)) * 200;
                const y = 44 - ((value - low) / (top - low)) * 40;
                return `${x.toFixed(1)},${y.toFixed(1)}`;
            })
            .join(" ");
    }

    // ---------------------------------------------------------------- charts

    makeCharts(data) {
        const charts = {
            // Chart.js changes its configuration while drawing: keep it out of OWL's reactivity
            trend: markRaw(this.trendConfig(data.sales.trend)),
            categories: markRaw(this.partsConfig(data.sales.categories, "category", data.period)),
        };
        if (data.accounting) {
            charts.profit = markRaw(this.profitConfig(data.accounting.trend));
        }
        return charts;
    }

    baseOptions(ranges, onClick) {
        return {
            responsive: true,
            maintainAspectRatio: false,
            animation: { duration: 350 },
            interaction: { mode: "index", intersect: false },
            onClick: (ev, elements) => {
                const range = elements.length && ranges[elements[0].index];
                if (range) {
                    onClick(range);
                }
            },
            onHover: (ev, elements) => {
                ev.native.target.style.cursor = elements.length ? "pointer" : "default";
            },
            scales: {
                x: {
                    grid: { display: false },
                    border: { color: COLORS.grid },
                    ticks: { color: COLORS.text, font: FONT, maxRotation: 0, autoSkipPadding: 14 },
                },
                y: {
                    beginAtZero: true,
                    grid: { color: COLORS.grid },
                    border: { display: false },
                    ticks: { color: COLORS.text, font: FONT, maxTicksLimit: 6, callback: (value) => this.format.short(value) },
                },
            },
        };
    }

    tooltip(callbacks) {
        return {
            backgroundColor: COLORS.ink,
            padding: 10,
            cornerRadius: 6,
            boxPadding: 5,
            titleFont: { ...FONT, weight: "600" },
            bodyFont: FONT,
            callbacks,
        };
    }

    barSet(label, values, color) {
        return {
            label, data: values, backgroundColor: color, hoverBackgroundColor: color,
            maxBarThickness: 24, borderRadius: 4, borderSkipped: "start", categoryPercentage: 0.72, barPercentage: 0.92,
        };
    }

    trendConfig(trend) {
        const sets = [this.barSet(_t("This period"), trend.series[0], COLORS.main)];
        if (trend.other_series.length) {
            sets.unshift(this.barSet(_t("Compared with"), trend.other_series[0], COLORS.other));
        }
        const options = this.baseOptions(trend.ranges, (range) => this.open("sales", false, range));
        options.plugins = {
            legend: { display: false },
            tooltip: this.tooltip({
                title: (items) => (trend.ranges[items[0].dataIndex] || trend.other_ranges[items[0].dataIndex]).label,
                label: (item) => {
                    const old = sets.length === 2 && item.datasetIndex === 0;
                    if (!old && !trend.ranges[item.dataIndex]) {
                        return null; // the compared month is longer
                    }
                    const range = old ? trend.other_ranges[item.dataIndex] : false;
                    return ` ${range ? range.label : _t("Sales")}: ${this.money(item.raw)}`;
                },
            }),
        };
        return { type: "bar", data: { labels: trend.labels, datasets: sets }, options };
    }

    profitConfig(trend) {
        const options = this.baseOptions(trend.ranges, (range) => this.open("result", false, range));
        options.plugins = {
            legend: { display: false },
            tooltip: this.tooltip({
                title: (items) => trend.ranges[items[0].dataIndex].label,
                label: (item) => ` ${item.dataset.label}: ${this.money(item.raw)}`,
                afterBody: (items) => {
                    const index = items[0].dataIndex;
                    return _t("Net: %s", this.money(trend.series[0][index] - trend.series[1][index]));
                },
            }),
        };
        return {
            type: "bar",
            data: {
                labels: trend.labels,
                datasets: [
                    this.barSet(_t("Income"), trend.series[0], COLORS.main),
                    this.barSet(_t("Expenses"), trend.series[1], COLORS.accent),
                ],
            },
            options,
        };
    }

    partsConfig(rows, kind, period) {
        const positive = rows.filter((row) => row.amount > 0);
        return {
            type: "doughnut",
            data: {
                labels: positive.map((row) => row.name),
                datasets: [{
                    data: positive.map((row) => row.amount),
                    backgroundColor: positive.map((row) => this.partColor(rows.indexOf(row), row)),
                    borderWidth: 2,
                    borderColor: "#ffffff",
                    hoverOffset: 4,
                }],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: "70%",
                animation: { duration: 350 },
                onClick: (ev, elements) => {
                    const row = elements.length && positive[elements[0].index];
                    if (row && !row.others) {
                        this.open(kind, row.id, period);
                    }
                },
                plugins: {
                    legend: { display: false },
                    tooltip: this.tooltip({ label: (item) => ` ${this.money(item.raw)}` }),
                },
            },
        };
    }

    // ---------------------------------------------------------------- records

    async open(kind, id = false, dates = this.data.period) {
        const action = await this.orm.call("msr.business.dashboard", "open_records", [
            kind, dates ? dates.from : false, dates ? dates.to : false, id,
        ]);
        return this.action.doAction(action);
    }

    openTile(key) {
        const today = ["money", "receivable", "payable"].includes(key);
        return this.open(key === "profit" ? "result" : key, false, today ? false : this.data.period);
    }
}

registry.category("actions").add("msr_business_dashboard", BusinessDashboard);
