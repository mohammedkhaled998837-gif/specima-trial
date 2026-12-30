"""Billing an accepted quote: the command that turns an offer into a draft invoice.

It lives beside the quote commands rather than inside them because `cli/quotes.py` is at
the size a reader holds in one go, and because this is the one quote command that writes
into the money side of the database.
"""

import click

from specima.cli.render import emit_for, pair_lines
from specima.cli.support import command_scope
from specima.store.billing import BillingRepository
from specima.store.db import Database
from specima.store.quote_invoicing import invoice_from_quote


@click.command("invoice")
@click.argument("quote_id")
@click.option("--issue-date", required=True, help="Day the invoice is issued, YYYY-MM-DD.")
@command_scope(write=True)
def quote_invoice(ctx: click.Context, database: Database, quote_id: str, issue_date: str) -> None:
    """Draft the invoice for an accepted quote, at the prices the quote promised."""
    invoice_id = invoice_from_quote(
        database, actor=ctx.obj["actor"], quote_id=quote_id, issue_date=issue_date
    )
    invoice = BillingRepository(database).get_invoice(invoice_id)
    emit_for(
        ctx,
        invoice.as_dict(),
        text=pair_lines(
            [
                ("invoice", invoice.number),
                ("total_cents", invoice.total_cents),
                ("due", invoice.due_date),
                ("status", invoice.status),
            ]
        ),
    )
