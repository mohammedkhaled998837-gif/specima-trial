"""The retention reports: the disposal list and what it adds up to.

Its own module because it answers a question about the store rather than about the bench or
the ledger, and because the list is read standing in front of the shelves.
"""

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import click

from specima.cli.support import command_scope, out_option, report_table
from specima.store.db import Database
from specima.store.retention import (
    DEFAULT_RETENTION_DAYS,
    retention_by_matrix,
    retention_due,
    store_load,
)

CLIENT_HELP = "Account code of the client."
DAYS_HELP = "Days a sample is kept after it arrives."
AT_HELP = "Day to judge the retention at, YYYY-MM-DD."

RETENTION_COLUMNS = (
    "sample",
    "client",
    "matrix",
    "status",
    "received_on",
    "days_held",
    "due_on",
)

MATRIX_COLUMNS = ("matrix", "samples", "oldest_days", "oldest")


def _past_retention(rows: Sequence[Mapping[str, Any]]) -> str:
    """How many samples are past their retention, from the list or from the piles.

    The list has one row per sample; the summary has one row per matrix with the count in it.
    One footer reads whichever it is given, so the two commands end with the same sentence.
    """
    if rows and "samples" in rows[0]:
        total = sum(int(str(row["samples"])) for row in rows)
    else:
        total = len(rows)
    return f"\n{total} samples past their retention"


@click.command("retention")
@click.option("--at", "moment", required=True, help=AT_HELP)
@click.option("--days", "days", default=DEFAULT_RETENTION_DAYS, show_default=True, help=DAYS_HELP)
@click.option("--client", "client_code", default=None, help=CLIENT_HELP)
@out_option("Write the disposal list here as a delimited file.")
@command_scope(write=False)
def report_retention(
    ctx: click.Context,
    database: Database,
    moment: str,
    days: int,
    client_code: str | None,
    target: Path | None,
) -> None:
    """Samples still on the shelf past their retention period, the oldest first."""
    rows = retention_due(database, at=moment, days=days, client_code=client_code)
    report_table(
        ctx,
        rows,
        RETENTION_COLUMNS,
        target=target,
        empty="nothing is past its retention",
        footer=_past_retention,
    )


@click.command("retention-summary")
@click.option("--at", "moment", required=True, help=AT_HELP)
@click.option("--days", "days", default=DEFAULT_RETENTION_DAYS, show_default=True, help=DAYS_HELP)
@click.option("--client", "client_code", default=None, help=CLIENT_HELP)
@out_option("Write the piles here as a delimited file.")
@command_scope(write=False)
def report_retention_summary(
    ctx: click.Context,
    database: Database,
    moment: str,
    days: int,
    client_code: str | None,
    target: Path | None,
) -> None:
    """The disposal list per matrix, the largest pile first."""
    rows = retention_by_matrix(database, at=moment, days=days, client_code=client_code)
    report_table(
        ctx,
        rows,
        MATRIX_COLUMNS,
        target=target,
        empty="nothing is past its retention",
        footer=_past_retention,
    )


LOAD_COLUMNS = ("matrix", "held", "due", "due_soon", "oldest_days")


@click.command("store-load")
@click.option("--at", "moment", required=True, help=AT_HELP)
@click.option("--days", "days", default=DEFAULT_RETENTION_DAYS, show_default=True, help=DAYS_HELP)
@click.option(
    "--horizon",
    "horizon_days",
    default=7,
    show_default=True,
    help="Days ahead to look for samples that become due.",
)
@out_option("Write the shelves here as a delimited file.")
@command_scope(write=False)
def report_store_load(
    ctx: click.Context,
    database: Database,
    moment: str,
    days: int,
    horizon_days: int,
    target: Path | None,
) -> None:
    """What the store holds per matrix, and what falls due inside the horizon."""
    rows = store_load(database, at=moment, days=days, horizon_days=horizon_days)
    report_table(
        ctx,
        rows,
        LOAD_COLUMNS,
        target=target,
        empty="the store is empty",
        footer=lambda rows: f"\n{sum(int(str(row['held'])) for row in rows)} samples held",
    )
