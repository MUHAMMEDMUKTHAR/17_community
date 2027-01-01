from markupsafe import Markup

from odoo import _, api, models
from odoo.exceptions import ValidationError
from odoo.tools import float_round
from odoo.tools.misc import format_date


def check_text(records, name):
    """Refuse a text that holds nothing but spaces."""
    for record in records:
        if record[name] and not record[name].strip():
            raise ValidationError(_(
                'Enter the %s.',
                record._fields[name]._description_string(record.env)))


class TradeLogMixin(models.AbstractModel):
    _name = 'msr.trade.log.mixin'
    _description = 'Log Line Changes on the Parent'

    # Set on the models that use the mixin.
    _log_parent = None
    _log_fields = ()

    def _log_name(self):
        """First word of a logged line, when its fields do not say it."""
        return ''

    def _log_value(self, name):
        self.ensure_one()
        field = self._fields[name]
        value = self[name]
        if field.type == 'monetary':
            currency = self[field.get_currency_field(self)]
            return '%s %s' % (currency.name or '', f'{value:,.2f}')
        if field.type == 'selection':
            return dict(field._description_selection(self.env)).get(value, '')
        if field.type == 'many2one':
            return value.display_name or ''
        if field.type == 'date':
            return format_date(
                self.env, value, date_format='d MMM yyyy') if value else '-'
        if field.type == 'float':
            return f'{value:,.4f}' if value else '-'
        return str(value or '-')

    def _log_summary(self, skip=()):
        """What the line says, without its empty fields."""
        parts = [self._log_name()] if self._log_name() else []
        for name in self._log_fields:
            if name in skip or not self[name]:
                continue
            value = self._log_value(name)
            if self._fields[name].type == 'float':
                value = '%s %s' % (
                    self._fields[name]._description_string(self.env), value)
            parts.append(value)
        return ', '.join(parts)

    @api.model
    def _log_line(self, label, text):
        return Markup('<b>%s</b> %s') % (label, text)

    def _log_post(self, messages):
        """messages: list of (parent, text)"""
        if self.env.context.get('trade_skip_log'):
            return
        grouped = {}
        for parent, text in messages:
            grouped.setdefault(parent, []).append(text)
        for parent, texts in grouped.items():
            # Not message_post: that refuses users without an email address.
            parent._message_log(body=Markup('<br/>').join(texts))

    def _log_added(self):
        return [self._log_line(_('Added'), line._log_summary())
                for line in self]

    @api.model
    def _round_amounts(self, vals):
        # Odoo rounds only with a stored currency. AED and INR: 2 decimals.
        for name in ('amount', 'amount_inr'):
            if isinstance(vals.get(name), float):
                vals[name] = float_round(vals[name], precision_digits=2)
        return vals

    @api.model_create_multi
    def create(self, vals_list):
        vals_list = [self._round_amounts(dict(vals)) for vals in vals_list]
        lines = super().create(vals_list)
        if self._log_fields:
            lines._log_post([
                (line[self._log_parent], line._log_added()[0])
                for line in lines])
        return lines

    def write(self, vals):
        vals = self._round_amounts(dict(vals))
        if not self._log_fields:
            return super().write(vals)
        # An amount also reads differently after a change of its currency.
        names = [
            name for name in self._log_fields
            if name in vals or (
                self._fields[name].type == 'monetary'
                and self._fields[name].get_currency_field(self) in vals)]
        before = {
            line: (line[self._log_parent], line._log_summary(),
                   {name: line._log_value(name) for name in names})
            for line in self}
        res = super().write(vals)
        messages = []
        for line in self:
            old_parent, old_summary, old_values = before[line]
            parent = line[self._log_parent]
            if parent != old_parent:
                messages += [
                    (old_parent, self._log_line(_('Removed'), old_summary)),
                    (parent, line._log_added()[0])]
                continue
            changed = [name for name in names
                       if old_values[name] != line._log_value(name)]
            if changed:
                changes = '; '.join('%s: %s → %s' % (
                    self._fields[name]._description_string(self.env),
                    old_values[name], line._log_value(name))
                    for name in changed)
                label = line._log_summary(skip=changed)
                messages.append((parent, self._log_line(
                    _('Changed'),
                    '%s. %s' % (label, changes) if label else changes)))
        self._log_post(messages)
        return res

    def unlink(self):
        messages = [
            (line[self._log_parent],
             self._log_line(_('Removed'), line._log_summary()))
            for line in self] if self._log_fields else []
        res = super().unlink()
        self._log_post(messages)
        return res
