"""How much of a client's work is rush, and what that says about the account.

The rush flag on an ordered test is a promise: the work jumps the queue and the price carries the
premium. A client whose tests are all rush is not a client with an emergency, it is a client whose
due dates are set that way, and the desk should know that before it quotes the next batch.

Each row is a month and a client: the tests ordered, the rush ones among them, the share in basis
points, and the share of the ordered value that the rush lines carried. The value share is the one
that matters, because rush lines are priced higher and a count-only reading understates them.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import day_window

RUSH_SQL = """
    SELECT substr(t.ordered_at, 1, 7) AS month,
           c.code AS client,
           c.name AS name,
           count(*) AS tests,
           sum(CASE WHEN t.rush = 1 THEN 1 ELSE 0 END) AS rush_tests,
           sum(t.price_cents) AS ordered_cents,
           sum(CASE WHEN t.rush = 1 THEN t.price_cents ELSE 0 END) AS rush_cents
    FROM sample_tests t
    JOIN samples s ON s.id = t.sample_id
    JOIN clients c ON c.id = s.client_id
    WHERE t.ordered_at >= ? AND t.ordered_at < ?
      AND t.status <> 'cancelled'
    GROUP BY month, c.id
    ORDER BY month, rush_tests DESC, c.code
"""


def rush_share(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per month and client: the tests, the rush ones, and both shares in basis points."""
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(RUSH_SQL, (start, end)):
        tests = int(str(row["tests"]))
        rush_tests = int(str(row["rush_tests"]))
        ordered = int(str(row["ordered_cents"] or 0))
        rush = int(str(row["rush_cents"] or 0))
        rows.append(
            {
                "month": str(row["month"]),
                "client": str(row["client"]),
                "name": str(row["name"]),
                "tests": tests,
                "rush_tests": rush_tests,
                "rush_bp": 0 if tests == 0 else rush_tests * 10_000 // tests,
                "rush_value_bp": 0 if ordered == 0 else rush * 10_000 // ordered,
            }
        )
    return rows
