"""Chasing the whole overdue book in one command.

Its own module for the same reason the payment and report families have theirs: the day's
chase is its own job over its own store module, and the billing module is already long. The
payment-plan commands that used to live here are in `cli/invoice_plans.py`, because a module a
reader holds in one go does not hold both.
"""

from pathlib import Path

import click

from specima.cli.render import emit_for, table
from specima.cli.support import command_scope, emit_table, out_option
from specima.store.chase_run import remind_overdue
from specima.store.db import Database
from specima.store.reminders import CHANNELS

CHASE_COLUMNS = ("invoice", "client", "days_overdue", "outstanding_cents", "status", "note")


@click.command("remind-all")
@click.option("--on", "moment", required=True, help="The day the reminders are recorded on.")
@click.option(
    "--channel", required=True, type=click.Choice(list(CHANNELS)), help="How the client was asked."
)
@click.option("--client", "client_code", default=None, help="Only this client's invoices.")
@click.option(
    "--min-days",
    default=1,
    show_default=True,
    type=int,
    help="Days overdue before an invoice is chased.",
)
@click.option("--note", default=None, help="A note to put on every reminder recorded.")
@out_option("Write the run here as a delimited file.")
@command_scope(write=True)
def invoice_remind_all(
    ctx: click.Context,
    database: Database,
    moment: str,
    channel: str,
    client_code: str | None,
    min_days: int,
    note: str | None,
    target: Path | None,
) -> None:
    """Record one reminder for every invoice overdue enough to chase."""
    rows = remind_overdue(
        database,
        actor=ctx.obj["actor"],
        on=moment,
        channel=channel,
        client_code=client_code,
        min_days=min_days,
        note=note,
    )
    if target is not None:
        emit_table(ctx, rows, CHASE_COLUMNS, target=target, empty="nothing overdue")
        return
    text = table(rows, CHASE_COLUMNS, empty="nothing overdue to chase")
    if rows:
        recorded = [row for row in rows if row["status"] == "recorded"]
        text += (
            f"\n{len(recorded)} reminders recorded for"
            f" {sum(row['outstanding_cents'] for row in recorded)} cents"
            f", {len(rows) - len(recorded)} skipped"
        )
    emit_for(ctx, rows, text=text)
