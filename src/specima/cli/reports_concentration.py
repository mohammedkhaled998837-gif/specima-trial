"""The concentration report: how much of the book one client carries.

Kept apart from the revenue report because it is a risk question rather than an income one,
and because it is read by whoever decides how much work to take from one account.
"""

from pathlib import Path

import click

from specima.cli.support import command_scope, largest_share_footer, out_option, report_table
from specima.store.concentration import client_concentration
from specima.store.db import Database

CONCENTRATION_COLUMNS = (
    "client",
    "name",
    "invoices",
    "total_cents",
    "share_bp",
    "cumulative_bp",
)


@click.command("client-concentration")
@click.option("--from", "since", required=True, help="First instant of the window, ISO 8601.")
@click.option("--to", "until", required=True, help="Last instant of the window, ISO 8601.")
@click.option(
    "--top",
    "top",
    default=None,
    type=int,
    help="Only the first accounts, largest first.",
)
@out_option("Write the shares here as a delimited file.")
@command_scope(write=False)
def report_client_concentration(
    ctx: click.Context,
    database: Database,
    since: str,
    until: str,
    top: int | None,
    target: Path | None,
) -> None:
    """Each client's share of what was invoiced in a window, largest first."""
    rows = client_concentration(database, since=since, until=until, top=top)
    report_table(
        ctx,
        rows,
        CONCENTRATION_COLUMNS,
        target=target,
        empty="nothing was invoiced in this window",
        footer=largest_share_footer("clients"),
    )
