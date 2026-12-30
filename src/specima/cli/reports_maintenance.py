"""The maintenance report: what keeping the instruments working cost, and for how long.

Its own module for the same reason the other report commands have theirs: a command module
is read in one go, and this question - upkeep - is not the question the turnaround or the
money reports answer.
"""

from pathlib import Path

import click

from specima.cli.render import emit_for, table
from specima.cli.support import (
    ReportSpec,
    command_scope,
    emit_table,
    out_option,
    summed_footer,
    window_report,
    without_client,
)
from specima.store.db import Database
from specima.store.instrument_cost import instrument_cost
from specima.store.instrument_cost_pace import instrument_cost_pace
from specima.store.instrument_dependency import instrument_dependency
from specima.store.instrument_idle import instrument_idle
from specima.store.instrument_payback import instrument_payback
from specima.store.instrument_revenue import instrument_revenue
from specima.store.maintenance import maintenance_costs

MAINTENANCE_COLUMNS = (
    "instrument",
    "name",
    "windows",
    "open_windows",
    "days_out_of_service",
    "cost_cents",
)


@click.command("maintenance")
@click.option("--from", "since", required=True, help="First day of the window, YYYY-MM-DD.")
@click.option("--to", "until", required=True, help="Last day of the window, YYYY-MM-DD.")
@out_option("Write the table here as a delimited file for the budget review.")
@command_scope(write=False)
def report_maintenance(
    ctx: click.Context, database: Database, since: str, until: str, target: Path | None
) -> None:
    """What each instrument cost to keep working in a window."""
    rows = maintenance_costs(database, since=since, until=until)
    if target is not None:
        emit_table(ctx, rows, MAINTENANCE_COLUMNS, target=target, empty="nothing in this window")
        return
    text = table(rows, MAINTENANCE_COLUMNS, empty="nothing in this window")
    if rows:
        text += f"\ntotal {sum(row['cost_cents'] for row in rows)} cents"
    emit_for(ctx, rows, text=text)


COST_COLUMNS = ("instrument", "name", "services", "cost_cents", "tests", "cost_per_test_cents")

report_instrument_cost = window_report(
    ReportSpec(
        "instrument-cost",
        without_client(instrument_cost),
        COST_COLUMNS,
        "no instrument is on file",
        "What each instrument costs to keep working, per test it carries.",
        "Write the instruments here as a delimited file.",
    ),
    with_client=False,
)


REVENUE_COLUMNS = ("instrument", "name", "year", "tests", "billed_cents", "per_test_cents")

report_instrument_revenue = window_report(
    ReportSpec(
        "instrument-revenue",
        instrument_revenue,
        REVENUE_COLUMNS,
        "no instrument earned anything in this window",
        "What each instrument earned, year by year, and the price of one test on it.",
        "Write the instruments here as a delimited file for the capital review.",
        client_help="Only the work this client put on the instruments.",
    )
)


PAYBACK_COLUMNS = (
    "instrument",
    "name",
    "tests",
    "cost_cents",
    "earned_cents",
    "net_cents",
    "cover_percent",
)

report_instrument_payback = window_report(
    ReportSpec(
        "instrument-payback",
        without_client(instrument_payback),
        PAYBACK_COLUMNS,
        "no instrument is on file",
        "What each instrument earned against what it cost to keep working.",
        "Write the instruments here as a delimited file for the capital plan.",
    ),
    with_client=False,
)


PACE_COLUMNS = (
    "month",
    "prior_month",
    "windows",
    "cost_cents",
    "prior_windows",
    "prior_cents",
    "change_cents",
    "change_bp",
)

report_instrument_cost_pace = window_report(
    ReportSpec(
        "instrument-cost-pace",
        without_client(instrument_cost_pace),
        PACE_COLUMNS,
        "no instrument was serviced in this window",
        "What keeping the bench alive cost each month, against the same month a year earlier.",
        "Write the months here as a delimited file for the capital plan.",
        footer=summed_footer("cost_cents", "cents spent", "months"),
    ),
    with_client=False,
)


IDLE_COLUMNS = (
    "instrument",
    "name",
    "status",
    "runs",
    "busy_days",
    "down_days",
    "idle_days",
    "window_days",
    "worked_bp",
)

report_instrument_idle = window_report(
    ReportSpec(
        "instrument-idle",
        without_client(instrument_idle),
        IDLE_COLUMNS,
        "no instrument is on file",
        "Days each instrument stood idle in a window, the most idle first.",
        "Write the instruments here as a delimited file for the capital plan.",
        footer=summed_footer("idle_days", "days idle", "instruments"),
    ),
    with_client=False,
)


DEPENDENCY_COLUMNS = (
    "instrument",
    "name",
    "status",
    "methods",
    "method_codes",
    "tests_due",
    "clients",
)


@click.command("instrument-dependency")
@click.option("--at", "moment", required=True, help="The day to read the bench at, YYYY-MM-DD.")
@click.option(
    "--days", "window_days", default=14, show_default=True, type=int, help="How far ahead to look."
)
@out_option("Write the instruments here as a delimited file for the maintenance review.")
@command_scope(write=False)
def report_instrument_dependency(
    ctx: click.Context, database: Database, moment: str, window_days: int, target: Path | None
) -> None:
    """What each instrument carries, and the work promised on it inside the horizon."""
    rows = instrument_dependency(database, at=moment, days=window_days)
    empty = "no instrument is on file"
    emit_table(ctx, rows, DEPENDENCY_COLUMNS, target=target, empty=empty)
