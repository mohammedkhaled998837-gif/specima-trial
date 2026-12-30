"""The credits report: what was given back in a window, and why.

Its own module for the same reason the other report commands have theirs: this question -
what left without cash moving - is not the question the revenue or the cash-flow report
answers.
"""

from collections.abc import Mapping, Sequence
from typing import Any

from specima.cli.support import (
    ReportSpec,
    moment_report,
    summed_footer,
    window_report,
    without_client,
)
from specima.store.credit_cover import credit_cover
from specima.store.credit_note_age import credit_note_age
from specima.store.credit_pace import credit_pace
from specima.store.credit_report import credit_notes_in_window
from specima.store.credit_share import credit_share

CREDIT_COLUMNS = ("issued_on", "number", "client", "invoice", "reason", "amount_cents")


_total = summed_footer("amount_cents", "credited")


report_credits = window_report(
    ReportSpec(
        "credits",
        credit_notes_in_window,
        CREDIT_COLUMNS,
        "nothing credited in this window",
        "Credit notes issued in a window, with what each reversed and why.",
        "Write the list here as a delimited file for the accountant.",
        footer=_total,
        client_help="Only this client's credits.",
    )
)


SHARE_COLUMNS = (
    "client",
    "name",
    "quarter",
    "invoiced_cents",
    "notes",
    "credited_cents",
    "credited_bp",
)

report_credit_share = window_report(
    ReportSpec(
        "credit-share",
        credit_share,
        SHARE_COLUMNS,
        "no credit note was issued in this window",
        "What share of each account's quarter came back as a credit note.",
        "Write the shares here as a delimited file.",
        client_help="Only this client's credit notes.",
    )
)


AGE_COLUMNS = ("client", "name", "notes", "mean_days", "worst_days")

report_credit_note_age = window_report(
    ReportSpec(
        "credit-note-age",
        credit_note_age,
        AGE_COLUMNS,
        "no credit note was issued in this window",
        "How long after the invoice each account's corrections arrived.",
        "Write the accounts here as a delimited file.",
        client_help="Only this client's credit notes.",
    )
)


COVER_COLUMNS = ("client", "name", "credit_cents", "billed_cents", "window_days", "cover_days")


def _held_total(rows: Sequence[Mapping[str, Any]]) -> str:
    """The money held across the clients listed, as one line under the table."""
    held = sum(int(row["credit_cents"]) for row in rows)
    return f"{held} cents held across {len(rows)} clients"


report_credit_cover = moment_report(
    ReportSpec(
        "credit-cover",
        credit_cover,
        COVER_COLUMNS,
        "no client is holding credit",
        "How many days of their own billing each client's credit would cover.",
        "Write the clients here as a delimited file.",
        footer=_held_total,
        client_help="Only this client.",
    ),
    days=90,
)


PACE_COLUMNS = (
    "month",
    "prior_month",
    "notes",
    "credited_cents",
    "prior_notes",
    "prior_cents",
    "change_cents",
    "change_bp",
)

report_credit_pace = window_report(
    ReportSpec(
        "credit-pace",
        without_client(credit_pace),
        PACE_COLUMNS,
        "nothing was credited in this window",
        "Each month's credit notes against the same month a year earlier.",
        "Write the months here as a delimited file.",
        footer=summed_footer("credited_cents", "cents credited", "months"),
    ),
    with_client=False,
)
