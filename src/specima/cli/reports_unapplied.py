"""The age of the money the office is sitting on.

Its own module for the same reason the other report commands have theirs: how long a
client's credit has been waiting is the question that gets it applied, and it is not the
question the unapplied list answers on its own.
"""

from pathlib import Path

import click

from specima.cli.support import (
    ReportSpec,
    command_scope,
    out_option,
    report_table,
    window_report,
)
from specima.store.application_lag import application_lag
from specima.store.db import Database
from specima.store.unapplied_age import unapplied_with_age

UNAPPLIED_COLUMNS = ("client", "reference", "received_on", "method", "days_held", "unapplied_cents")


@click.command("unapplied-age")
@click.option("--at", "moment", required=True, help="The day to read the money on, YYYY-MM-DD.")
@click.option("--client", "client_code", default=None, help="Only this client's payments.")
@out_option("Write the list here as a delimited file for the office.")
@command_scope(write=False)
def report_unapplied_age(
    ctx: click.Context,
    database: Database,
    moment: str,
    client_code: str | None,
    target: Path | None,
) -> None:
    """Unapplied money, oldest first, with how many days each payment has been waiting."""
    rows = unapplied_with_age(database, at=moment, client_code=client_code)
    report_table(
        ctx,
        rows,
        UNAPPLIED_COLUMNS,
        target=target,
        empty="nothing unapplied on this day",
        footer=lambda rows: (
            f"\n{sum(row['unapplied_cents'] for row in rows)} cents held,"
            f" oldest {rows[0]['days_held']} days"
        ),
    )


LAG_COLUMNS = ("client", "name", "payments", "applied", "mean_days", "worst_days")

report_application_lag = window_report(
    ReportSpec(
        "application-lag",
        application_lag,
        LAG_COLUMNS,
        "no money was received in this window",
        "How long money sits before anyone applies it to an invoice, per account.",
        "Write the accounts here as a delimited file.",
        client_help="Only this client's payments.",
    )
)
