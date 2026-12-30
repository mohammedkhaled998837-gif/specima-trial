"""Reissuing a voided invoice: a replacement with the same lines and a new number.

Its own module for the same reason the write-off has one: the invoice commands are already a long
list, and this is the one an operator reaches for after a wrong address or a wrong period has been
voided and the work still has to be billed.
"""

import click

from specima.cli.render import emit_for, pair_lines
from specima.cli.support import command_scope
from specima.store.billing import BillingRepository
from specima.store.db import Database


@click.command("reissue")
@click.argument("invoice_id")
@click.option("--on", "issued_on", required=True, help="Day the replacement is dated, YYYY-MM-DD.")
@command_scope(write=True)
def invoice_reissue(
    ctx: click.Context, database: Database, invoice_id: str, issued_on: str
) -> None:
    """Raise a replacement for a voided invoice, with the same lines and a new number."""
    after = BillingRepository(database).reissue_invoice(
        actor=ctx.obj["actor"], invoice_id=invoice_id, issued_on=issued_on
    )
    emit_for(
        ctx,
        after.as_dict(),
        text=pair_lines(
            [
                ("invoice", after.number),
                ("status", after.status),
                ("issue_date", after.issue_date),
                ("due_date", after.due_date),
                ("total_cents", after.total_cents),
            ]
        ),
    )
