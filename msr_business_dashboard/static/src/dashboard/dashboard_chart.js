/** @odoo-module **/

import { Component, onWillUnmount, useEffect, useRef } from "@odoo/owl";

/** Draws a Chart.js chart and redraws it when its configuration changes. */
export class DashboardChart extends Component {
    static template = "msr_business_dashboard.DashboardChart";
    static props = {
        config: Object,
        label: String,
        height: { type: Number, optional: true },
    };

    setup() {
        this.canvas = useRef("canvas");
        useEffect(
            (config) => {
                this.destroy();
                // eslint-disable-next-line no-undef
                this.chart = new Chart(this.canvas.el, config);
            },
            () => [this.props.config]
        );
        onWillUnmount(() => this.destroy());
    }

    destroy() {
        if (this.chart) {
            this.chart.destroy();
            this.chart = null;
        }
    }
}
