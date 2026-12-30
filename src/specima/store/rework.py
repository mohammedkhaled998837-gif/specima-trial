"""Which method's work keeps coming back to the worklist.

A requeue is a run that stopped: the test is still owed, it just lost its place. Counted per month
it says how much of the bench's time went back to the start; counted per method it says where. A
method whose tests are requeued every other week is either being scheduled against an instrument
that is not free or is being run by people who have not been shown it.

The window is read on the day the test was ordered, and the requeues counted are the ones recorded
inside the same window, so a test ordered in March and requeued in June does not make March look
worse than it was.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import day_window

REWORK_SQL = """
    WITH ordered AS (
        SELECT t.id AS test_id, m.id AS method_id, m.code AS code, m.name AS name
        FROM sample_tests t
        JOIN method_analytes ma ON ma.id = t.method_analyte_id
        JOIN methods m ON m.id = ma.method_id
        WHERE t.ordered_at >= ? AND t.ordered_at < ?
          AND t.status <> 'cancelled'
    ),
    requeued AS (
        SELECT a.entity_id AS test_id, count(*) AS requeues
        FROM audit_entries a
        WHERE a.action = 'test.requeue' AND a.at >= ? AND a.at < ?
        GROUP BY a.entity_id
    )
    SELECT o.code AS method,
           o.name AS name,
           count(*) AS tests,
           sum(CASE WHEN r.requeues IS NULL THEN 0 ELSE 1 END) AS reworked,
           coalesce(sum(r.requeues), 0) AS requeues
    FROM ordered o
    LEFT JOIN requeued r ON r.test_id = o.test_id
    GROUP BY o.method_id
    ORDER BY reworked DESC, tests DESC, o.code
"""


def rework_by_method(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per method over the window: the tests ordered, the ones requeued, and the share."""
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(REWORK_SQL, (start, end, start, end)):
        tests = int(str(row["tests"]))
        reworked = int(str(row["reworked"]))
        rows.append(
            {
                "method": str(row["method"]),
                "name": str(row["name"]),
                "tests": tests,
                "reworked": reworked,
                "requeues": int(str(row["requeues"])),
                "rework_bp": 0 if tests == 0 else reworked * 10_000 // tests,
            }
        )
    return rows
