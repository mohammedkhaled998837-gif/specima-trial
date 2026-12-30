"""The receipts reports: what arrived in a window, and how it arrived month by month.

Its own module for the same reason the other report commands have theirs: this is the bank
reconciliation question, and it is not the question the revenue or the cash-flow report
answers.

`receipts` is the window total by method, which is what a reconciliation is done against.
`receipts-month` is the same money split by month, which is what shows the mix changing.
"""

from pathlib import Path

import click

from specima.cli.support import (
    ReportSpec,
    command_scope,
    out_option,
    report_table,
    summed_footer,
    window_report,
    without_client,
)
from specima.store.card_share_pace import card_share_pace
from specima.store.collection_rate import collection_rate
from specima.store.db import Database
from specima.store.payment_mix import payment_mix
from specima.store.payment_receipts import receipts_by_method, receipts_by_month_and_method
from specima.store.receipts_pace import receipts_pace

RECEIPT_COLUMNS = ("method", "payments", "amount_cents")


@click.command("receipts")
@click.option("--from", "since", required=True, help="First day of the window, YYYY-MM-DD.")
@click.option("--to", "until", required=True, help="Last day of the window, YYYY-MM-DD.")
@out_option("Write the table here as a delimited file for the reconciliation.")
@command_scope(write=False)
def report_receipts(
    ctx: click.Context, database: Database, since: str, until: str, target: Path | None
) -> None:
    """Money received in a window, grouped by method."""
    rows = receipts_by_method(database, since=since, until=until)
    report_table(
        ctx,
        rows,
        RECEIPT_COLUMNS,
        target=target,
        empty="nothing received in this window",
        footer=lambda rows: (
            f"\nreceived {sum(row['amount_cents'] for row in rows)} cents"
            f" in {sum(row['payments'] for row in rows)} payments"
        ),
    )


MONTH_METHOD_COLUMNS = ("month", "method", "payments", "amount_cents", "share_bp")

report_receipts_month = window_report(
    ReportSpec(
        "receipts-month",
        without_client(receipts_by_month_and_method),
        MONTH_METHOD_COLUMNS,
        "nothing was received in this window",
        "Money received month by month, and how it arrived.",
        "Write the months here as a delimited file.",
        footer=summed_footer("amount_cents", "received (cents)", "methods"),
    ),
    with_client=False,
)


MIX_COLUMNS = ("client", "name", "quarter", "method", "receipts", "received_cents", "share_bp")

report_payment_mix = window_report(
    ReportSpec(
        "payment-mix",
        payment_mix,
        MIX_COLUMNS,
        "no money was received in this window",
        "How each account pays, quarter by quarter, and each method's share of it.",
        "Write the mix here as a delimited file.",
        client_help="Only this client's receipts.",
    )
)


RATE_COLUMNS = (
    "client",
    "name",
    "quarter",
    "invoices",
    "invoiced_cents",
    "collected_cents",
    "collected_bp",
)

report_collection_rate = window_report(
    ReportSpec(
        "collection-rate",
        collection_rate,
        RATE_COLUMNS,
        "no invoice was issued in this window",
        "How much of each quarter's billing each account actually paid.",
        "Write the quarters here as a delimited file.",
        client_help="Only this client's invoices.",
    )
)


PACE_COLUMNS = (
    "month",
    "prior_month",
    "received_cents",
    "prior_cents",
    "change_cents",
    "change_bp",
)

report_receipts_pace = window_report(
    ReportSpec(
        "receipts-pace",
        without_client(receipts_pace),
        PACE_COLUMNS,
        "nothing was received in this window",
        "Each month's collections against the same month a year earlier.",
        "Write the months here as a delimited file.",
        footer=summed_footer("received_cents", "cents received", "months"),
    ),
    with_client=False,
)


CARD_PACE_COLUMNS = (
    "month",
    "prior_month",
    "receipts",
    "card_cents",
    "share_bp",
    "prior_receipts",
    "prior_share_bp",
    "change_bp",
)

report_card_share_pace = window_report(
    ReportSpec(
        "card-share-pace",
        without_client(card_share_pace),
        CARD_PACE_COLUMNS,
        "nothing was received in this window",
        "The card share of the money each month, against the same month a year earlier.",
        "Write the months here as a delimited file for the acquirer review.",
        footer=summed_footer("card_cents", "cents by card", "months"),
    ),
    with_client=False,
)
