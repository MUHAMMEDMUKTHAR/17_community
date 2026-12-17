def post_init_hook(env):
    """Invoices confirmed before the installation were delivered by other means.
    Untick them, so that resetting one to draft and confirming it again does not
    create a delivery for goods that already left."""
    env.cr.execute("""
        UPDATE account_move
           SET msr_create_delivery = FALSE
         WHERE state != 'draft'
           AND msr_create_delivery
    """)
    env['account.move'].invalidate_model(['msr_create_delivery'])
