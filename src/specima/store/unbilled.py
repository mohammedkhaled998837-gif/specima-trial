"""Work that is finished and nobody has billed.

A released test is work the laboratory has done and can charge for. When it sits on no invoice line
it is money that exists and has not been asked for, and nothing in the revenue reports shows it:
they read the invoices, and this work is precisely what is missing from them.

The age is counted from the test's due date, which is the day the work was promised: a test
released before it was due is not late for billing, and one whose due date passed weeks ago and was
never billed is the row the office acts on. Work due after the report day is not listed, because it
has not been billed yet for the ordinary reason.
"""

from typing import Any

from specima.clock import parse_date
from specima.store.base import Database
from specima.store.lookup import client_id_by_code
from specima.store.money_days import as_of
from specima.store.reports import days_since

UNBILLED_SQL = """
    SELECT c.code AS client,
           c.name AS name,
           count(*) AS tests,
           sum(t.price_cents) AS value_cents,
           min(t.due_at) AS oldest_due
    FROM sample_tests t
    JOIN samples s ON s.id = t.sample_id
    JOIN clients c ON c.id = s.client_id
    WHERE t.status = 'released'
      AND NOT EXISTS (SELECT 1 FROM billed_work il JOIN invoices i ON i.id=il.invoice_id
                      WHERE il.sample_test_id=t.id AND i.status<>'void')
      AND coalesce((SELECT min(substr(a.at,1,10)) FROM results r
                    JOIN audit_entries a ON a.entity_id=r.id AND a.action='result.release'
                    WHERE r.sample_test_id=t.id),'')<=(SELECT day FROM cutoff)
      AND substr(t.due_at, 1, 10) <= ?
      AND (? IS NULL OR c.id = ?)
    GROUP BY c.id
    ORDER BY value_cents DESC, c.code
"""


def unbilled_work(
    database: Database, *, at: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client: released tests on no invoice, what they are worth, and the oldest due date."""
    day = parse_date(at[:10])
    client_id = None if client_code is None else client_id_by_code(database, client_code)
    rows: list[dict[str, Any]] = []
    for row in as_of(database, at, UNBILLED_SQL, (day.isoformat(), client_id, client_id)):
        oldest = str(row["oldest_due"] or "")
        rows.append(
            {
                "client": str(row["client"]),
                "name": str(row["name"]),
                "tests": int(str(row["tests"])),
                "value_cents": int(str(row["value_cents"] or 0)),
                "oldest_due": oldest[:10],
                "oldest_days": days_since(oldest, day),
            }
        )
    return rows


UNBILLED_TESTS_SQL = """
    SELECT t.id AS test,
           s.code AS sample,
           c.code AS client,
           m.code AS method,
           t.due_at AS due_at,
           t.price_cents AS price_cents
    FROM sample_tests t
    JOIN samples s ON s.id = t.sample_id
    JOIN clients c ON c.id = s.client_id
    JOIN method_analytes ma ON ma.id = t.method_analyte_id
    JOIN methods m ON m.id = ma.method_id
    WHERE t.status = 'released'
      AND NOT EXISTS (SELECT 1 FROM billed_work il JOIN invoices i ON i.id=il.invoice_id
                      WHERE il.sample_test_id=t.id AND i.status<>'void')
      AND coalesce((SELECT min(substr(a.at,1,10)) FROM results r
                    JOIN audit_entries a ON a.entity_id=r.id AND a.action='result.release'
                    WHERE r.sample_test_id=t.id),'')<=(SELECT day FROM cutoff)
      AND substr(t.due_at, 1, 10) <= ?
      AND (? IS NULL OR c.id = ?)
    ORDER BY t.due_at, t.id
"""


def unbilled_tests(
    database: Database, *, at: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """The same work as :func:`unbilled_work`, one released test at a time.

    The per-client figure answers how much; the billing clerk needs which. Each row is one test with
    its sample, its method, its due date and its price, oldest due date first, so the run can be
    worked from the top of the list.
    """
    day = parse_date(at[:10])
    client_id = None if client_code is None else client_id_by_code(database, client_code)
    rows: list[dict[str, Any]] = []
    for row in as_of(database, at, UNBILLED_TESTS_SQL, (day.isoformat(), client_id, client_id)):
        due = str(row["due_at"] or "")
        rows.append(
            {
                "test": str(row["test"]),
                "sample": str(row["sample"]),
                "client": str(row["client"]),
                "method": str(row["method"]),
                "due_on": due[:10],
                "days": days_since(due, day),
                "price_cents": int(str(row["price_cents"])),
            }
        )
    return rows
