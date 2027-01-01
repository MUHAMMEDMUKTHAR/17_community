from markupsafe import Markup

from odoo import _, api, models


class TradeLogMixin(models.AbstractModel):
    _name = 'msr.trade.log.mixin'
    _description = 'Log Line Changes on the Parent'

    # Set on the models that use the mixin.
    _log_parent = None
    _log_fields = ()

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
        return str(value or '-')

    def _log_summary(self):
        return ', '.join(self._log_value(name) for name in self._log_fields)

    def _log_post(self, messages):
        """messages: list of (parent, text)"""
        if self.env.context.get('trade_skip_log'):
            return
        grouped = {}
        for parent, text in messages:
            grouped.setdefault(parent, []).append(text)
        for parent, texts in grouped.items():
            parent.message_post(body=Markup('<br/>').join(texts))

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        if self._log_fields:
            lines._log_post([
                (line[self._log_parent],
                 _('Added: %s', line._log_summary())) for line in lines])
        return lines

    def write(self, vals):
        names = [name for name in self._log_fields if name in vals]
        before = {line: {name: line._log_value(name) for name in names}
                  for line in self}
        res = super().write(vals)
        messages = []
        for line in self:
            changes = [
                '%s: %s → %s' % (
                    self._fields[name]._description_string(self.env),
                    before[line][name], line._log_value(name))
                for name in names
                if before[line][name] != line._log_value(name)]
            if changes:
                messages.append((line[self._log_parent], _(
                    'Changed (%(line)s): %(changes)s',
                    line=line._log_summary(), changes='; '.join(changes))))
        self._log_post(messages)
        return res

    def unlink(self):
        messages = [
            (line[self._log_parent], _('Removed: %s', line._log_summary()))
            for line in self] if self._log_fields else []
        res = super().unlink()
        self._log_post(messages)
        return res
