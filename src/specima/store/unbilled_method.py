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
from specima.store.money_days import as_of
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
    WHERE t.status = 'released'
      AND NOT EXISTS (SELECT 1 FROM billed_work il JOIN invoices i ON i.id=il.invoice_id
                      WHERE il.sample_test_id=t.id AND i.status<>'void')
      AND coalesce((SELECT min(substr(a.at,1,10)) FROM results r
                    JOIN audit_entries a ON a.entity_id=r.id AND a.action='result.release'
                    WHERE r.sample_test_id=t.id),'')<=(SELECT day FROM cutoff)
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
    for row in as_of(database, at, UNBILLED_METHOD_SQL, (day.isoformat(), client_id, client_id)):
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
