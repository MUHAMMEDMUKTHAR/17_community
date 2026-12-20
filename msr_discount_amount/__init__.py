from . import models
from . import wizard


def _enable_line_discounts(env):
    """Turn on "Discounts" in the sales settings: without it the discount columns stay hidden."""
    env.ref('base.group_user').write({'implied_ids': [(4, env.ref('product.group_discount_per_so_line').id)]})
