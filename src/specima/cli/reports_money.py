"""Money reports: what a client owed, what came in, and what it comes to.

These are the reports an accountant asks for, kept apart from the operational ones
(`cli/reports.py`) for the same reason the store is split by aggregate: a module
that answers two different questions grows past the size a reader can hold, and
the p90 file size is a real signal rather than a style rule.
"""

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import click

from specima.cli.support import (
    ReportSpec,
    command_scope,
    moment_report,
    out_option,
    report_table,
    summed_footer,
    window_report,
    without_client,
)
from specima.store.client_balance import client_balance
from specima.store.credit_limit import credit_headroom
from specima.store.db import Database
from specima.store.invoice_fate import invoice_fate
from specima.store.invoice_size import invoice_size
from specima.store.late_fee_candidates import late_fee_candidates
from specima.store.money_days import movement_report
from specima.store.money_reports import (
    aging,
    client_credit,
    credit_age,
    receivables,
    writeoff_candidates,
)
from specima.store.part_payment import part_payments
from specima.store.price_gap import price_gap
from specima.store.receivable_trend import receivable_trend
from specima.store.revenue_reports import revenue_by_client, revenue_by_month, revenue_by_quarter
from specima.store.unapplied_age import unapplied_by_client
from specima.store.unbilled import unbilled_tests, unbilled_work
from specima.store.unbilled_age import unbilled_age
from specima.store.unbilled_method import unbilled_by_method
from specima.store.unbilled_trend import unbilled_trend

CLIENT_HELP = "Account code of the client."

REVENUE_FIGURES = (
    "invoices",
    "net_cents",
    "tax_cents",
    "total_cents",
    "paid_cents",
    "credited_cents",
)

REVENUE_COLUMNS = ("client", "name", *REVENUE_FIGURES, "outstanding_cents")


report_movements = window_report(
    ReportSpec(
        "movements",
        movement_report,
        (
            "day",
            "client",
            "kind",
            "document",
            "invoice",
            "net_cents",
            "tax_cents",
            "charge_cents",
            "applied_cents",
            "cash_cents",
        ),
        "no money moved",
        "List charges, receipts and allocations on their own days.",
        "Write the journal here as a delimited file.",
        client_help="Only this account.",
    )
)


report_aging = moment_report(
    ReportSpec(
        "aging",
        aging,
        ("bucket", "outstanding_cents"),
        "nothing outstanding",
        "Outstanding invoices by how long they have been due.",
        "Write the buckets here as a delimited file.",
        client_help="Only this client's debt.",
    )
)

report_receivables = moment_report(
    ReportSpec(
        "receivables",
        receivables,
        ("client", "name", "invoices", "oldest_due", "outstanding_cents"),
        "nothing owed on that date",
        "What each client owed on a day.",
        "Write the balances here as a delimited file.",
        client_help="Only this client's balance.",
    )
)

report_revenue = window_report(
    ReportSpec(
        "revenue",
        without_client(revenue_by_client),
        REVENUE_COLUMNS,
        "no invoices issued in this window",
        "What each client was invoiced, paid and still owes for a window.",
        "Write the table here as a delimited file.",
    ),
    with_client=False,
)

report_client_credit = moment_report(
    ReportSpec(
        "client-credit",
        client_credit,
        ("client", "name", "payments", "oldest_on", "credit_cents"),
        "no client is holding credit on that date",
        "Money each client is holding with us: received, and no invoice has claimed it.",
        "Write the table here as a delimited file.",
        client_help="Only this client's credit.",
    )
)


INSTRUMENT_USAGE_COLUMNS = (
    "instrument",
    "name",
    "status",
    "calibration_due_on",
    "runs",
    "tests",
    "controls",
)


WRITEOFF_COLUMNS = (
    "invoice",
    "client",
    "due_date",
    "days_late",
    "outstanding_cents",
    "last_reminder_on",
)


@click.command("writeoff-candidates")
@click.option("--at", "moment", required=True, help="The day to read the book on, YYYY-MM-DD.")
@click.option(
    "--min-days",
    default=90,
    show_default=True,
    type=int,
    help="Days late before an invoice is a candidate.",
)
@click.option("--client", "client_code", default=None, help="Only this client's invoices.")
@out_option("Write the list here as a delimited file.")
@command_scope(write=False)
def report_writeoff_candidates(
    ctx: click.Context,
    database: Database,
    moment: str,
    min_days: int,
    client_code: str | None,
    target: Path | None,
) -> None:
    """The invoices overdue long enough that the office should decide about them."""
    rows = writeoff_candidates(database, at=moment, min_days=min_days, client_code=client_code)
    report_table(
        ctx,
        rows,
        WRITEOFF_COLUMNS,
        target=target,
        empty="nothing overdue long enough",
        footer=lambda rows: (
            f"\n{sum(row['outstanding_cents'] for row in rows)} cents across {len(rows)} invoices"
        ),
    )


_credit_age_total = summed_footer("unapplied_cents", "cents held in all")


BALANCE_COLUMNS = (
    "client",
    "name",
    "status",
    "invoiced_cents",
    "credited_cents",
    "received_cents",
    "outstanding_cents",
    "unapplied_cents",
    "settled_bp",
)


def _balance_footer(rows: Sequence[Mapping[str, Any]]) -> str:
    """The book's owed and unapplied totals, so the table can be tied to the ledger."""
    outstanding = sum(int(str(row["outstanding_cents"])) for row in rows)
    unapplied = sum(int(str(row["unapplied_cents"])) for row in rows)
    return f"{outstanding} cents owed, {unapplied} cents unapplied"


report_client_balance = moment_report(
    ReportSpec(
        "client-balance",
        client_balance,
        BALANCE_COLUMNS,
        "no client on file",
        "Where every account stands on one day: billed, credited, received, owed, unapplied.",
        "Write the balances here as a delimited file.",
        footer=_balance_footer,
        client_help="Only this client's balance.",
    )
)


report_price_gap = moment_report(
    ReportSpec(
        "price-gap",
        price_gap,
        (
            "client",
            "name",
            "items",
            "catalog_cents",
            "negotiated_cents",
            "gap_bp",
            "below_catalog",
            "since",
            "days_in_force",
        ),
        "no negotiated price is in force on that date",
        "What each account pays against the catalog, and how long that price has stood.",
        "Write the price gaps here as a delimited file.",
        client_help="Only this client's negotiated prices.",
    )
)


report_credit_age = moment_report(
    ReportSpec(
        "credit-age",
        credit_age,
        ("bucket", "payments", "unapplied_cents"),
        "no client is holding credit on that date",
        "How long each client's unapplied money has been sitting with us.",
        "Write the buckets here as a delimited file.",
        footer=_credit_age_total,
        client_help="Only this client's credit.",
    )
)


_revenue_month_total = summed_footer("total_cents", "cents invoiced", "months")


report_revenue_month = window_report(
    ReportSpec(
        "revenue-month",
        without_client(revenue_by_month),
        ("month", *REVENUE_FIGURES, "outstanding_cents"),
        "no invoices issued in this window",
        "Invoiced, credited and still owed, month by month.",
        "Write the months here as a delimited file.",
        footer=_revenue_month_total,
    ),
    with_client=False,
)


report_revenue_quarter = window_report(
    ReportSpec(
        "revenue-quarter",
        without_client(revenue_by_quarter),
        ("quarter", *REVENUE_FIGURES, "outstanding_cents"),
        "no invoices issued in this window",
        "Invoiced, credited and still owed, quarter by quarter.",
        "Write the quarters here as a delimited file.",
        footer=summed_footer("total_cents", "cents invoiced", "quarters"),
    ),
    with_client=False,
)


PART_COLUMNS = (
    "month",
    "client",
    "name",
    "invoices",
    "part_paid",
    "payments",
    "part_bp",
    "payments_per_invoice_bp",
)

report_part_payments = window_report(
    ReportSpec(
        "part-payments",
        without_client(part_payments),
        PART_COLUMNS,
        "nothing was invoiced in this window",
        "Invoices settled in more than one payment, month by month.",
        "Write the months here as a delimited file.",
        footer=summed_footer("part_paid", "invoices paid in pieces", "client-months"),
    ),
    with_client=False,
)


HEADROOM_COLUMNS = (
    "client",
    "name",
    "limit_cents",
    "exposure_cents",
    "headroom_cents",
    "over_cents",
    "used_bp",
    "state",
)


@click.command("credit-headroom")
@click.option("--at", "moment", required=True, help="The day to read the ceilings on, YYYY-MM-DD.")
@click.option(
    "--breached",
    "only_breached",
    is_flag=True,
    help="Only the accounts already past their ceiling.",
)
@out_option("Write the accounts here as a delimited file for the credit controller.")
@command_scope(write=False)
def report_credit_headroom(
    ctx: click.Context, database: Database, moment: str, only_breached: bool, target: Path | None
) -> None:
    """How much room each account has left under its ceiling, the breached ones first."""
    rows = credit_headroom(database, at=moment, only_breached=only_breached)
    report_table(
        ctx,
        rows,
        HEADROOM_COLUMNS,
        target=target,
        empty="no account has a credit ceiling",
        footer=_headroom_footer,
    )


def _headroom_footer(rows: Sequence[Mapping[str, Any]]) -> str:
    """How many accounts are past their ceiling and what the overage comes to."""
    over = [row for row in rows if int(str(row["over_cents"])) > 0]
    total = sum(int(str(row["over_cents"])) for row in over)
    return f"\n{len(over)} accounts over their ceiling, {total} cents past"


UNAPPLIED_BY_CLIENT_COLUMNS = (
    "client",
    "payments",
    "unapplied_cents",
    "oldest_days",
    "newest_days",
)


@click.command("unapplied-by-client")
@click.option("--at", "moment", required=True, help="The day to read the ledger on, YYYY-MM-DD.")
@click.option("--client", "client_code", default=None, help="Only this client's money.")
@click.option(
    "--min-days",
    "min_days",
    default=0,
    show_default=True,
    help="Only accounts whose oldest unapplied money is at least this old.",
)
@out_option("Write the accounts here as a delimited file for the credit controller.")
@command_scope(write=False)
def report_unapplied_by_client(
    ctx: click.Context,
    database: Database,
    moment: str,
    client_code: str | None,
    min_days: int,
    target: Path | None,
) -> None:
    """Money that arrived and no invoice has claimed, added up per account."""
    rows = unapplied_by_client(database, at=moment, client_code=client_code, min_days=min_days)
    report_table(
        ctx,
        rows,
        UNAPPLIED_BY_CLIENT_COLUMNS,
        target=target,
        empty="no unapplied money on the day",
        footer=_unapplied_footer,
    )


def _unapplied_footer(rows: Sequence[Mapping[str, Any]]) -> str:
    """How much money is unapplied across the accounts on the list."""
    total = sum(int(str(row["unapplied_cents"])) for row in rows)
    return f"\n{total} cents unapplied across {len(rows)} accounts"


UNBILLED_COLUMNS = ("client", "name", "tests", "value_cents", "oldest_release", "oldest_days")
UNBILLED_TEST_COLUMNS = ("test", "sample", "client", "method", "released_on", "days", "price_cents")


@click.command("unbilled")
@click.option("--at", "moment", required=True, help="The day to read the work on, YYYY-MM-DD.")
@click.option("--client", "client_code", default=None, help="Only this client's work.")
@click.option(
    "--detail",
    "detail",
    is_flag=True,
    help="One row per released test instead of one per account.",
)
@out_option("Write the accounts here as a delimited file for the billing run.")
@command_scope(write=False)
def report_unbilled(
    ctx: click.Context,
    database: Database,
    moment: str,
    client_code: str | None,
    detail: bool,
    target: Path | None,
) -> None:
    """Released work that no invoice has claimed, and what it is worth."""
    if detail:
        tests = unbilled_tests(database, at=moment, client_code=client_code)
        report_table(
            ctx,
            tests,
            UNBILLED_TEST_COLUMNS,
            target=target,
            empty="every released test is on an invoice",
            footer=_unbilled_test_footer,
        )
        return
    rows = unbilled_work(database, at=moment, client_code=client_code)
    report_table(
        ctx,
        rows,
        UNBILLED_COLUMNS,
        target=target,
        empty="every released test is on an invoice",
        footer=_unbilled_footer,
    )


def _unbilled_footer(rows: Sequence[Mapping[str, Any]]) -> str:
    """How much money is finished and unbilled."""
    value = sum(int(str(row["value_cents"])) for row in rows)
    tests = sum(int(str(row["tests"])) for row in rows)
    return f"\n{tests} released tests worth {value} cents are on no invoice"


FEE_CANDIDATE_COLUMNS = ("client", "name", "invoices", "owed_cents", "oldest_due", "worst_days")


@click.command("late-fee-candidates")
@click.option("--at", "moment", required=True, help="The day to judge lateness on, YYYY-MM-DD.")
@click.option("--client", "client_code", default=None, help="Only this client's invoices.")
@out_option("Write the accounts here as a delimited file.")
@command_scope(write=False)
def report_late_fee_candidates(
    ctx: click.Context,
    database: Database,
    moment: str,
    client_code: str | None,
    target: Path | None,
) -> None:
    """Late unpaid invoices that no late fee has been charged on."""
    rows = late_fee_candidates(database, at=moment, client_code=client_code)
    report_table(
        ctx,
        rows,
        FEE_CANDIDATE_COLUMNS,
        target=target,
        empty="every late invoice has been charged",
        footer=_fee_candidate_footer,
    )


def _fee_candidate_footer(rows: Sequence[Mapping[str, Any]]) -> str:
    """How much money is late and unchased by a fee."""
    owed = sum(int(str(row["owed_cents"])) for row in rows)
    invoices = sum(int(str(row["invoices"])) for row in rows)
    return f"\n{invoices} late invoices, {owed} cents owed, no fee charged"


def _unbilled_test_footer(rows: Sequence[Mapping[str, Any]]) -> str:
    """How many tests are on the detail list and what they come to."""
    value = sum(int(str(row["price_cents"])) for row in rows)
    return f"\n{len(rows)} tests worth {value} cents are on no invoice"


report_invoice_size = window_report(
    ReportSpec(
        "invoice-size",
        without_client(invoice_size),
        ("month", "bucket", "invoices", "total_cents", "share_bp"),
        "no invoice was issued in this window",
        "How the invoice book is shaped: counts and value per size band, month by month.",
        "Write the bands here as a delimited file.",
    ),
    with_client=False,
)


report_unbilled_method = moment_report(
    ReportSpec(
        "unbilled-by-method",
        unbilled_by_method,
        ("method", "name", "tests", "value_cents", "oldest_release", "oldest_days"),
        "every released test is on an invoice",
        "Finished work no invoice has claimed, grouped by the method that produced it.",
        "Write the methods here as a delimited file.",
        client_help="Only this client's unbilled work.",
    )
)


report_unbilled_age = moment_report(
    ReportSpec(
        "unbilled-age",
        unbilled_age,
        ("band", "tests", "value_cents", "oldest_days", "share_bp"),
        "every released test is on an invoice",
        "The unbilled money banded by how long it has waited, oldest band last.",
        "Write the bands here as a delimited file.",
        client_help="Only this client's unbilled work.",
    )
)


report_invoice_fate = window_report(
    ReportSpec(
        "invoice-fate",
        invoice_fate,
        ("month", "fate", "invoices", "value_cents", "share_bp"),
        "no invoice was issued in this window",
        "What became of each month's invoices: paid, part paid, open, voided, written off.",
        "Write the outcomes here as a delimited file.",
    )
)


TREND_COLUMNS = ("month", "clients", "tests", "value_cents", "change_cents", "change_bp")

report_unbilled_trend = moment_report(
    ReportSpec(
        "unbilled-trend",
        unbilled_trend,
        TREND_COLUMNS,
        "nothing is unbilled",
        "The unbilled pile at each month end, with the change on the month before.",
        "Write the months here as a delimited file.",
        footer=summed_footer("value_cents", "cents unbilled", "months"),
        client_help="Only this client's work.",
    ),
    days=6,
    window_key="months",
    help_text="Months of month-ends to read back from the day.",
)


RECEIVABLE_TREND_COLUMNS = (
    "month",
    "invoices",
    "overdue",
    "outstanding_cents",
    "change_cents",
    "change_bp",
)

report_receivable_trend = moment_report(
    ReportSpec(
        "receivable-trend",
        receivable_trend,
        RECEIVABLE_TREND_COLUMNS,
        "nothing is owed",
        "The money still owed at each month end, with the change on the month before.",
        "Write the months here as a delimited file.",
        footer=summed_footer("outstanding_cents", "cents owed", "months"),
        client_help="Only this client's invoices.",
    ),
    days=6,
    window_key="months",
    help_text="Months of month-ends to read back from the day.",
)
