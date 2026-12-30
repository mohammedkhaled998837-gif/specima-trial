"""Writing an invoice off: the command that clears a debt the client is not going to pay.

Its own module because `cli/billing.py` is at the size a reader holds in one go, and because
this is the one invoice command an accountant asks for by name.
"""

import click

from specima.cli.render import emit_for, pair_lines
from specima.cli.support import command_scope
from specima.store.billing import BillingRepository
from specima.store.db import Database


@click.command("write-off")
@click.argument("invoice_id")
@click.option("--reason", required=True, help="Why the debt is being dropped.")
@click.option("--issued-on", required=True, help="Day the write-off is dated, YYYY-MM-DD.")
@command_scope(write=True)
def invoice_write_off(
    ctx: click.Context, database: Database, invoice_id: str, reason: str, issued_on: str
) -> None:
    """Clear what an invoice still owes by crediting the whole of it."""
    after = BillingRepository(database).write_off(
        actor=ctx.obj["actor"], invoice_id=invoice_id, reason=reason, issued_on=issued_on
    )
    emit_for(
        ctx,
        after.as_dict(),
        text=pair_lines(
            [
                ("invoice", after.number),
                ("status", after.status),
                ("credited_cents", after.credited_cents),
                ("outstanding_cents", after.outstanding_cents),
            ]
        ),
    )
