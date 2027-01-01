"""Whether the books add up, rather than whether the file is sound.

`db verify` answers the file's question - the schema is current and SQLite reads every page - and
says nothing about the arithmetic. An invoice whose lines do not add to its net, an invoice whose
paid figure disagrees with the money applied to it, an invoice whose credited figure disagrees with
the credit notes behind it, a payment applied twice over: each leaves a database that verifies
cleanly and a balance nobody can defend.

Every check here is one query that returns the rows that break it, so a finding comes with the
invoice or payment numbers that caused it and can be opened straight away. A check that finds no
rows has passed.
"""

from typing import Any

from specima.store.base import Database

CHECKS: tuple[tuple[str, str], ...] = (
    (
        "invoice total",
        """
        SELECT number AS id FROM invoices
        WHERE total_cents <> net_cents + tax_cents
        ORDER BY number
        """,
    ),
    (
        "invoice lines",
        """
        SELECT i.number AS id FROM invoices i
        WHERE i.net_cents <> coalesce(
            (SELECT sum(l.amount_cents) FROM invoice_lines l
             WHERE l.invoice_id = i.id AND l.kind <> 'credit'), 0)
        ORDER BY i.number
        """,
    ),
    (
        "paid against allocations",
        """
        SELECT i.number AS id FROM invoices i
        WHERE i.paid_cents <> coalesce(
            (SELECT sum(a.amount_cents) FROM payment_allocations a
             WHERE a.invoice_id = i.id AND a.reversed_at IS NULL), 0)
        ORDER BY i.number
        """,
    ),
    (
        "credited against credit notes",
        """
        SELECT i.number AS id FROM invoices i
        WHERE i.credited_cents <> coalesce(
            (SELECT sum(c.amount_cents) FROM credit_notes c
             WHERE c.invoice_id = i.id), 0)
        ORDER BY i.number
        """,
    ),
    (
        "allocations above the total",
        """
        SELECT i.number AS id FROM invoices i
        WHERE coalesce((SELECT sum(a.amount_cents) FROM payment_allocations a
                        WHERE a.invoice_id = i.id AND a.reversed_at IS NULL), 0)
            + coalesce((SELECT sum(c.amount_cents) FROM credit_notes c
                        WHERE c.invoice_id = i.id), 0) > i.total_cents
        ORDER BY i.number
        """,
    ),
    (
        "payment applied twice over",
        """
        SELECT p.reference AS id FROM payments p
        WHERE coalesce((SELECT sum(a.amount_cents) FROM payment_allocations a
                        WHERE a.payment_id = p.id AND a.reversed_at IS NULL), 0)
            + coalesce((SELECT sum(amount_cents) FROM payment_refunds WHERE payment_id=p.id),0)
            > p.amount_cents
        ORDER BY p.reference
        """,
    ),
    (
        "released result on an open test",
        """
        SELECT t.id AS id FROM results r
        JOIN sample_tests t ON t.id = r.sample_test_id
        WHERE r.status = 'released' AND t.status <> 'released'
        ORDER BY t.id
        """,
    ),
)


def check_books(database: Database) -> list[dict[str, Any]]:
    """Every arithmetic check with the rows that break it, the first few named."""
    rows: list[dict[str, Any]] = []
    for name, sql in CHECKS:
        found = [str(row["id"]) for row in database.query_all(sql)]
        rows.append(
            {
                "check": name,
                "findings": len(found),
                "examples": ", ".join(found[:3]) + (" ..." if len(found) > 3 else ""),
            }
        )
    return rows
