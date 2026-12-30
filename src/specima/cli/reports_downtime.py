"""The downtime report: which instrument cost the bench the most days.

Kept apart from the maintenance cost report because the two answer different questions: what the
repair cost, and what it cost the laboratory while it was not working.
"""

from specima.cli.support import (
    ReportSpec,
    summed_footer,
    window_report,
    without_client,
)
from specima.store.downtime import instrument_downtime
from specima.store.downtime_pace import downtime_pace

DOWNTIME_COLUMNS = ("instrument", "name", "jobs", "days_down", "longest_days", "cost_cents")

report_instrument_downtime = window_report(
    ReportSpec(
        "instrument-downtime",
        without_client(instrument_downtime),
        DOWNTIME_COLUMNS,
        "nothing was out of service in this window",
        "Days each instrument was out of service in a window, worst first.",
        "Write the instruments here as a delimited file.",
        footer=summed_footer("days_down", "days out of service", "instruments"),
    ),
    with_client=False,
)


PACE_COLUMNS = (
    "month",
    "prior_month",
    "instruments",
    "jobs",
    "days_down",
    "longest_days",
    "cost_cents",
    "prior_days_down",
    "change_days",
    "change_bp",
)

report_downtime_pace = window_report(
    ReportSpec(
        "downtime-pace",
        without_client(downtime_pace),
        PACE_COLUMNS,
        "nothing was out of service in this window",
        "Days lost to outages each month, against the same month a year earlier.",
        "Write the months here as a delimited file for the maintenance review.",
        footer=summed_footer("days_down", "days out of service", "months"),
    ),
    with_client=False,
)
