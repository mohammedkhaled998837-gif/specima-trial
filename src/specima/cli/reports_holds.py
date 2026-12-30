"""The hold reports: how often the bench asked for more time, how often it got it, and why.

Read where the extension is decided, which is why they are a list of months and reasons rather
than a list of tests.
"""

from specima.cli.support import (
    ReportSpec,
    moment_report,
    summed_footer,
    window_report,
    without_client,
)
from specima.store.hold_extensions_report import hold_extension_reasons, hold_extensions_by_month
from specima.store.hold_trend import hold_trend
from specima.store.hold_value import hold_value

HOLD_COLUMNS = ("month", "requested", "approved", "refused", "hours_granted", "granted_bp")

report_hold_extensions = window_report(
    ReportSpec(
        "hold-extensions",
        without_client(hold_extensions_by_month),
        HOLD_COLUMNS,
        "nobody asked for more time in this window",
        "Hold extensions asked for month by month, with what was granted.",
        "Write the months here as a delimited file.",
        footer=summed_footer("requested", "extensions asked for", "months"),
    ),
    with_client=False,
)


REASON_COLUMNS = (
    "month",
    "reason",
    "requested",
    "approved",
    "refused",
    "hours_asked",
    "granted_bp",
)

report_extension_reasons = window_report(
    ReportSpec(
        "extension-reasons",
        without_client(hold_extension_reasons),
        REASON_COLUMNS,
        "no extension was asked for in this window",
        "Why the bench asked for more hold time, month by month.",
        "Write the reasons here as a delimited file.",
        footer=summed_footer("requested", "extensions asked for", "reasons"),
    ),
    with_client=False,
)


VALUE_COLUMNS = ("client", "name", "tests", "undecided", "value_cents")

report_hold_value = window_report(
    ReportSpec(
        "hold-value",
        hold_value,
        VALUE_COLUMNS,
        "no test was held in this window",
        "What the hold queue is worth, per client.",
        "Write the clients here as a delimited file.",
        footer=summed_footer("value_cents", "cents waiting", "clients"),
        client_help="Only this client's held tests.",
    )
)


TREND_COLUMNS = (
    "month",
    "clients",
    "tests",
    "undecided",
    "value_cents",
    "change_cents",
    "change_bp",
)

report_hold_trend = moment_report(
    ReportSpec(
        "hold-trend",
        hold_trend,
        TREND_COLUMNS,
        "no test was held",
        "What the hold queue was worth in each of the last months.",
        "Write the months here as a delimited file.",
        footer=summed_footer("value_cents", "cents waiting", "months"),
        client_help="Only this client's held tests.",
    ),
    days=6,
    window_key="months",
    help_text="Months of month-ends to read back from the day.",
)
