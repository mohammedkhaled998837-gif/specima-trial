"""How often a result is amended after it was released.

An amended result is a certificate that went out and had to be corrected, which is the one
quality signal a laboratory cannot argue with: the client has the first version. This module
counts the results entered in each month and how many of them ended up amended, so the share is
a figure rather than a story told after a complaint.

A result is counted in the month it was entered, not the month it was amended: what is being
measured is how much of that month's work had to be corrected. A cancelled test never had a
result to amend.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import day_after, day_window

AMENDMENTS_SQL = """
    SELECT substr(r.entered_at, 1, 7) AS month, count(*) AS results,
           sum(CASE WHEN r.status = 'amended' THEN 1 ELSE 0 END) AS amended
    FROM results r
    WHERE r.entered_at >= ? AND r.entered_at < ?
    GROUP BY month
    ORDER BY month
"""


def result_amendments(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per month: the results entered, the ones amended and the share in basis points."""
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(AMENDMENTS_SQL, (start, day_after(end))):
        results = int(str(row["results"]))
        amended = int(str(row["amended"]))
        rows.append(
            {
                "month": str(row["month"]),
                "results": results,
                "amended": amended,
                "amendment_bp": 0 if results == 0 else amended * 10_000 // results,
            }
        )
    return rows


METHOD_SQL = """
    SELECT m.code AS method,
           m.name AS name,
           count(*) AS results,
           sum(CASE WHEN r.status = 'amended' THEN 1 ELSE 0 END) AS amended
    FROM results r
    JOIN sample_tests t ON t.id = r.sample_test_id
    JOIN method_analytes ma ON ma.id = t.method_analyte_id
    JOIN methods m ON m.id = ma.method_id
    WHERE r.entered_at >= ? AND r.entered_at < ?
    GROUP BY m.id
    ORDER BY amended DESC, results DESC, m.code
"""


def amendment_methods(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per method over the window: the results entered and the ones amended afterwards.

    A month-level amendment rate says how much of the work had to be corrected; this says which
    method keeps needing it, which is the difference between a bad week and a method whose
    reporting limit or unit is being read wrong.
    """
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(METHOD_SQL, (start, day_after(end))):
        results = int(str(row["results"]))
        amended = int(str(row["amended"]))
        rows.append(
            {
                "method": str(row["method"]),
                "name": str(row["name"]),
                "results": results,
                "amended": amended,
                "amendment_bp": 0 if results == 0 else amended * 10_000 // results,
            }
        )
    return rows
