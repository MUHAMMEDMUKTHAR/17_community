## 17.0.1.6.0 - 2026-12-18
### Changed
- Header: logo in the middle, with the address, phone, mobile and email under it. The accent
  piece of the header rule moved to the middle with it.
- Document title (Invoice, Sales Order...) half its former size; the number under it smaller too.
### Upgrade
Upgrade the module. No data migration.

## 17.0.1.5.0 - 2026-12-17
### Added
- Confirmed customer invoices and credit notes: "Print Invoice" and "Print Credit Note".
- Deliveries that are ready or done: "Print Delivery Note".
### Affected behaviour
- On deliveries the two "Print" buttons of Odoo are hidden. The picking list is still in the menu
  of the form. Receipts and internal transfers are unchanged.
### Upgrade
Upgrade the module. No data migration.

## 17.0.1.4.0 - 2026-12-17
### Changed
- "Print Quotation" and "Print Order" show the document on screen and open the print window,
  instead of downloading a file. On a phone the document opens in a new tab.
### Upgrade
Upgrade the module. No data migration.

## 17.0.1.3.0 - 2026-12-17
### Added
- Sales order form: "Print Quotation" button while it is a quotation, "Print Order" once confirmed.
### Upgrade
Upgrade the module. No data migration.

## 17.0.1.2.1 - 2026-12-17
### Fixed
- The logo was missing on documents after upgrading from 17.0.1.0.0: the print logo of existing
  companies is now made during the upgrade and the installation.
- Titles and totals print in bold on servers where the Montserrat font is not installed.
### Upgrade
Upgrade the module. A migration script fills "Logo for Documents" where it is empty.

## 17.0.1.2.0 - 2026-12-17
### Changed
- Pale watermark of the OXON mark, sun arcs in the corner, and header and footer rules with the
  slanted cut of the logo (vector PDF background, drawn under every page).
- Larger title, framed dates, tinted table heading and highlighted total.
- Invoice: serial number column; "PAID" mark once the invoice is fully paid; the payment
  reference is not repeated when it equals the invoice number.
- Footer: thank-you line on quotations, sales orders and invoices.
### Upgrade
Upgrade the module. No data migration.

## 17.0.1.1.0 - 2026-12-17
### Changed
- New simple design: white paper, thin rules, no filled areas and no page background, to save ink.
- A company logo on a dark block is turned into a version for white paper. The result is the
  "Logo for Documents" field on the company form, where another logo can be uploaded.
### Upgrade
Upgrade the module. No data migration.

## 17.0.1.0.0 - 2026-12-16
### Changed
- New "OXON" document layout: branded header and footer, full-page A4 background.
- Invoice, quotation/order and purchase order: the Taxes column is hidden when no line has a tax.
- Invoice: the HSN summary is hidden until GST is charged.
- Purchase order: the discount column is hidden when no line has a discount.
### Upgrade / data implications
- Installing sets the layout on the current company. Uninstalling restores Odoo's standard layout.
- No accounting, sales or stock records are changed.
