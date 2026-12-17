## 17.0.1.1.0 - 2026-12-17
### Changed
- The Delivery button also appears on invoices and credit notes that come from a sales order.
### Verification
- 39 module tests, and the sale_stock and stock_account tests of Odoo 17.0.
### Upgrade / data implications
- Upgrade the module. No data migration.

## 17.0.1.0.0 - 2026-12-17
### Added
- Delivery order on confirmation of an invoice without a sales order.
- Return receipt on confirmation of its credit note, limited to what was delivered.
- "Update Stock" option on the document; settings under Accounting > Configuration > Settings > Customer Invoices.
- Optional automatic validation, skipped for missing stock, lot/serial numbers and multi-step deliveries.
- Lot/serial numbers of direct invoices on the printed invoice (needs the standard Inventory setting).
### Behaviour
- Any invoice linked to a sales order is left to that order.
- Reset to draft cancels the waiting delivery; confirming again only moves the difference.
- An invoice whose goods left cannot be cancelled or deleted before the goods are returned.
### Verification
- 34 module tests, and the sale_stock and stock_account tests of Odoo 17.0.
### Upgrade / data implications
- No stock or accounting record is created by the installation. Invoices confirmed before it are unticked.
- A code revert or an uninstallation keeps the transfers that were created.
