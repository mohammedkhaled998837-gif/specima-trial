"""The credit-reason report: where the money given back went.

Read beside the credits list, which says what was credited; this says why.
"""

from specima.cli.support import (
    ReportSpec,
    largest_share_footer,
    window_report,
    without_client,
)
from specima.store.credit_reasons import credits_by_reason

REASON_COLUMNS = ("month", "reason", "notes", "amount_cents", "share_bp")


report_credit_reasons = window_report(
    ReportSpec(
        "credit-reasons",
        without_client(credits_by_reason),
        REASON_COLUMNS,
        "nothing was credited in this window",
        "Credit notes grouped by the reason they were issued for, month by month.",
        "Write the reasons here as a delimited file.",
        footer=largest_share_footer("reasons"),
    ),
    with_client=False,
)
