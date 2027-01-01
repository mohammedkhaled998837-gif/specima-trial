"""What the rush premium is worth, method by method.

`report rush-share` says how much of each client's work is rushed, `report rush-pace` reads the
premium month by month and `report rush-revenue` says what it was worth per account. None of them
says which methods the premium comes from, and that is what the rota turns on: a method whose tests
are rushed more often than the rest is a method whose turnaround is too long for its clients, and
the premium is what they pay instead of waiting.

Counts follow the order date. Premiums follow the bill, void, correction and line credit
dates, including when the order belongs to another month.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import day_window
from specima.store.rush_postings import rush_postings

RUSH_SQL = """
    SELECT m.code AS method, m.name, count(*) AS tests, sum(t.rush) AS rush_tests
    FROM sample_tests t JOIN method_analytes ma ON ma.id=t.method_analyte_id
    JOIN methods m ON m.id=ma.method_id
    WHERE substr(t.ordered_at,1,10) BETWEEN ? AND ?
    GROUP BY m.id
"""


def rush_method(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per method: the tests, the rushed ones, the rush share, and the premium billed."""
    start, end = day_window(since, until)
    totals: dict[tuple[str, str], tuple[int, int, int]] = {
        (row["method"], row["name"]): (row["tests"], row["rush_tests"], 0)
        for row in database.query_all(RUSH_SQL, (start, end))
    }
    for row, premium in rush_postings(database, start, end):
        if row["method"] and row["rush"]:
            key = (row["method"], row["method_name"])
            tests, rushed, earned = totals.get(key, (0, 0, 0))
            totals[key] = tests, rushed, earned + premium
    rows: list[dict[str, Any]] = []
    for (method, name), (tests, rushed, earned) in totals.items():
        rows.append(
            {
                "method": method,
                "name": name,
                "tests": tests,
                "rush_tests": rushed,
                "rush_bp": 10_000 * rushed // tests if tests else 0,
                "premium_cents": earned,
            }
        )
    return sorted(rows, key=lambda item: (-int(item["premium_cents"]), str(item["method"])))
