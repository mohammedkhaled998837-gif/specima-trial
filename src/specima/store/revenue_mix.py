"""Where the money comes from: by method, and by the kind of line it was billed on.

A laboratory that cannot say which of its methods earns the money cannot decide what to buy an
instrument for or what to quote next, and a revenue report per client answers the other question.
Two readings of the same invoice lines: which method the work was, and what kind of charge the
line was - the test itself, a rush, a surcharge, or a credit.

A draft was never sent and a voided invoice was never owed, so neither counts; a credit line is
reported with the others rather than netted off, because a credit is a fact about the month and
the net is already the invoice total.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import window

BY_METHOD_SQL = """
    SELECT m.code AS method, m.name AS name, count(*) AS lines,
           sum(l.quantity) AS tests, coalesce(sum(l.amount_cents), 0) AS amount_cents
    FROM invoice_lines l
    JOIN invoices i ON i.id = l.invoice_id
    JOIN sample_tests t ON t.id = l.sample_test_id
    JOIN method_analytes ma ON ma.id = t.method_analyte_id
    JOIN methods m ON m.id = ma.method_id
    WHERE i.status NOT IN ('draft', 'void')
      AND l.kind = 'test'
      AND i.issue_date >= ? AND i.issue_date <= ?
    GROUP BY m.id
    ORDER BY amount_cents DESC, m.code
"""

BY_KIND_SQL = """
    SELECT l.kind AS kind, count(*) AS lines,
           coalesce(sum(l.amount_cents), 0) AS amount_cents
    FROM invoice_lines l
    JOIN invoices i ON i.id = l.invoice_id
    WHERE i.status NOT IN ('draft', 'void')
      AND i.issue_date >= ? AND i.issue_date <= ?
    GROUP BY l.kind
    ORDER BY amount_cents DESC, l.kind
"""


def _shares(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Add each row's share of the window, in basis points, to the rows."""
    total = sum(int(row["amount_cents"]) for row in rows)
    for row in rows:
        row["share_bp"] = 0 if total == 0 else int(row["amount_cents"]) * 10_000 // total
    return rows


def revenue_by_method(
    database: Database, *, since: str, until: str, top: int | None = None
) -> list[dict[str, Any]]:
    """What each method was billed in the window, largest first, with its share of the whole.

    Only lines that name a test carry a method; a rush or a surcharge is billed beside the test
    and is counted in :func:`revenue_by_kind` instead, so the two reports answer different
    questions.
    """
    start, end = window(since, until)
    rows = [
        {
            "method": str(row["method"]),
            "name": str(row["name"]),
            "lines": int(str(row["lines"])),
            "tests": int(str(row["tests"])),
            "amount_cents": int(str(row["amount_cents"])),
        }
        for row in database.query_all(BY_METHOD_SQL, (start[:10], end[:10]))
    ]
    rows = _shares(rows)
    return rows if top is None else rows[:top]


def revenue_by_kind(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """What each kind of line came to: the tests, the rush, the surcharge, the credit."""
    start, end = window(since, until)
    rows = [
        {
            "kind": str(row["kind"]),
            "lines": int(str(row["lines"])),
            "amount_cents": int(str(row["amount_cents"])),
        }
        for row in database.query_all(BY_KIND_SQL, (start[:10], end[:10]))
    ]
    return _shares(rows)
