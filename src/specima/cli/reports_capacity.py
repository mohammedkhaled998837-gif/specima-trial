"""The capacity reports: how much work the bench carried, and which instrument carried it.

Read when deciding whether to take more work, which is why one is a rate and not a total, and the
other names the instrument so a full bench can be read as one machine rather than a team.
"""

from specima.cli.support import ReportSpec, summed_footer, window_report, without_client
from specima.store.capacity import bench_capacity, instrument_load

CAPACITY_COLUMNS = ("month", "tests", "working_days", "tests_per_day", "busy_days")
LOAD_COLUMNS = ("month", "instrument", "name", "tests", "share_bp")

report_bench_capacity = window_report(
    ReportSpec(
        "capacity",
        without_client(bench_capacity),
        CAPACITY_COLUMNS,
        "nothing was ordered in this window",
        "Tests ordered per working day, month by month.",
        "Write the months here as a delimited file.",
        footer=summed_footer("tests", "tests ordered", "months"),
    ),
    with_client=False,
)


report_instrument_load = window_report(
    ReportSpec(
        "instrument-load",
        without_client(instrument_load),
        LOAD_COLUMNS,
        "nothing was ordered in this window",
        "Tests run on each instrument, month by month.",
        "Write the months here as a delimited file.",
        footer=summed_footer("tests", "tests ordered", "instrument-months"),
    ),
    with_client=False,
)
