"""The method volume report: how much work each method was.

Read beside the revenue mix, which says what the same methods earned.
"""

from specima.cli.support import ReportSpec, summed_footer, window_report, without_client
from specima.store.method_volume import method_volume

VOLUME_COLUMNS = ("month", "method", "name", "tests", "list_cents")

report_method_volume = window_report(
    ReportSpec(
        "method-volume",
        without_client(method_volume),
        VOLUME_COLUMNS,
        "nothing was ordered in this window",
        "Tests ordered per method, month by month, at their list price.",
        "Write the months here as a delimited file.",
        footer=summed_footer("tests", "tests ordered", "months"),
    ),
    with_client=False,
)
