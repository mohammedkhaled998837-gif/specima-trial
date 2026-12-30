"""The cash book report: the days that moved money, with a running figure.

Its own module for the same reason the other report commands have theirs: the question
the office asks before a bank run - what came in and what went back out this week - is
not the question the monthly cash-flow report answers.
"""

from pathlib import Path

import click

from specima.cli.support import command_scope, out_option, report_table
from specima.store.cashbook import cashbook
from specima.store.db import Database

CASHBOOK_COLUMNS = (
    "day",
    "payments",
    "received_cents",
    "refunds",
    "refunded_cents",
    "net_cents",
    "running_cents",
)


@click.command("cashbook")
@click.option("--from", "since", required=True, help="First day of the window, YYYY-MM-DD.")
@click.option("--to", "until", required=True, help="Last day of the window, YYYY-MM-DD.")
@out_option("Write the page here as a delimited file for the bank run.")
@command_scope(write=False)
def report_cashbook(
    ctx: click.Context, database: Database, since: str, until: str, target: Path | None
) -> None:
    """What came in and what went back out, day by day, with a running figure."""
    rows = cashbook(database, since=since, until=until)
    report_table(
        ctx,
        rows,
        CASHBOOK_COLUMNS,
        target=target,
        empty="no money moved in this window",
        footer=lambda rows: (
            f"\nnet {sum(row['net_cents'] for row in rows)} cents over {len(rows)} days"
            f", closing {rows[-1]['running_cents']} cents"
        ),
    )
