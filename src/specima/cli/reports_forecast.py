"""The collection forecast: what the open invoices should bring in, week by week.

Its own module for the same reason the other report commands have theirs: what is coming
is a different question from what is owed today, and the office plans with one and chases
with the other.
"""

from pathlib import Path

import click

from specima.cli.support import command_scope, out_option, report_table
from specima.store.db import Database
from specima.store.forecast import expected_collections

FORECAST_COLUMNS = ("bucket", "invoices", "expected_cents")


@click.command("forecast")
@click.option("--at", "moment", required=True, help="The day to forecast from, YYYY-MM-DD.")
@click.option(
    "--within",
    "within_days",
    default=90,
    show_default=True,
    type=int,
    help="Days ahead to forecast.",
)
@out_option("Write the forecast here as a delimited file for the plan.")
@command_scope(write=False)
def report_forecast(
    ctx: click.Context,
    database: Database,
    moment: str,
    within_days: int,
    target: Path | None,
) -> None:
    """What the open invoices should bring in, week by week, if everyone pays on time."""
    rows = expected_collections(database, at=moment, within_days=within_days)
    report_table(
        ctx,
        rows,
        FORECAST_COLUMNS,
        target=target,
        empty="nothing to collect",
        footer=lambda rows: f"\nexpected {sum(row['expected_cents'] for row in rows)} cents",
    )
