"""Which day of the week the bench's promises fall on.

`report capacity` says how much work comes in per working day and `report intake-weekday` says which
day the samples arrive. Neither says which day the work falls due, and that is the one the rota is
built around: a due date on a Friday is work nobody is there to do, and a due date on a Sunday is a
promise made to a client for a day the laboratory is shut.

Each row is a day of the week with the tests that fall due on it inside the window, the share of the
window's promises in basis points, and the samples behind them. Tests that were cancelled are not
promises and are left out. The rows come in the order of the week, Sunday first, because the report
is read against a calendar.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import day_window

WEEKDAYS = ("Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")

DUE_SQL = """
    SELECT strftime('%w', substr(t.due_at, 1, 10)) AS weekday,
           count(*) AS tests,
           count(DISTINCT t.sample_id) AS samples
    FROM sample_tests t
    WHERE substr(t.due_at, 1, 10) BETWEEN ? AND ?
      AND t.status <> 'cancelled'
    GROUP BY weekday
    ORDER BY weekday
"""


def due_weekday(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per weekday: the tests that fall due on it, the samples behind them, and the share."""
    start, end = day_window(since, until)
    collected: list[dict[str, Any]] = []
    total = 0
    for row in database.query_all(DUE_SQL, (start, end)):
        tests = int(str(row["tests"] or 0))
        total += tests
        collected.append(
            {
                "weekday": WEEKDAYS[int(str(row["weekday"]))],
                "tests": tests,
                "samples": int(str(row["samples"] or 0)),
            }
        )
    rows: list[dict[str, Any]] = []
    for item in collected:
        tests = int(item["tests"])
        rows.append({**item, "share_bp": 10_000 * tests // total if total else 0})
    return rows
