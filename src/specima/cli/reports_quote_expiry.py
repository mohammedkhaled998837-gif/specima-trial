"""The quote expiry reports: what is about to lapse and what already has.

Read by whoever sends the next reminder, which is why the two lists sit together and apart from
the funnel that counts answers.
"""

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import click

from specima.cli.support import command_scope, out_option, report_table
from specima.store.db import Database
from specima.store.quote_expiry import expiring_quotes, lapsed_quotes

EXPIRY_COLUMNS = (
    "quote",
    "client",
    "name",
    "issued_on",
    "valid_until",
    "days_left",
    "total_cents",
)


def _value_at_stake(rows: Sequence[Mapping[str, Any]]) -> str:
    at_stake = sum(int(row["total_cents"]) for row in rows)
    return f"\n{len(rows)} quotes, {at_stake} cents at stake"


@click.command("quote-expiry")
@click.option("--at", "moment", required=True, help="Day to read the validity at, YYYY-MM-DD.")
@click.option("--days", "days", default=7, show_default=True, type=int, help="Days ahead to look.")
@out_option("Write the quotes here as a delimited file.")
@command_scope(write=False)
def report_quote_expiry(
    ctx: click.Context, database: Database, moment: str, days: int, target: Path | None
) -> None:
    """Quotes still waiting for an answer whose validity closes inside the horizon."""
    rows = expiring_quotes(database, at=moment, days=days)
    report_table(
        ctx,
        rows,
        EXPIRY_COLUMNS,
        target=target,
        empty="nothing lapses inside the horizon",
        footer=_value_at_stake,
    )


@click.command("quote-lapsed")
@click.option("--at", "moment", required=True, help="Day to read the validity at, YYYY-MM-DD.")
@out_option("Write the quotes here as a delimited file.")
@command_scope(write=False)
def report_quote_lapsed(
    ctx: click.Context, database: Database, moment: str, target: Path | None
) -> None:
    """Quotes whose validity passed while they were still marked as sent."""
    rows = lapsed_quotes(database, at=moment)
    report_table(
        ctx,
        rows,
        EXPIRY_COLUMNS,
        target=target,
        empty="nothing has lapsed unanswered",
        footer=_value_at_stake,
    )
