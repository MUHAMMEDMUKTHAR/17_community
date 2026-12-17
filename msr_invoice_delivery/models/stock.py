from odoo import api, fields, models


class ProcurementGroup(models.Model):
    _inherit = 'procurement.group'

    msr_invoice_id = fields.Many2one('account.move', string='Direct Invoice', index='btree_not_null')


class StockRule(models.Model):
    _inherit = 'stock.rule'

    def _get_custom_move_fields(self):
        return super()._get_custom_move_fields() + ['msr_invoice_id']


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    msr_invoice_id = fields.Many2one(
        'account.move', string='Direct Invoice', compute='_compute_msr_invoice_id',
        store=True, index='btree_not_null',
        help='Invoice or credit note, without a sales order, that created this transfer.')

    @api.depends('move_ids.msr_invoice_id', 'move_ids.group_id.msr_invoice_id')
    def _compute_msr_invoice_id(self):
        for picking in self:
            picking.msr_invoice_id = (
                picking.move_ids.msr_invoice_id[:1]
                or picking.move_ids.group_id.msr_invoice_id[:1]
            )

    def _msr_auto_validate(self):
        """Validate the transfers that need no decision from a user. The others stay ready:
        missing stock, lot or serial numbers to choose, several delivery steps."""
        for picking in self:
            moves = picking.move_ids.filtered(lambda m: m.state not in ('done', 'cancel'))
            if (
                not moves
                or picking.state != 'assigned'
                or any(move.state != 'assigned' for move in moves)
                or any(move.has_tracking != 'none' for move in moves)
                or not all(move._msr_customer_direction() for move in moves)
            ):
                continue
            moves.picked = True
            picking.with_context(skip_sms=True, skip_backorder=True).button_validate()


class StockMove(models.Model):
    _inherit = 'stock.move'

    # Copied on purpose: a return made from the delivery stays linked to the invoice.
    msr_invoice_id = fields.Many2one('account.move', string='Direct Invoice', index='btree_not_null')
    msr_auto_return = fields.Boolean(
        string='Return Created by the Invoice', copy=False,
        help='Technical field: tells returns made by the invoice from returns made by a user.')

    @api.model
    def _prepare_merge_moves_distinct_fields(self):
        return super()._prepare_merge_moves_distinct_fields() + ['msr_invoice_id']

    def _get_related_invoices(self):
        return super()._get_related_invoices() | self.sudo().msr_invoice_id.filtered(
            lambda move: move.state == 'posted')

    def _get_source_document(self):
        return super()._get_source_document() or self.sudo().msr_invoice_id

    def _msr_quantity(self):
        """Moved (done) or planned quantity, in the unit of measure of the product."""
        self.ensure_one()
        quantity = self.quantity if self.state == 'done' else self.product_uom_qty
        return self.product_uom._compute_quantity(
            quantity, self.product_id.uom_id, rounding_method='HALF-UP')

    def _msr_customer_direction(self):
        """1 when the goods go to the customer, -1 when they come back, 0 for internal steps."""
        self.ensure_one()
        to_customer = self.location_dest_id.usage == 'customer'
        from_customer = self.location_id.usage == 'customer'
        return int(to_customer) - int(from_customer)
