"""How much of each method the bench actually ran, month by month.

The revenue mix says what each method earned; this says how much work each method was. The two
together answer whether a method is worth keeping: a method that is ordered every week and bills
nothing is a loss, and a method that is billed well but ordered twice a month is a price, not a
product.

A test is counted on the day it was ordered, and a cancelled test is not work. A method with no
tests in a month is not listed for that month: an empty row is not a figure anybody reads.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import day_after, day_window

VOLUME_SQL = """
    SELECT substr(t.ordered_at, 1, 7) AS month, m.code AS method, m.name AS name,
           count(*) AS tests, coalesce(sum(t.price_cents), 0) AS list_cents
    FROM sample_tests t
    JOIN method_analytes ma ON ma.id = t.method_analyte_id
    JOIN methods m ON m.id = ma.method_id
    WHERE t.ordered_at >= ? AND t.ordered_at < ?
      AND t.status <> 'cancelled'
    GROUP BY month, m.id
    ORDER BY month, tests DESC, m.code
"""


def method_volume(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per month and method: the tests ordered and what they were listed at."""
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(VOLUME_SQL, (start, day_after(end))):
        rows.append(
            {
                "month": str(row["month"]),
                "method": str(row["method"]),
                "name": str(row["name"]),
                "tests": int(str(row["tests"])),
                "list_cents": int(str(row["list_cents"])),
            }
        )
    return rows
