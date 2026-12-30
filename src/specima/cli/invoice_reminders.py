"""Recording a reminder against an invoice, and reading the reminders back.

The invoice group already carries the commands that move money; these two are the
record of asking for it. They live in their own module because `cli/billing.py` is at
the size a reader holds in one go, and because a reminder is a different subject from
the invoice it chases.
"""

import click

from specima.cli.render import emit_for, pair_lines
from specima.cli.support import command_scope, emit_table
from specima.store.db import Database
from specima.store.reminders import CHANNELS, record_reminder, reminders_for


@click.command("remind")
@click.argument("invoice_id")
@click.option("--on", "sent_on", required=True, help="Day the reminder was sent, YYYY-MM-DD.")
@click.option(
    "--channel",
    required=True,
    type=click.Choice(list(CHANNELS)),
    help="How the client was reminded.",
)
@click.option("--note", default=None, help="What was said, for the file.")
@command_scope(write=True)
def invoice_remind(
    ctx: click.Context,
    database: Database,
    invoice_id: str,
    sent_on: str,
    channel: str,
    note: str | None,
) -> None:
    """Record that the client was reminded about an unpaid invoice."""
    reminder_id = record_reminder(
        database,
        actor=ctx.obj["actor"],
        invoice_id=invoice_id,
        sent_on=sent_on,
        channel=channel,
        note=note,
    )
    emit_for(
        ctx,
        {"id": reminder_id, "invoice": invoice_id, "sent_on": sent_on, "channel": channel},
        text=pair_lines([("reminder", reminder_id), ("invoice", invoice_id), ("sent on", sent_on)]),
    )


@click.command("reminders")
@click.argument("invoice_id")
@command_scope(write=False)
def invoice_reminders(ctx: click.Context, database: Database, invoice_id: str) -> None:
    """List the reminders recorded against one invoice, oldest first."""
    rows = reminders_for(database, invoice_id=invoice_id)
    emit_table(ctx, rows, ("sent_on", "channel", "note"), empty="no reminders on this invoice")
