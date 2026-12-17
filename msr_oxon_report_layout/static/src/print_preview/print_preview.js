/** @odoo-module **/

import { Component, onMounted, onWillUnmount, useRef, useState } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { isMobileOS } from "@web/core/browser/feature_detection";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";

/** The viewer of the browser needs a moment after loading before it can print. */
const PRINT_DELAY = 600;

export class PrintPreview extends Component {
    static template = "msr_oxon_report_layout.PrintPreview";
    static components = { Dialog };
    static props = { url: String, name: String, close: Function };

    setup() {
        this.frame = useRef("frame");
        this.state = useState({ source: "", error: "" });
        this.closed = false;
        onMounted(() => this.load());
        onWillUnmount(() => {
            this.closed = true;
            browser.clearTimeout(this.timer);
            if (this.state.source) {
                URL.revokeObjectURL(this.state.source);
            }
        });
    }

    async load() {
        this.state.error = "";
        try {
            const response = await browser.fetch(this.props.url);
            const type = response.headers.get("Content-Type") || "";
            if (!response.ok || !type.includes("application/pdf")) {
                throw new Error(`No PDF: ${response.status}`);
            }
            const file = await response.blob();
            if (!this.closed) {
                this.state.source = URL.createObjectURL(file);
            }
        } catch (error) {
            console.warn("The document could not be loaded for printing", error);
            if (!this.closed) {
                this.state.error = _t("The document could not be made. Check the connection and try again.");
            }
        }
    }

    onFrameLoad() {
        if (this.state.source) {
            this.timer = browser.setTimeout(() => this.print(), PRINT_DELAY);
        }
    }

    print() {
        const view = this.frame.el && this.frame.el.contentWindow;
        if (view) {
            view.focus();
            view.print();
        }
    }
}

registry.category("actions").add("msr_oxon_print_preview", (env, action) => {
    const { url, name } = action.params;
    if (isMobileOS()) {
        // Phones cannot show a PDF inside a page: open it in their own viewer
        browser.open(url, "_blank");
        return;
    }
    env.services.dialog.add(PrintPreview, { url, name });
});
