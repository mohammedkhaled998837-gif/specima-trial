"""The exposure report: what each account owes, net of the credit it already holds.

Its own module for the same reason the other report commands have theirs: the credit
controller's question - what does this account still cost me - is not the question the
aging buckets or the receivables list answers on its own.
"""

from pathlib import Path

import click

from specima.cli.support import command_scope, out_option, report_table
from specima.store.db import Database
from specima.store.exposure import exposure

EXPOSURE_COLUMNS = (
    "client",
    "name",
    "invoices",
    "outstanding_cents",
    "unapplied_cents",
    "exposure_cents",
)


@click.command("exposure")
@click.option("--at", "moment", required=True, help="The day to read the accounts on, YYYY-MM-DD.")
@out_option("Write the table here as a delimited file for the credit controller.")
@command_scope(write=False)
def report_exposure(
    ctx: click.Context, database: Database, moment: str, target: Path | None
) -> None:
    """What each client owes, net of the money the ledger still holds for them."""
    rows = exposure(database, at=moment)
    report_table(
        ctx,
        rows,
        EXPOSURE_COLUMNS,
        target=target,
        empty="nothing outstanding on this day",
        footer=lambda rows: (
            f"\nexposure {sum(row['exposure_cents'] for row in rows)} cents"
            f" against {sum(row['unapplied_cents'] for row in rows)} cents held"
        ),
    )
