## 17.0.1.0.0 - 2026-12-16
### Changed
- New "OXON" document layout: branded header and footer, full-page A4 background.
- Invoice, quotation/order and purchase order: the Taxes column is hidden when no line has a tax.
- Invoice: the HSN summary is hidden until GST is charged.
- Purchase order: the discount column is hidden when no line has a discount.
### Upgrade / data implications
- Installing sets the layout on the current company. Uninstalling restores Odoo's standard layout.
- No accounting, sales or stock records are changed.
