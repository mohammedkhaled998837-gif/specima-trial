"""The refunds report command: money that left the account, and why.

Its own module for the same reason the other report commands have theirs: the outflow is
not the inflow, and the reconciliation reads the two side by side.
"""

from specima.cli.support import ReportSpec, summed_footer, window_report
from specima.store.refund_report import refunds_in_window
from specima.store.refund_share import refund_share

REFUND_COLUMNS = ("refunded_on", "client", "payment", "method", "reason", "amount_cents")


_total = summed_footer("amount_cents", "refunded cents", "refunds")


report_refunds = window_report(
    ReportSpec(
        "refunds",
        refunds_in_window,
        REFUND_COLUMNS,
        "nothing refunded in this window",
        "Money that left the account in a window, with the payment each refund came out of.",
        "Write the list here as a delimited file for the reconciliation.",
        footer=_total,
        client_help="Only this client's refunds.",
    )
)


SHARE_COLUMNS = (
    "client",
    "name",
    "month",
    "received_cents",
    "refunds",
    "refunded_cents",
    "refunded_bp",
)

report_refund_share = window_report(
    ReportSpec(
        "refund-share",
        refund_share,
        SHARE_COLUMNS,
        "no money came in or went back in this window",
        "What share of the money received from each account went back out, month by month.",
        "Write the shares here as a delimited file.",
        client_help="Only this client's refunds.",
    )
)
