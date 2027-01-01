"""What each client pays per test, month by month.

Two clients sending the same work can be paying very different prices, and nothing in the revenue
report says so: it totals what was invoiced, which mixes a big month with a cheap one. This reads
the ordered tests instead, so the average is per test rather than per invoice, and a client whose
price has quietly drifted down shows up before the year does.

A cancelled test was never billed and is left out. The mean is rounded to whole cents, because a
figure in fractions of a cent is a figure nobody checks.
"""

from typing import Any

from specima.store.base import Database
from specima.store.lookup import client_id_by_code
from specima.store.reports import day_after, day_window

PRICE_SQL = """
    SELECT substr(t.ordered_at, 1, 7) AS month,
           c.code AS client,
           c.name AS name,
           count(*) AS tests,
           sum(t.price_cents) AS ordered_cents,
           sum(CASE WHEN t.rush = 1 THEN 1 ELSE 0 END) AS rush_tests
    FROM sample_tests t
    JOIN samples s ON s.id = t.sample_id
    JOIN clients c ON c.id = s.client_id
    WHERE t.ordered_at >= ? AND t.ordered_at < ?
      AND (t.status <> 'cancelled' OR EXISTS (
          SELECT 1 FROM audit_entries a WHERE a.entity_id=t.id AND a.action='test.cancel'
          AND a.at>=?))
      AND (? IS NULL OR c.id = ?)
    GROUP BY month, c.id
    ORDER BY month, ordered_cents DESC, c.code
"""


def client_price(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per month and client: the tests ordered, what they came to, and the mean price per test."""
    start, end = day_window(since, until)
    client_id = None if client_code is None else client_id_by_code(database, client_code)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(
        PRICE_SQL, (start, day_after(end), day_after(end), client_id, client_id)
    ):
        tests = int(str(row["tests"]))
        ordered = int(str(row["ordered_cents"] or 0))
        rows.append(
            {
                "month": str(row["month"]),
                "client": str(row["client"]),
                "name": str(row["name"]),
                "tests": tests,
                "ordered_cents": ordered,
                "rush_tests": int(str(row["rush_tests"])),
                "mean_cents": 0 if tests == 0 else ordered // tests,
            }
        )
    return rows
