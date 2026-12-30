"""The billing timing reports: how long the work waits, and how often the bill is withdrawn.

Kept with the collection reports rather than the revenue ones because both are timing questions,
not totals ones - the money is the same, only later, or not at all.

`billing-lag` says how long a release waited for its invoice; `void-invoices` says how many of the
invoices that went out had to be withdrawn, which is the same hygiene question from the far end.
"""

from specima.cli.support import (
    ReportSpec,
    summed_footer,
    window_report,
    without_client,
)
from specima.store.billing_lag import billing_lag
from specima.store.reasons import void_reasons
from specima.store.void_invoices import void_invoices

LAG_COLUMNS = ("client", "name", "invoices", "mean_days", "worst_days", "worst_invoice")
VOID_COLUMNS = ("month", "invoices", "issued_cents", "voided", "voided_cents", "void_bp")
REASON_COLUMNS = ("month", "reason", "invoices", "voided_cents", "share_bp")

report_billing_lag = window_report(
    ReportSpec(
        "billing-lag",
        billing_lag,
        LAG_COLUMNS,
        "nothing was invoiced in this window",
        "Days from the end of the work to the invoice, per client.",
        "Write the table here as a delimited file for the credit controller.",
        footer=summed_footer("invoices", "invoices measured", "clients"),
        client_help="Only this client's invoices.",
    )
)


report_void_invoices = window_report(
    ReportSpec(
        "void-invoices",
        without_client(void_invoices),
        VOID_COLUMNS,
        "nothing was invoiced in this window",
        "Invoices raised month by month, and how many of them were withdrawn.",
        "Write the months here as a delimited file for the credit controller.",
        footer=summed_footer("voided", "invoices voided", "months"),
    ),
    with_client=False,
)


report_void_reasons = window_report(
    ReportSpec(
        "void-reasons",
        without_client(void_reasons),
        REASON_COLUMNS,
        "nothing was voided in this window",
        "Why invoices were withdrawn, month by month.",
        "Write the reasons here as a delimited file for the credit controller.",
        footer=summed_footer("invoices", "invoices voided", "reasons"),
    ),
    with_client=False,
)
