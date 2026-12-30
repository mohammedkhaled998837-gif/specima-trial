"""The credit-usage report: how much of each limit is spoken for.

Read at month end, before the next order is accepted from an account that is already past what
the office said it would carry.
"""

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import click

from specima.cli.support import command_scope, out_option, report_table
from specima.store.credit_usage import credit_usage
from specima.store.db import Database

USAGE_COLUMNS = (
    "client",
    "name",
    "limit_cents",
    "outstanding_cents",
    "used_bp",
    "state",
)


def _over_count(rows: Sequence[Mapping[str, Any]]) -> str:
    over = sum(1 for row in rows if row["state"] == "over")
    near = sum(1 for row in rows if row["state"] == "near")
    return f"\n{over} over their limit, {near} near it"


@click.command("credit-usage")
@click.option("--at", "moment", required=True, help="Day to measure the limits on, YYYY-MM-DD.")
@out_option("Write the limits here as a delimited file.")
@command_scope(write=False)
def report_credit_usage(
    ctx: click.Context, database: Database, moment: str, target: Path | None
) -> None:
    """Each client's credit limit against what it owes on a day."""
    rows = credit_usage(database, at=moment)
    report_table(
        ctx,
        rows,
        USAGE_COLUMNS,
        target=target,
        empty="no client is registered",
        footer=_over_count,
    )
