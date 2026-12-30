"""The cash-flow and collection reports: money in, money billed, month by month.

Its own module for the same reason the other report commands have theirs: the two questions
here - what arrived, and of what was billed how much arrived - are read together and are not
the question the aging buckets answer.
"""

from typing import Any

from specima.cli.support import ReportSpec, window_report, without_client
from specima.store.cashflow import cashflow, collections_by_month

CASHFLOW_COLUMNS = ("month", "invoiced_cents", "credited_cents", "received_cents", "net_cents")
COLLECTION_COLUMNS = ("month", "invoiced_cents", "collected_cents", "rate_bp")


def _cashflow_total(rows: Any) -> str:
    received = sum(row["received_cents"] for row in rows)
    credited = sum(row["credited_cents"] for row in rows)
    return f"\nreceived {received} cents ; credited {credited} cents"


def _collections_total(rows: Any) -> str:
    invoiced = sum(row["invoiced_cents"] for row in rows)
    collected = sum(row["collected_cents"] for row in rows)
    return f"\n{invoiced} cents invoiced, {collected} collected"


report_cashflow = window_report(
    ReportSpec(
        "cashflow",
        without_client(cashflow),
        CASHFLOW_COLUMNS,
        "nothing in this window",
        "Invoiced, credited and received per month.",
        "Write the table here as a delimited file for the month-end pack.",
        footer=_cashflow_total,
    ),
    with_client=False,
)

report_collections = window_report(
    ReportSpec(
        "collections",
        collections_by_month,
        COLLECTION_COLUMNS,
        "nothing billed or collected in this window",
        "Of what was billed each month, how much has been paid.",
        "Write the table here as a delimited file.",
        footer=_collections_total,
        client_help="Only this client's months.",
    )
)
