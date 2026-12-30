"""The revenue mix: which methods and which kinds of line earn the money.

Read by whoever decides what to quote and what to buy an instrument for, which is why the two
commands sit together and apart from the client reports.
"""

from pathlib import Path

import click

from specima.cli.support import (
    ReportSpec,
    command_scope,
    largest_share_footer,
    out_option,
    report_table,
    summed_footer,
    window_report,
    without_client,
)
from specima.errors import InputError
from specima.store.bench_value import bench_value
from specima.store.db import Database
from specima.store.revenue_mix import revenue_by_kind, revenue_by_method
from specima.store.rush import rush_share
from specima.store.rush_pace import rush_pace
from specima.store.rush_revenue import rush_revenue

METHOD_COLUMNS = ("method", "name", "lines", "tests", "amount_cents", "share_bp")
KIND_COLUMNS = ("kind", "lines", "amount_cents", "share_bp")


report_revenue_by_kind = window_report(
    ReportSpec(
        "revenue-kind",
        without_client(revenue_by_kind),
        KIND_COLUMNS,
        "nothing was billed in this window",
        "What each kind of line came to: the tests, the rush, the surcharge, the credit.",
        "Write the kinds here as a delimited file.",
        footer=largest_share_footer("rows"),
    ),
    with_client=False,
)


@click.command("revenue-method")
@click.option("--from", "since", required=True, help="First instant of the window, ISO 8601.")
@click.option("--to", "until", required=True, help="Last instant of the window, ISO 8601.")
@click.option("--top", "top", default=None, type=int, help="Only the first methods, largest first.")
@out_option("Write the methods here as a delimited file.")
@command_scope(write=False)
def report_revenue_method(
    ctx: click.Context,
    database: Database,
    since: str,
    until: str,
    top: int | None,
    target: Path | None,
) -> None:
    """What each method was billed in a window, largest first, with its share."""
    if top is not None and top < 1:
        raise InputError("the top must be at least one", value=top)
    rows = revenue_by_method(database, since=since, until=until, top=top)
    report_table(
        ctx,
        rows,
        METHOD_COLUMNS,
        target=target,
        empty="nothing was billed in this window",
        footer=largest_share_footer("rows"),
    )


RUSH_COLUMNS = ("month", "client", "name", "tests", "rush_tests", "rush_bp", "rush_value_bp")

report_rush_share = window_report(
    ReportSpec(
        "rush-share",
        without_client(rush_share),
        RUSH_COLUMNS,
        "nothing was ordered in this window",
        "How much of each client's work is rush, by count and by value.",
        "Write the months here as a delimited file.",
        footer=summed_footer("rush_tests", "rush tests", "client-months"),
    ),
    with_client=False,
)


RUSH_COLUMNS = ("client", "name", "month", "base_cents", "rush_cents", "billed_cents", "rush_bp")

report_rush_revenue = window_report(
    ReportSpec(
        "rush-revenue",
        rush_revenue,
        RUSH_COLUMNS,
        "no invoice was issued in this window",
        "What the rush surcharge was worth, per account and month.",
        "Write the months here as a delimited file.",
        client_help="Only this client's invoices.",
    )
)


BENCH_COLUMNS = (
    "method",
    "name",
    "tests",
    "released",
    "mean_minutes",
    "billed_cents",
    "per_hour_cents",
)

report_bench_value = window_report(
    ReportSpec(
        "bench-value",
        without_client(bench_value),
        BENCH_COLUMNS,
        "nothing was billed in this window",
        "What an hour of each method's bench time earns.",
        "Write the methods here as a delimited file.",
    ),
    with_client=False,
)


RUSH_PACE_COLUMNS = (
    "month",
    "prior_month",
    "rush_cents",
    "billed_cents",
    "share_bp",
    "prior_cents",
    "change_cents",
    "change_bp",
)

report_rush_pace = window_report(
    ReportSpec(
        "rush-pace",
        rush_pace,
        RUSH_PACE_COLUMNS,
        "no rush work was billed in this window",
        "The rush premium month by month against the same month a year earlier.",
        "Write the months here as a delimited file.",
        footer=summed_footer("rush_cents", "cents of premium", "months"),
        client_help="Only this client's rush work.",
    )
)
