"""Reading what one invoice charged for, line by line.

Its own module because `cli/billing.py` is at the size a reader holds in one go, and
because this is a read: the invoice commands that move money stay where they are.
"""

import click

from specima.cli.support import command_scope, emit_table
from specima.store.db import Database
from specima.store.invoice_lines import lines_for_invoice


@click.command("lines")
@click.argument("invoice_id")
@command_scope(write=False)
def invoice_lines(ctx: click.Context, database: Database, invoice_id: str) -> None:
    """List what one invoice charged for, in the order it prints."""
    rows = lines_for_invoice(database, invoice_id=invoice_id)
    emit_table(
        ctx,
        rows,
        ("position", "kind", "description", "quantity", "unit_price_cents", "amount_cents"),
        empty="this invoice has no lines",
    )
