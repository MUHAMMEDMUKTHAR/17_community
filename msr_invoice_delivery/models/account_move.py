from collections import defaultdict

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_compare, float_is_zero
from odoo.tools.misc import clean_context, formatLang


class AccountMove(models.Model):
    _inherit = 'account.move'

    msr_create_delivery = fields.Boolean(
        string='Update Stock', compute='_compute_msr_create_delivery',
        store=True, readonly=False, copy=True,
        help='Invoice: a delivery order is created when the invoice is confirmed.\n'
             'Credit note: the goods come back with a return receipt. '
             'Untick it when the credit note only corrects a price.')
    msr_warehouse_id = fields.Many2one(
        'stock.warehouse', string='Delivery Warehouse', compute='_compute_msr_warehouse_id',
        store=True, readonly=False, copy=True, check_company=True,
        domain="[('company_id', '=', company_id)]")
    msr_show_delivery_option = fields.Boolean(compute='_compute_msr_show_delivery_option')
    msr_stock_warning = fields.Text(compute='_compute_msr_stock_warning')
    msr_picking_ids = fields.One2many('stock.picking', 'msr_invoice_id', string='Transfers')
    msr_picking_count = fields.Integer(compute='_compute_msr_pickings', compute_sudo=True)
    msr_delivery_state = fields.Selection([
        ('pending', 'To Validate'),
        ('partial', 'Partially Done'),
        ('done', 'Done'),
    ], string='Transfer Status', compute='_compute_msr_pickings', compute_sudo=True)

    # -------------------------------------------------------------------------
    # COMPUTE METHODS
    # -------------------------------------------------------------------------

    @api.depends('move_type', 'company_id')
    def _compute_msr_create_delivery(self):
        for move in self:
            move.msr_create_delivery = (
                move.move_type in ('out_invoice', 'out_refund')
                and move.company_id.msr_invoice_delivery
            )

    @api.depends('move_type', 'company_id')
    def _compute_msr_warehouse_id(self):
        for move in self:
            if move.move_type not in ('out_invoice', 'out_refund') or not move.company_id:
                move.msr_warehouse_id = False
            elif move.msr_warehouse_id.company_id != move.company_id:
                move.msr_warehouse_id = self.env.user.with_company(
                    move.company_id.id)._get_default_warehouse_id()

    @api.depends('move_type', 'company_id', 'invoice_origin', 'reversed_entry_id',
                 'invoice_line_ids.product_id', 'invoice_line_ids.sale_line_ids')
    def _compute_msr_show_delivery_option(self):
        for move in self:
            move.msr_show_delivery_option = (
                move.company_id.msr_invoice_delivery
                and any(line.product_id.type in ('product', 'consu') for line in move._msr_product_lines())
                and move._msr_is_direct_sale()
            )

    @api.depends('state', 'move_type', 'company_id', 'msr_create_delivery', 'msr_warehouse_id',
                 'invoice_origin', 'invoice_line_ids.product_id', 'invoice_line_ids.quantity',
                 'invoice_line_ids.product_uom_id', 'invoice_line_ids.sale_line_ids')
    def _compute_msr_stock_warning(self):
        for move in self:
            move.msr_stock_warning = False
            if (
                move.state != 'draft' or move.move_type != 'out_invoice'
                or not move.company_id.msr_invoice_delivery
            ):
                continue
            if not move._msr_is_direct_sale():
                extra = move._msr_product_lines().filtered(
                    lambda line: line.product_id.type in ('product', 'consu') and not line.sale_line_ids)
                if extra:
                    move.msr_stock_warning = _(
                        'This invoice belongs to a sales order, so no delivery is created from it. '
                        'Add these products to the sales order to deliver them: %s',
                        ', '.join(extra.product_id.mapped('display_name')))
                continue
            if not move.msr_create_delivery:
                continue
            net_out = move._origin._msr_net_quantities() if move._origin else {}
            missing = []
            for product, quantity in move._msr_invoiced_quantities().items():
                if product.type != 'product':
                    continue
                needed = quantity - net_out.get(product, 0.0)
                if float_compare(needed, 0, precision_rounding=product.uom_id.rounding) <= 0:
                    continue
                available = product.sudo().with_company(move.company_id).with_context(
                    warehouse=move.msr_warehouse_id.id).free_qty
                if float_compare(available, needed, precision_rounding=product.uom_id.rounding) < 0:
                    missing.append(_(
                        '%(product)s: %(needed)s needed, %(available)s available',
                        product=product.display_name,
                        needed=formatLang(self.env, needed, dp='Product Unit of Measure'),
                        available=formatLang(self.env, available, dp='Product Unit of Measure')))
            if missing:
                move.msr_stock_warning = _('Not enough stock. The delivery will wait for:') \
                    + '\n' + '\n'.join(missing)

    @api.depends('move_type', 'invoice_origin', 'msr_picking_ids.state',
                 'invoice_line_ids.sale_line_ids.move_ids.picking_id.state',
                 'invoice_line_ids.sale_line_ids.order_id.picking_ids.state')
    def _compute_msr_pickings(self):
        for move in self:
            pickings = move._msr_related_pickings().filtered(lambda p: p.state != 'cancel')
            states = set(pickings.mapped('state'))
            move.msr_picking_count = len(pickings)
            if not states:
                move.msr_delivery_state = False
            elif states == {'done'}:
                move.msr_delivery_state = 'done'
            else:
                move.msr_delivery_state = 'partial' if 'done' in states else 'pending'

    # -------------------------------------------------------------------------
    # HELPERS
    # -------------------------------------------------------------------------

    def _msr_product_lines(self):
        return self.invoice_line_ids.filtered(
            lambda line: line.display_type == 'product' and line.product_id)

    def _msr_is_direct_sale(self):
        """Tell whether this customer invoice or credit note was made without a sales order.

        One line linked to a sales order is enough to leave the whole document to that order.
        The source document is checked too: a user may delete the lines that came from the
        order and type the same products again."""
        self.ensure_one()
        if self.move_type not in ('out_invoice', 'out_refund'):
            return False
        # Documents of optional modules that handle the stock themselves, or never move it.
        if 'pos_order_ids' in self._fields and self.sudo().pos_order_ids:
            return False
        if 'debit_origin_id' in self._fields and self.debit_origin_id:
            return False
        if self._msr_sale_orders():
            return False
        if self.reversed_entry_id:
            return self.reversed_entry_id._msr_is_direct_sale()
        return True

    def _msr_invoiced_quantities(self):
        """Quantity per stockable product, in the unit of measure of the product."""
        self.ensure_one()
        quantities = defaultdict(float)
        for line in self._msr_product_lines():
            product = line.product_id
            if product.type in ('product', 'consu'):
                uom = line.product_uom_id or product.uom_id
                quantities[product] += uom._compute_quantity(
                    line.quantity, product.uom_id, rounding_method='HALF-UP')
        return quantities

    def _msr_stock_moves(self):
        """Stock moves of this document between the warehouse and the customer."""
        if not self.ids:
            return self.env['stock.move'].sudo()
        return self.env['stock.move'].sudo().search([
            ('msr_invoice_id', 'in', self.ids),
            ('state', '!=', 'cancel'),
            ('scrapped', '=', False),
        ]).filtered(lambda m: m._msr_customer_direction())

    def _msr_pickings(self):
        """Every transfer of this document, including the internal steps of the warehouse."""
        if not self.ids:
            return self.env['stock.picking'].sudo()
        return self.env['stock.picking'].sudo().search([
            '|', ('msr_invoice_id', 'in', self.ids), ('move_ids.msr_invoice_id', 'in', self.ids)])

    def _msr_sale_orders(self):
        """Sales orders of this document, found by its lines or by its source document."""
        self.ensure_one()
        orders = self.sudo().invoice_line_ids.sale_line_ids.order_id
        names = [name.strip() for name in (self.invoice_origin or '').split(',') if name.strip()]
        if not orders and names:
            orders = self.env['sale.order'].sudo().search([
                ('name', 'in', names), ('company_id', '=', self.company_id.id)])
        return orders

    def _msr_related_pickings(self):
        """Transfers to open from this document, whether it comes from a sales order or not."""
        self.ensure_one()
        if self.move_type not in ('out_invoice', 'out_refund'):
            return self.env['stock.picking'].sudo()
        pickings = self._msr_pickings()
        orders = self._msr_sale_orders()
        if not orders:
            return pickings
        # Transfers of the invoiced lines, with the earlier steps of the warehouse.
        moves = self.sudo().invoice_line_ids.sale_line_ids.move_ids
        moves |= moves.browse(moves._rollup_move_origs())
        # A down payment has no moves of its own: show the transfers of its order.
        sale_pickings = moves.picking_id or orders.picking_ids
        if self.move_type == 'out_refund':
            sale_pickings = sale_pickings.filtered(
                lambda p: any(m._msr_customer_direction() < 0 for m in p.move_ids))
        return pickings | sale_pickings

    def _msr_direction(self):
        self.ensure_one()
        return -1 if self.move_type == 'out_refund' else 1

    def _msr_net_quantities(self, done_only=False):
        """Quantity moved per product in the direction of the document: out for an invoice,
        in for a credit note."""
        self.ensure_one()
        quantities = defaultdict(float)
        for move in self._msr_stock_moves():
            if not done_only or move.state == 'done':
                quantities[move.product_id] += (
                    move._msr_quantity() * move._msr_customer_direction() * self._msr_direction())
        return quantities

    def _msr_returnable_moves(self):
        """Done moves in the direction of the document, with the quantity not returned yet."""
        self.ensure_one()
        result = []
        for move in self._msr_stock_moves().sorted('id', reverse=True):
            if move.state != 'done' or move._msr_customer_direction() != self._msr_direction():
                continue
            returned = sum(
                returned_move._msr_quantity()
                for returned_move in move.returned_move_ids
                if returned_move.state != 'cancel')
            remaining = move._msr_quantity() - returned
            if float_compare(remaining, 0, precision_rounding=move.product_id.uom_id.rounding) > 0:
                result.append((move, remaining))
        return result

    # -------------------------------------------------------------------------
    # STOCK SYNCHRONISATION
    # -------------------------------------------------------------------------

    def _msr_sync_stock(self):
        """Create the transfers that are missing between the invoiced and the moved quantities."""
        self.ensure_one()
        # The invoice form sends default_* keys (default_move_type among them) that must not
        # reach the transfers nor their valuation entries.
        self = self.sudo().with_company(self.company_id).with_context(
            dict(clean_context(self.env.context), move_reverse_cancel=False))
        origin = self.reversed_entry_id
        targets = self._msr_invoiced_quantities()
        moved = self._msr_net_quantities()
        if origin:
            targets = self._msr_limit_to_delivered(targets, moved)

        forward, backward = {}, {}
        for product in set(targets) | set(moved):
            rounding = product.uom_id.rounding
            difference = targets.get(product, 0.0) - moved.get(product, 0.0)
            if float_compare(difference, 0, precision_rounding=rounding) > 0:
                # Goods that a user already returned by hand are not sent a second time.
                difference -= self._msr_user_returned_quantity(product)
                if float_compare(difference, 0, precision_rounding=rounding) > 0:
                    forward[product] = difference
            elif float_compare(difference, 0, precision_rounding=rounding) < 0:
                backward[product] = -difference

        pickings = self.env['stock.picking']
        if backward:
            pickings |= self._msr_return(self._msr_returnable_moves(), backward)
            # Negative quantities on an invoice: goods taken back over the counter.
            if any(backward.values()):
                pickings |= self._msr_launch(backward, -self._msr_direction())
        if forward:
            if origin:
                pickings |= self._msr_return(origin._msr_returnable_moves(), forward)
            else:
                pickings |= self._msr_launch(forward, self._msr_direction())
        if pickings and self.company_id.msr_invoice_delivery_auto:
            pickings._msr_auto_validate()
        return pickings

    def _msr_limit_to_delivered(self, targets, moved):
        """A credit note cannot bring back more than its invoice delivered."""
        self.ensure_one()
        origin = self.reversed_entry_id
        waiting = origin._msr_stock_moves().filtered(
            lambda m: m.state != 'done' and m.product_id in targets
            and m._msr_customer_direction() == origin._msr_direction())
        if waiting:
            raise UserError(_(
                'The delivery %(delivery)s of %(invoice)s is not finished. Validate it if the '
                'goods left, or cancel it if they did not. Then confirm this credit note again.\n'
                'If the credit note only corrects a price, untick "Update Stock".',
                delivery=', '.join(waiting.picking_id.mapped('name')), invoice=origin.name))
        available = defaultdict(float)
        for move, remaining in origin._msr_returnable_moves():
            available[move.product_id] += remaining
        return {
            product: min(quantity, available[product] + moved.get(product, 0.0))
            for product, quantity in targets.items()
        }

    def _msr_user_returned_quantity(self, product):
        self.ensure_one()
        return sum(
            move._msr_quantity() for move in self._msr_stock_moves()
            if move.product_id == product and move.origin_returned_move_id
            and not move.msr_auto_return
            and move._msr_customer_direction() == -self._msr_direction())

    def _msr_return(self, returnable_moves, quantities):
        """Return the given quantities with the standard return wizard, one return per
        transfer. `quantities` keeps what could not be returned."""
        self.ensure_one()
        to_return = defaultdict(dict)
        for move, remaining in returnable_moves:
            product = move.product_id
            quantity = min(quantities.get(product, 0.0), remaining)
            if float_compare(quantity, 0, precision_rounding=product.uom_id.rounding) > 0:
                to_return[move.picking_id][move] = quantity
                left = quantities[product] - quantity
                quantities[product] = 0.0 if float_is_zero(
                    left, precision_rounding=product.uom_id.rounding) else left
        pickings = self.env['stock.picking']
        for picking, moves in to_return.items():
            wizard = self.env['stock.return.picking'].with_context(
                active_model='stock.picking', active_id=picking.id, active_ids=picking.ids,
            ).create({'picking_id': picking.id})
            for line in wizard.product_return_moves:
                line.quantity = moves.get(line.move_id, 0.0)
            new_picking_id, _picking_type_id = wizard._create_returns()
            new_picking = self.env['stock.picking'].browse(new_picking_id)
            new_picking.move_ids.write({'msr_invoice_id': self.id, 'msr_auto_return': True})
            new_picking.origin = _('%(invoice)s: return of %(delivery)s',
                                   invoice=self.name, delivery=picking.name)
            pickings |= new_picking
        self._msr_log_origin(pickings)
        return pickings

    def _msr_launch(self, quantities, direction):
        """Move goods to (1) or from (-1) the customer without an earlier transfer."""
        self.ensure_one()
        quantities = {product: quantity for product, quantity in quantities.items() if quantity}
        warehouse = self.msr_warehouse_id or self.env['stock.warehouse'].search(
            [('company_id', '=', self.company_id.id)], limit=1)
        if not warehouse:
            raise UserError(_('Create a warehouse for the company %s to deliver this invoice.',
                              self.company_id.display_name))
        partner = self.partner_shipping_id or self.partner_id
        if direction > 0:
            pickings = self._msr_launch_delivery(quantities, warehouse, partner)
        else:
            pickings = self._msr_launch_receipt(quantities, warehouse, partner)
        self._msr_log_origin(pickings)
        return pickings

    def _msr_launch_delivery(self, quantities, warehouse, partner):
        """Same path as a sales order: the routes of the warehouse and of the products apply."""
        Group = self.env['procurement.group']
        group = Group.create({
            'name': self.name,
            'move_type': 'direct',
            'partner_id': partner.id,
            'msr_invoice_id': self.id,
        })
        now = fields.Datetime.now()
        procurements = []
        for product, quantity in quantities.items():
            procurements.append(Group.Procurement(
                product, quantity, product.uom_id, partner.property_stock_customer,
                product.display_name, self.name, self.company_id, {
                    'group_id': group,
                    'date_planned': now,
                    'date_deadline': now,
                    'warehouse_id': warehouse,
                    'partner_id': partner.id,
                    'company_id': self.company_id,
                    'msr_invoice_id': self.id,
                }))
        Group.run(procurements)
        pickings = self.env['stock.move'].search([('group_id', '=', group.id)]).picking_id
        pickings.filtered(lambda p: p.state not in ('done', 'cancel')).action_confirm()
        return pickings

    def _msr_launch_receipt(self, quantities, warehouse, partner):
        picking_type = warehouse.in_type_id
        location = partner.property_stock_customer
        location_dest = picking_type.default_location_dest_id or warehouse.lot_stock_id
        picking = self.env['stock.picking'].create({
            'picking_type_id': picking_type.id,
            'partner_id': partner.id,
            'origin': self.name,
            'location_id': location.id,
            'location_dest_id': location_dest.id,
            'company_id': self.company_id.id,
            'move_ids': [(0, 0, {
                'name': product.display_name,
                'product_id': product.id,
                'product_uom_qty': quantity,
                'product_uom': product.uom_id.id,
                'location_id': location.id,
                'location_dest_id': location_dest.id,
                'company_id': self.company_id.id,
                'msr_invoice_id': self.id,
            }) for product, quantity in quantities.items()],
        })
        picking.action_confirm()
        picking.action_assign()
        return picking

    def _msr_log_origin(self, pickings):
        for picking in pickings:
            picking.message_post_with_source(
                'mail.message_origin_link',
                render_values={'self': picking, 'origin': self},
                subtype_xmlid='mail.mt_note')

    def _msr_check_no_goods_moved(self):
        for move in self:
            if move.move_type not in ('out_invoice', 'out_refund'):
                continue
            open_products = [
                product.display_name
                for product, quantity in move._msr_net_quantities(done_only=True).items()
                if not float_is_zero(quantity, precision_rounding=product.uom_id.rounding)
            ]
            if open_products:
                raise UserError(_(
                    'The goods of %(document)s have already moved: %(products)s.\n'
                    'Return the transfer first, or confirm the document and use a credit note.',
                    document=move.name if move.name and move.name != '/' else _('this document'),
                    products=', '.join(open_products)))

    # -------------------------------------------------------------------------
    # OVERRIDES
    # -------------------------------------------------------------------------

    def _post(self, soft=True):
        posted = super()._post(soft)
        for move in posted:
            if (
                move.move_type in ('out_invoice', 'out_refund')
                and move.msr_create_delivery
                and move.company_id.msr_invoice_delivery
                and move._msr_is_direct_sale()
            ):
                move._msr_sync_stock()
        return posted

    def button_draft(self):
        res = super().button_draft()
        for move in self.filtered(lambda m: m.move_type in ('out_invoice', 'out_refund')):
            waiting = move._msr_stock_moves().filtered(
                lambda m: m.state != 'done' and m._msr_customer_direction() == move._msr_direction())
            if waiting:
                # With several delivery steps, the steps before the shipping are dropped too.
                steps = waiting.group_id.filtered(lambda g: g.msr_invoice_id == move)
                pickings = waiting.picking_id | self.env['stock.move'].sudo().search(
                    [('group_id', 'in', steps.ids)]).picking_id
                pickings.filtered(lambda p: p.state not in ('done', 'cancel')).action_cancel()
        return res

    def button_cancel(self):
        self._msr_check_no_goods_moved()
        return super().button_cancel()

    @api.ondelete(at_uninstall=False)
    def _msr_unlink_except_moved_goods(self):
        self._msr_check_no_goods_moved()

    def _stock_account_get_last_step_stock_moves(self):
        moves = super()._stock_account_get_last_step_stock_moves()
        for move in self.filtered(lambda m: m.move_type in ('out_invoice', 'out_refund')):
            moves |= move._msr_stock_moves().filtered(
                lambda m: m.state == 'done' and m._msr_customer_direction() == move._msr_direction())
        return moves

    def _get_invoiced_lot_values(self):
        """Print the lot and serial numbers of the goods moved by a direct invoice."""
        values = super()._get_invoiced_lot_values()
        if self.state == 'draft' or self.move_type not in ('out_invoice', 'out_refund'):
            return values
        quantities = defaultdict(float)
        for move in self._msr_stock_moves().filtered(lambda m: m.state == 'done'):
            for line in move.move_line_ids.filtered('lot_id'):
                quantities[line.lot_id] += line.product_uom_id._compute_quantity(
                    line.quantity, line.product_id.uom_id,
                ) * move._msr_customer_direction() * self._msr_direction()
        for lot, quantity in quantities.items():
            if float_compare(quantity, 0, precision_rounding=lot.product_uom_id.rounding) > 0:
                values.append({
                    'product_name': lot.product_id.display_name,
                    'quantity': formatLang(self.env, quantity, dp='Product Unit of Measure'),
                    'uom_name': lot.product_uom_id.name,
                    'lot_name': lot.name,
                    'lot_id': lot.id,
                })
        return values

    # -------------------------------------------------------------------------
    # ACTIONS
    # -------------------------------------------------------------------------

    def action_msr_view_pickings(self):
        self.ensure_one()
        pickings = self._msr_related_pickings()
        action = self.env['ir.actions.act_window']._for_xml_id('stock.action_picking_tree_all')
        action['context'] = {'create': False}
        if len(pickings) == 1:
            action['views'] = [(self.env.ref('stock.view_picking_form').id, 'form')]
            action['res_id'] = pickings.id
        else:
            action['domain'] = [('id', 'in', pickings.ids)]
        return action
