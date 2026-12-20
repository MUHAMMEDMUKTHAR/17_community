## 17.0.1.0.1 — 2026-12-20
Review fixes (found by testing as a consultant before go-live)
### Fixed
- A sales order line created with "Disc. Amount" alone (Excel import, API) kept the total before discount (4,700 instead of 4,600).
- A credit note copied the typed amount: returning 1 of 2 units gave back the whole discount (refund 2,250 instead of 2,300). Duplicates and credit notes now take the percentage.
- Quantity 0, a lower price or another product with a typed amount raised an error and could stop imports or invoicing; the line now keeps its percentage instead (the screen still warns).
- Lines of negative value (returns on an invoice): an amount can now be entered, with either sign.
### Changed
- "Total Discount" is now the first row of the totals (before Untaxed Amount, taxes and Total).
### Verification
- 23 module tests + 39 msr_invoice_delivery tests: 62 passed, on Odoo 17 CE with l10n_in and msr_oxon_report_layout.
- Probe of 12 business cases, browser run (order, invoice, wizard, posting), portal quotation/invoice pages and PDF with 18% IGST.

## 17.0.1.0.0 — 2026-12-20
### Added
- "Disc. Amount" beside "Disc.%" on sales order lines and customer invoice lines; either one fills in the other.
- The field entered last is kept when the quantity or the price changes (amount entered → % is worked out again; % entered → amount follows).
- Disc.% stored with 10 decimals (shown with 2) so an amount entered by hand gives exactly that amount and line total.
- "Discount" button on draft customer invoices and receipts: % on all lines, global %, or fixed amount (same discount product as sales orders).
- Printed quotation, order and invoice: "Disc. Amount" column and a "Total Discount" row above the total.
- Install turns on Sales > Settings > Discounts for all internal users.
### Accounting
- Net method, as standard Odoo: income is credited after discount, no separate discount account. Leave "Discount allocation" (account_discount_expense_allocation_id) empty.
- Invoices made from an order take the percentage, so a partial invoice gets its share of the discount.
### Verification
- 17 automated tests passed (Odoo 17 CE, with l10n_in, msr_invoice_delivery and msr_oxon_report_layout installed).
- Browser check: order and invoice entry, wizard, posting, journal entry and printed PDFs.
