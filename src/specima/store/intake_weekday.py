"""Which day of the week brings the samples in.

The intake reports count what arrived over a window, which is the figure the month needs. Staffing a
bench needs a different one: the shape of the week. A laboratory that takes most of its samples on
Monday and Tuesday has to be ready on Monday morning, and one that takes them evenly across five
days can run a flat rota. Read over a few months the shares say which of the two the week looks
like.

Each row is a day of the week with the samples received on it, the tests they carried and the share
of the window's samples in basis points. The week runs Monday to Sunday, and a day on which nothing
arrived is left out rather than shown as a zero row, because the report is a shape and not a
calendar.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import day_window

WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

MIX_SQL = """
    SELECT strftime('%w', substr(s.received_at, 1, 10)) AS weekday,
           count(DISTINCT s.id) AS samples,
           count(t.id) AS tests
    FROM samples s
    LEFT JOIN sample_tests t ON t.sample_id = s.id
    WHERE s.received_at IS NOT NULL
      AND substr(s.received_at, 1, 10) BETWEEN ? AND ?
    GROUP BY weekday
"""


def intake_weekday(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per weekday: the samples received, the tests they carried, and the share of the window."""
    start, end = day_window(since, until)
    counted: dict[int, tuple[int, int]] = {}
    for row in database.query_all(MIX_SQL, (start, end)):
        # strftime gives Sunday as 0; the report reads the week from Monday.
        index = (int(str(row["weekday"])) + 6) % 7
        counted[index] = (int(str(row["samples"] or 0)), int(str(row["tests"] or 0)))
    total = sum(samples for samples, _ in counted.values())
    rows: list[dict[str, Any]] = []
    for index in range(7):
        if index not in counted:
            continue
        samples, tests = counted[index]
        rows.append(
            {
                "weekday": WEEKDAYS[index],
                "samples": samples,
                "tests": tests,
                "share_bp": 10_000 * samples // total if total else 0,
            }
        )
    return sorted(rows, key=lambda item: (-int(item["samples"]), str(item["weekday"])))
