"""The write-offs report: the debts the office decided not to collect.

Its own module for the same reason the other report commands have theirs: what was given up
is a different question from what was credited, and the two are read by different people.
"""

from specima.cli.support import ReportSpec, summed_footer, window_report
from specima.store.writeoff_pace import writeoff_pace
from specima.store.writeoff_reasons import writeoff_reasons
from specima.store.writeoff_report import write_offs_in_window
from specima.store.writeoff_share import writeoff_share

WRITEOFF_COLUMNS = ("day", "invoice", "client", "actor", "reason", "amount_cents")


_total = summed_footer("amount_cents", "written off cents")


report_writeoffs = window_report(
    ReportSpec(
        "writeoffs",
        write_offs_in_window,
        WRITEOFF_COLUMNS,
        "nothing written off in this window",
        "Invoices written off in a window, with what each one cost and why.",
        "Write the list here as a delimited file for the accountant.",
        footer=_total,
        client_help="Only this client's write-offs.",
    )
)


SHARE_COLUMNS = ("client", "name", "invoiced_cents", "writeoffs", "written_cents", "written_bp")

report_writeoff_share = window_report(
    ReportSpec(
        "writeoff-share",
        writeoff_share,
        SHARE_COLUMNS,
        "nothing was written off in this window",
        "What share of each account's billing the office gave up on.",
        "Write the shares here as a delimited file.",
        client_help="Only this client's write-offs.",
    )
)


REASON_COLUMNS = ("month", "reason", "writeoffs", "written_cents")

report_writeoff_reasons = window_report(
    ReportSpec(
        "writeoff-reasons",
        writeoff_reasons,
        REASON_COLUMNS,
        "nothing was written off in this window",
        "Why debts were given up on, month by month, and what each reason cost.",
        "Write the reasons here as a delimited file.",
        client_help="Only this client's write-offs.",
    )
)


PACE_COLUMNS = (
    "month",
    "prior_month",
    "invoices",
    "written_off_cents",
    "prior_invoices",
    "prior_cents",
    "change_cents",
    "change_bp",
)

report_writeoff_pace = window_report(
    ReportSpec(
        "writeoff-pace",
        writeoff_pace,
        PACE_COLUMNS,
        "nothing was written off in this window",
        "Each month's write-offs against the same month a year earlier.",
        "Write the months here as a delimited file.",
        footer=summed_footer("written_off_cents", "cents written off", "months"),
        client_help="Only this client's invoices.",
    )
)
