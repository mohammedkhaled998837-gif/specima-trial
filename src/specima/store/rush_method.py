"""What the rush premium is worth, method by method.

`report rush-share` says how much of each client's work is rushed, `report rush-pace` reads the
premium month by month and `report rush-revenue` says what it was worth per account. None of them
says which methods the premium comes from, and that is what the rota turns on: a method whose tests
are rushed more often than the rest is a method whose turnaround is too long for its clients, and
the premium is what they pay instead of waiting.

Each row is a method with the tests ordered in the window, how many of them were rushed, the rush
share in basis points, and the premium actually billed: for every rushed test that reached an
invoice that was not voided, the line's amount less the test's own price. The premium is read off
the invoice rather than recomputed from the catalog rate, because the rate is a setting and the
invoice is what the client was charged. The method that earned most from rush comes first.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import day_window

RUSH_SQL = """
    WITH activity AS (
        SELECT ma.method_id AS method_id,1 AS tests,t.rush AS rush_tests,0 AS premium
        FROM sample_tests t JOIN method_analytes ma ON ma.id=t.method_analyte_id
        WHERE substr(t.ordered_at,1,10) BETWEEN ? AND ?
        UNION ALL
        SELECT ma.method_id,0,0,l.amount_cents-l.units*t.price_cents
        FROM line_postings l JOIN sample_tests t ON t.id=l.sample_test_id
        JOIN method_analytes ma ON ma.id=t.method_analyte_id
        WHERE t.rush=1 AND l.kind='test' AND l.issue_date BETWEEN ? AND ?
    )
    SELECT m.code AS method,m.name AS name,sum(a.tests) AS tests,
           sum(a.rush_tests) AS rush_tests,sum(a.premium) AS premium_cents
    FROM activity a JOIN methods m ON m.id=a.method_id
    GROUP BY m.id
    ORDER BY premium_cents DESC,m.code
"""


def rush_method(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per method: the tests, the rushed ones, the rush share, and the premium billed."""
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(RUSH_SQL, (start, end, start, end)):
        tests = int(str(row["tests"] or 0))
        rushed = int(str(row["rush_tests"] or 0))
        rows.append(
            {
                "method": str(row["method"]),
                "name": str(row["name"]),
                "tests": tests,
                "rush_tests": rushed,
                "rush_bp": 10_000 * rushed // tests if tests else 0,
                "premium_cents": int(str(row["premium_cents"] or 0)),
            }
        )
    return sorted(rows, key=lambda item: (-int(item["premium_cents"]), str(item["method"])))
