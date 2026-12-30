"""Finished work nobody has billed, grouped by the method that did it.

The per-client unbilled figure answers "how much of whose money is sitting there", which is what
an account manager asks. The bench asks a different question: which method is producing work that
never reaches an invoice, because that is where a billing rule is missing - a test type the invoice
builder skips, a price the builder cannot resolve, a release the clerk cannot see.

Each row is one method with the number of released tests on no invoice line, what they are worth,
and how many days the oldest has waited. The age is counted from the test's due date, the day the
work was promised, so work released before it was due is not counted as late for billing.
"""

from typing import Any

from specima.clock import parse_date
from specima.store.base import Database
from specima.store.lookup import client_id_by_code
from specima.store.reports import days_since

UNBILLED_METHOD_SQL = """
    SELECT m.code AS method,
           m.name AS name,
           count(*) AS tests,
           sum(t.price_cents) AS value_cents,
           min(t.due_at) AS oldest_due
    FROM sample_tests t
    JOIN samples s ON s.id = t.sample_id
    JOIN method_analytes ma ON ma.id = t.method_analyte_id
    JOIN methods m ON m.id = ma.method_id
    LEFT JOIN invoice_lines il ON il.sample_test_id = t.id
    WHERE t.status = 'released'
      AND il.id IS NULL
      AND substr(t.due_at, 1, 10) <= ?
      AND (? IS NULL OR s.client_id = ?)
    GROUP BY m.id
    ORDER BY value_cents DESC, m.code
"""


def unbilled_by_method(
    database: Database, *, at: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per method: released tests on no invoice, what they are worth, and the oldest wait."""
    day = parse_date(at[:10])
    client_id = None if client_code is None else client_id_by_code(database, client_code)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(UNBILLED_METHOD_SQL, (day.isoformat(), client_id, client_id)):
        oldest = str(row["oldest_due"] or "")
        rows.append(
            {
                "method": str(row["method"]),
                "name": str(row["name"]),
                "tests": int(str(row["tests"])),
                "value_cents": int(str(row["value_cents"] or 0)),
                "oldest_due": oldest[:10],
                "oldest_days": days_since(oldest, day),
            }
        )
    return rows
