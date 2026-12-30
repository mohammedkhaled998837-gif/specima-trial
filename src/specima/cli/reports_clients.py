"""The client reports: who is still buying and who has gone quiet.

Read by whoever decides where the next visit goes, which is why it is a list of accounts rather
than a revenue figure.
"""

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import click

from specima.cli.support import (
    ReportSpec,
    command_scope,
    out_option,
    report_table,
    summed_footer,
    window_report,
)
from specima.store.client_growth import client_growth
from specima.store.client_lifetime import client_lifetime
from specima.store.client_price import client_price
from specima.store.contact_coverage import contact_coverage
from specima.store.db import Database
from specima.store.effort_share import effort_share
from specima.store.price_index import price_index
from specima.store.site_effort import site_effort
from specima.store.site_revenue import site_revenue
from specima.store.stopped_clients import stopped_clients

LIFETIME_COLUMNS = (
    "client",
    "name",
    "invoices",
    "first_on",
    "last_on",
    "months_active",
    "total_cents",
    "days_quiet",
    "state",
)


def _quiet_count(rows: Sequence[Mapping[str, Any]]) -> str:
    quiet = sum(1 for row in rows if row["state"] == "quiet")
    return f"\n{quiet} of them quiet"


@click.command("client-lifetime")
@click.option("--at", "moment", required=True, help="Day to judge silence at, YYYY-MM-DD.")
@click.option(
    "--quiet-months",
    "quiet_months",
    default=6,
    show_default=True,
    type=int,
    help="Months without an invoice before an account is called quiet.",
)
@out_option("Write the accounts here as a delimited file.")
@command_scope(write=False)
def report_client_lifetime(
    ctx: click.Context,
    database: Database,
    moment: str,
    quiet_months: int,
    target: Path | None,
) -> None:
    """Every client that has been invoiced, and how long it has been quiet."""
    rows = client_lifetime(database, at=moment, quiet_months=quiet_months)
    report_table(
        ctx,
        rows,
        LIFETIME_COLUMNS,
        target=target,
        empty="no client has been invoiced yet",
        footer=_quiet_count,
    )


COVERAGE_COLUMNS = ("client", "name", "contacts", "reachable", "first_call", "invoiced_cents")


@click.command("contact-coverage")
@out_option("Write the accounts here as a delimited file.")
@command_scope(write=False)
def report_contact_coverage(ctx: click.Context, database: Database, target: Path | None) -> None:
    """Which accounts nobody can ring, the biggest account first."""
    report_table(
        ctx,
        contact_coverage(database),
        COVERAGE_COLUMNS,
        target=target,
        empty="no clients on file",
        footer=_nobody_footer,
    )


def _nobody_footer(rows: Sequence[Mapping[str, Any]]) -> str:
    """How many of the accounts on the list have nobody to ring."""
    unringable = sum(1 for row in rows if row["contacts"] == 0)
    return f"\n{unringable} accounts with nobody to ring"


STOPPED_COLUMNS = ("client", "name", "status", "stopped_on", "open_invoices", "owed_cents")


@click.command("stopped-clients")
@out_option("Write the accounts here as a delimited file.")
@command_scope(write=False)
def report_stopped_clients(ctx: click.Context, database: Database, target: Path | None) -> None:
    """The accounts on hold or closed, what they still owe, and since when."""
    report_table(
        ctx,
        stopped_clients(database),
        STOPPED_COLUMNS,
        target=target,
        empty="no client account is stopped",
        footer=_stopped_footer,
    )


def _stopped_footer(rows: Sequence[Mapping[str, Any]]) -> str:
    """How much the stopped accounts still owe between them."""
    return f"\n{sum(int(str(row['owed_cents'])) for row in rows)} cents owed by stopped accounts"


PRICE_COLUMNS = ("month", "client", "name", "tests", "ordered_cents", "rush_tests", "mean_cents")

report_client_price = window_report(
    ReportSpec(
        "client-price",
        client_price,
        PRICE_COLUMNS,
        "nothing was ordered in this window",
        "What each client pays per test, month by month.",
        "Write the months here as a delimited file.",
        footer=summed_footer("tests", "tests ordered", "client-months"),
        client_help="Only this client's work.",
    )
)


GROWTH_COLUMNS = ("client", "name", "quarter", "invoiced_cents", "previous_cents", "change_bp")

report_client_growth = window_report(
    ReportSpec(
        "client-growth",
        client_growth,
        GROWTH_COLUMNS,
        "no invoice was issued in this window",
        "How each account's billing moved from one quarter to the next.",
        "Write the quarters here as a delimited file.",
        client_help="Only this client's quarters.",
    )
)


SITE_REVENUE_COLUMNS = ("client", "name", "site", "site_name", "year", "samples", "billed_cents")

report_site_revenue = window_report(
    ReportSpec(
        "site-revenue",
        site_revenue,
        SITE_REVENUE_COLUMNS,
        "no site was billed in this window",
        "What each monitoring site was billed, year by year.",
        "Write the sites here as a delimited file.",
        client_help="Only this client's sites.",
    )
)


PRICE_INDEX_COLUMNS = (
    "client",
    "name",
    "year",
    "tests",
    "value_cents",
    "per_test_cents",
    "previous_year",
    "change_bp",
)

report_price_index = window_report(
    ReportSpec(
        "price-index",
        price_index,
        PRICE_INDEX_COLUMNS,
        "no work was ordered in this window",
        "What an average test costs each client, year by year.",
        "Write the clients here as a delimited file.",
        client_help="Only this client's work.",
    )
)


EFFORT_COLUMNS = (
    "client",
    "name",
    "tests",
    "tests_share_bp",
    "billed_cents",
    "revenue_share_bp",
    "gap_bp",
)

report_effort_share = window_report(
    ReportSpec(
        "effort-share",
        effort_share,
        EFFORT_COLUMNS,
        "no work was ordered in this window",
        "Each client's share of the bench against their share of the bill.",
        "Write the clients here as a delimited file.",
        client_help="Only this client's row.",
    )
)


SITE_EFFORT_COLUMNS = (
    "client",
    "site",
    "name",
    "samples",
    "samples_share_bp",
    "billed_cents",
    "revenue_share_bp",
    "gap_bp",
)

report_site_effort = window_report(
    ReportSpec(
        "site-effort",
        site_effort,
        SITE_EFFORT_COLUMNS,
        "no site sent anything in this window",
        "Each monitoring site's share of the intake against its share of the bill.",
        "Write the sites here as a delimited file.",
        client_help="Only this client's sites.",
    )
)
