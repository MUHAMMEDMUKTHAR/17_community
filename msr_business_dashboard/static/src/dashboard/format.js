/** @odoo-module **/

/** Number formats of the dashboard. Rupees use lakh grouping, whatever the language setting. */
export class DashboardFormat {
    constructor(currency) {
        this.currency = currency;
        this.locale = currency.indian ? "en-IN" : "en-US";
    }

    number(value, digits = 0) {
        const text = new Intl.NumberFormat(this.locale, {
            minimumFractionDigits: 0,
            maximumFractionDigits: digits,
        }).format(value || 0);
        return text === "-0" ? "0" : text;
    }

    _withSymbol(text, negative) {
        const { symbol, position } = this.currency;
        const money = position === "after" ? `${text} ${symbol}` : `${symbol}${text}`;
        return negative ? `−${money}` : money;
    }

    /** Whole units: 1,73,500 */
    money(value) {
        const rounded = Math.round(value || 0);
        return this._withSymbol(this.number(Math.abs(rounded)), rounded < 0);
    }

    /** Short form for axes and chart labels: 1.7L, 2.4Cr, 12K */
    short(value) {
        const size = Math.abs(value || 0);
        const units = this.currency.indian
            ? [[1e7, "Cr"], [1e5, "L"], [1e3, "K"]]
            : [[1e9, "B"], [1e6, "M"], [1e3, "K"]];
        for (const [unit, name] of units) {
            if (size >= unit) {
                return this._withSymbol(this.number(size / unit, size / unit < 10 ? 1 : 0) + name, value < 0);
            }
        }
        return this._withSymbol(this.number(size), value < 0);
    }

    percent(value) {
        return `${this.number(value, Math.abs(value) < 10 ? 1 : 0)}%`;
    }
}
