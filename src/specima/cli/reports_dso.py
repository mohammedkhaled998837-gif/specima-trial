"""The days-to-pay report: how long each account took to settle its invoices.

Its own module for the same reason the other report commands have theirs: the collection
question - how long does this client make us wait - is not the question the aging buckets
or the cash-flow report answers.
"""

from specima.cli.support import ReportSpec, summed_footer, window_report
from specima.store.dso import days_to_pay, days_to_pay_by_month
from specima.store.dso_over_terms import dso_over_terms
from specima.store.dso_pace import dso_pace

DSO_COLUMNS = ("client", "name", "settled", "mean_days", "worst_days", "worst_invoice")


_total = summed_footer("settled", "invoices settled", "clients")


report_dso = window_report(
    ReportSpec(
        "dso",
        days_to_pay,
        DSO_COLUMNS,
        "nothing settled in this window",
        "How long each client took to pay the invoices settled in a window.",
        "Write the table here as a delimited file for the credit controller.",
        footer=_total,
        client_help="Only this client's invoices.",
    )
)


_monthly_total = summed_footer("settled", "invoices settled", "months")


report_dso_month = window_report(
    ReportSpec(
        "dso-month",
        days_to_pay_by_month,
        ("month", "settled", "mean_days", "worst_days", "worst_invoice"),
        "nothing settled in this window",
        "How long clients took to pay, month by month.",
        "Write the months here as a delimited file for the credit controller.",
        footer=_monthly_total,
        client_help="Only this client's invoices.",
    )
)


OVER_TERMS_COLUMNS = ("client", "name", "terms_days", "settled", "mean_days_over", "worst_days")

report_dso_over_terms = window_report(
    ReportSpec(
        "dso-over-terms",
        dso_over_terms,
        OVER_TERMS_COLUMNS,
        "no invoice was settled in this window",
        "How far past its own terms each account paid, worst first.",
        "Write the accounts here as a delimited file.",
        client_help="Only this client's invoices.",
    )
)


PACE_COLUMNS = (
    "client",
    "name",
    "settled",
    "mean_days",
    "prior_settled",
    "prior_mean_days",
    "change_days",
)

report_dso_pace = window_report(
    ReportSpec(
        "dso-pace",
        dso_pace,
        PACE_COLUMNS,
        "nothing settled in this window",
        "Whether each account is paying faster than it did a year earlier.",
        "Write the accounts here as a delimited file.",
        client_help="Only this client's invoices.",
    )
)
