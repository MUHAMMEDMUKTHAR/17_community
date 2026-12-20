from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import float_compare, float_is_zero

# The percentage is kept with this many decimals, so that an amount entered by hand
# gives back exactly that amount. Odoo's default of 2 decimals would turn 100.00 off
# 2,350.00 into 4.26%, which is 100.11.
DISCOUNT_DIGITS = (16, 10)


class DiscountAmountMixin(models.AbstractModel):
    """Disc.% and Disc. Amount on a line, each filled in from the other.

    The field the user entered last drives the other one:

    * ``discount_fixed`` False: the percentage is kept, the amount follows the
      quantity and the price;
    * ``discount_fixed`` True: ``discount_fixed_amount`` is kept and the percentage
      is worked out again whenever the quantity or the price changes.

    The models using it name their quantity and unit fields in ``_msr_qty_field``
    and ``_msr_uom_field``.
    """
    _name = 'msr.discount.amount.mixin'
    _description = 'Discount amount on lines'

    _msr_qty_field = None
    _msr_uom_field = None

    # The fields are declared on each model: the mixin has no currency_id to point at.

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _msr_discountable(self):
        """Whether the line can carry a discount; sections, notes and the like cannot."""
        raise NotImplementedError

    def _msr_trigger_fields(self):
        return {self._msr_qty_field, self._msr_uom_field, 'price_unit', 'product_id'}

    def _msr_currency(self):
        return self.currency_id or self.company_id.currency_id or self.env.company.currency_id

    def _msr_gross(self):
        """Quantity times unit price, before any discount and not rounded."""
        return (self[self._msr_qty_field] or 0.0) * (self.price_unit or 0.0)

    def _msr_amount_from_percent(self, percent=None):
        percent = self.discount if percent is None else percent
        return self._msr_currency().round(self._msr_gross() * (percent or 0.0) / 100.0)

    def _msr_percent_from_amount(self, amount):
        """Percentage that gives exactly ``amount``, and a line total of exactly gross - amount.

        On a line of negative value (a return on an invoice) the discount is negative too;
        the amount may then be entered with either sign.

        :return: the percentage, or None when the amount cannot be given
            (larger than the line, below zero, or a line of zero).
        """
        currency = self._msr_currency()
        gross = self._msr_gross()
        if float_is_zero(amount, precision_rounding=currency.rounding):
            return 0.0
        if float_is_zero(gross, precision_rounding=currency.rounding):
            return None
        if gross > 0 and amount < 0:
            return None
        target = abs(amount) if gross > 0 else -abs(amount)
        if float_compare(abs(target), abs(gross), precision_rounding=currency.rounding) > 0:
            return None
        rounded_gross = currency.round(gross)
        percent = round(target / gross * 100.0, DISCOUNT_DIGITS[1])
        # Float noise can land a total a paisa off: step the last decimals until both match
        step = 10.0 ** -DISCOUNT_DIGITS[1]
        for attempt in range(60):
            offset = step * ((attempt + 1) // 2) * (1 if attempt % 2 else -1)
            candidate = round(percent + offset, DISCOUNT_DIGITS[1])
            total = currency.round(gross * (1 - candidate / 100.0))
            if (currency.compare_amounts(self._msr_amount_from_percent(candidate), target) == 0
                    and currency.compare_amounts(total, rounded_gross - target) == 0):
                return min(max(candidate, 0.0), 100.0)
        return min(max(percent, 0.0), 100.0)

    def _msr_values_for_amount(self, amount):
        percent = self._msr_percent_from_amount(amount)
        if percent is None:
            return None
        fixed = not float_is_zero(amount, precision_rounding=self._msr_currency().rounding)
        return {
            'discount': percent,
            'discount_fixed': fixed,
            'discount_fixed_amount': self._msr_amount_from_percent(percent) if fixed else 0.0,
        }

    def _msr_amount_error(self, amount):
        return _(
            "The discount of %(amount)s on \"%(line)s\" is more than the line itself (%(gross)s).",
            amount=self._msr_currency().round(amount), line=self.display_name or self.name or '',
            gross=self._msr_currency().round(self._msr_gross()),
        )

    # ------------------------------------------------------------------
    # Amount, saved
    # ------------------------------------------------------------------

    def _compute_discount_amount(self):
        for line in self:
            line.discount_amount = line._msr_amount_from_percent() if line._msr_discountable() else 0.0

    def _inverse_discount_amount(self):
        for line in self:
            if not line._msr_discountable():
                continue
            if not line.discount_fixed and line._msr_currency().compare_amounts(
                    line.discount_amount, line._msr_amount_from_percent()) == 0:
                # Only follows the percentage: nothing was entered
                continue
            values = line._msr_values_for_amount(line.discount_amount)
            if values is None:
                raise ValidationError(line._msr_amount_error(line.discount_amount))
            line.write(values)

    def _msr_keep_fixed_amounts(self):
        """After a change of quantity or price, work out the percentage again for kept amounts.

        When the kept amount no longer fits the line (quantity 0, a lower price, another
        product), the line keeps its percentage instead. Nothing is blocked: this also runs
        in imports, automatic invoicing and other flows where an error would stop the work.
        """
        for line in self.filtered(lambda line: line.discount_fixed):
            values = line._msr_values_for_amount(line.discount_fixed_amount) if line._msr_discountable() else None
            if values is None:
                line.write({'discount_fixed': False, 'discount_fixed_amount': 0.0})
            elif float_compare(values['discount'], line.discount, precision_digits=DISCOUNT_DIGITS[1]):
                line.write(values)

    @api.model
    def _msr_prepare_vals(self, vals):
        """A percentage written alone means the user chose the percentage."""
        if 'discount' in vals and 'discount_fixed' not in vals and 'discount_amount' not in vals:
            vals = dict(vals, discount_fixed=False, discount_fixed_amount=0.0)
        return vals

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create([self._msr_prepare_vals(vals) for vals in vals_list])
        # An amount given at creation (an import, the API) sets the percentage through the
        # inverse, while Odoo still holds the line totals it computed at the start of the
        # creation: have them computed again from the new percentage.
        given = self.browse([line.id for line, vals in zip(lines, vals_list) if 'discount_amount' in vals])
        if given:
            given.modified(['discount'])
        lines._msr_keep_fixed_amounts()
        return lines

    def write(self, vals):
        vals = self._msr_prepare_vals(vals)
        result = super().write(vals)
        if not {'discount', 'discount_amount', 'discount_fixed', 'discount_fixed_amount'} & set(vals) \
                and self._msr_trigger_fields() & set(vals):
            self._msr_keep_fixed_amounts()
        return result

    @api.constrains('discount', 'discount_fixed', 'discount_fixed_amount')
    def _check_msr_discount(self):
        for line in self:
            if line._msr_discountable() and line.discount > 100:
                raise ValidationError(_("A discount cannot be more than 100%% (line \"%s\").", line.display_name))

    # ------------------------------------------------------------------
    # On screen
    # ------------------------------------------------------------------

    def _msr_onchange_amount(self):
        for line in self:
            if not line._msr_discountable():
                continue
            currency = line._msr_currency()
            if currency.compare_amounts(line.discount_amount, line._msr_amount_from_percent()) == 0 and (
                    not line.discount_fixed
                    or currency.compare_amounts(line.discount_amount, line.discount_fixed_amount) == 0):
                continue  # the amount only followed the percentage
            values = line._msr_values_for_amount(line.discount_amount)
            if values is None:
                error = line._msr_amount_error(line.discount_amount)
                line.discount_amount = line._msr_amount_from_percent()
                return {'warning': {'title': _("Discount too large"), 'message': error}}
            line.update(values)

    def _msr_onchange_percent(self):
        for line in self:
            if not line.discount_fixed:
                continue
            kept = line._msr_percent_from_amount(line.discount_fixed_amount)
            # The screen shows the percentage with 2 decimals: the same value there is no change
            if kept is not None and abs(line.discount - kept) < 0.005:
                line.discount = kept
                continue
            line.discount_fixed = False
            line.discount_fixed_amount = 0.0

    def _msr_onchange_quantity(self):
        for line in self:
            if not line.discount_fixed or not line._msr_discountable():
                continue
            values = line._msr_values_for_amount(line.discount_fixed_amount)
            if values is None:
                line.discount_fixed = False
                line.discount_fixed_amount = 0.0
                return {'warning': {
                    'title': _("Discount too large"),
                    'message': _("The discount amount is now more than the line, so the percentage is kept instead."),
                }}
            line.update(values)
