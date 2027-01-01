import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Component, onWillStart, proxy, useProps } from "@odoo/owl";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";

export class PartnerTradeDashboard extends Component {
    static template = "partner_trade_online.Dashboard";

    props = useProps(standardActionServiceProps);

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.periods = [
            { key: "all", label: _t("All time") },
            { key: "year", label: _t("This year") },
            { key: "month", label: _t("This month") },
            { key: "last_month", label: _t("Last month") },
        ];
        this.state = proxy({ period: "all", data: null, loading: false });
        onWillStart(() => this.load());
    }

    async load(period = this.state.period) {
        this.state.loading = true;
        try {
            const data = await this.orm.call(
                "ir.actions.server", "run", [[this.props.action.params.data_action_id]],
                { context: { period } }
            );
            Object.assign(this.state, { data, period });
        } finally {
            this.state.loading = false;
        }
    }

    // ---------------------------------------------------------------- values

    get owed() {
        return this.sum(this.state.data.partners, "balance");
    }
    get invested() {
        return this.sum(this.state.data.partners, "invested");
    }
    get investorCount() {
        return this.state.data.partners.filter((partner) => partner.invested > 0).length;
    }
    get loanTotal() {
        return this.sum(this.state.data.loans, "balance_aed");
    }
    get toConvertTotal() {
        return this.sum(this.state.data.to_convert, "balance");
    }
    get overdueCount() {
        return this.state.data.loans.filter((loan) => loan.overdue).length;
    }
    get hasProfitMonths() {
        return this.state.data.months.some((month) => month.count);
    }
    sum(rows, key) {
        return rows.reduce((total, row) => total + row[key], 0);
    }

    /** Dirhams in thousands, rupees in lakhs: 93,570 and 26,50,000. */
    money(value, currency = "AED", digits = 0) {
        const text = new Intl.NumberFormat(currency === "INR" ? "en-IN" : "en-US", {
            minimumFractionDigits: digits,
            maximumFractionDigits: digits,
        }).format(Math.abs(value));
        const sign = Number(Math.abs(value).toFixed(digits)) && value < 0 ? "−" : "";
        return currency === "INR" ? `${sign}₹${text}` : `${sign}AED ${text}`;
    }
    percent(value) {
        return `${Number(value.toFixed(2))}%`;
    }
    convertedWidth(trade) {
        return Math.min(100, Math.max(0, (trade.converted / trade.net_sale) * 100));
    }
    takenWidth(partner) {
        if (partner.profit <= 0) {
            return partner.taken > 0 ? 100 : 0;
        }
        return Math.min(100, (partner.taken / partner.profit) * 100);
    }

    // ----------------------------------------------------------------- chart

    get chart() {
        const values = this.state.data.months.map((month) => month.profit);
        const top = Math.max(0, ...values);
        const bottom = Math.min(0, ...values);
        const range = top - bottom || 1;
        return {
            baseline: (top / range) * 100,
            bars: this.state.data.months.map((month) => {
                const height = (Math.abs(month.profit) / range) * 100;
                return {
                    ...month,
                    loss: month.profit < 0,
                    style:
                        month.profit < 0
                            ? `top:${(top / range) * 100}%;height:${height}%`
                            : `bottom:${100 - (top / range) * 100}%;height:${height}%`,
                    labelStyle:
                        month.profit < 0
                            ? `top:calc(${(top / range) * 100 + height}% + 2px)`
                            : `bottom:calc(${100 - (top / range) * 100 + height}% + 2px)`,
                    short: new Intl.NumberFormat("en-US", {
                        notation: "compact",
                        maximumFractionDigits: 1,
                    })
                        .format(month.profit)
                        .replace("-", "−"),
                };
            }),
        };
    }

    // ------------------------------------------------------------ navigation

    open(xmlid, context = {}) {
        this.action.doAction(`partner_trade_online.${xmlid}`, { additionalContext: context });
    }
    openRecord(model, id) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: model,
            res_id: id,
            views: [[false, "form"]],
        });
    }
    newTrade() {
        this.action.doAction({
            type: "ir.actions.act_window",
            name: _t("New Trade"),
            res_model: "x_trade_deal",
            views: [[false, "form"]],
        });
    }
    popup(name, model) {
        this.action.doAction(
            {
                type: "ir.actions.act_window",
                name,
                res_model: model,
                views: [[false, "form"]],
                target: "new",
            },
            { onClose: () => this.load() }
        );
    }
    withdraw() {
        this.popup(_t("Withdraw Profit"), "x_trade_payout");
    }
    newLoan() {
        this.popup(_t("Record Loan"), "x_trade_loan");
    }
}

registry.category("actions").add("partner_trade_online.dashboard", PartnerTradeDashboard);
