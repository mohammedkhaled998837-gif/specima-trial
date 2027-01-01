"""How many payments an invoice takes, and which clients pay in instalments.

The aging report says what is still owed. It cannot say whether a client pays late once or pays in
five pieces over three months, and the difference matters: one client needs a reminder, the other
needs a payment plan, and the two look the same in an overdue balance.

The window is read on the invoice issue date, and the payments counted are the allocations against
that invoice whether they arrived inside the window or after it, because the question is how the
invoice was settled rather than how much came in this month.
"""

from typing import Any

from specima.store.base import Database
from specima.store.money_days import as_of
from specima.store.reports import day_window

PART_PAYMENT_SQL = """
    SELECT substr(i.issue_date, 1, 7) AS month,
           c.code AS client,
           c.name AS name,
           count(*) AS invoices,
           sum(CASE WHEN p.payments > 1 THEN 1 ELSE 0 END) AS part_paid,
           coalesce(sum(p.payments), 0) AS payments
    FROM invoices i
    JOIN clients c ON c.id = i.client_id
    LEFT JOIN (
        SELECT invoice_id, count(*) AS payments
        FROM payment_allocations
        GROUP BY invoice_id
    ) p ON p.invoice_id = i.id
    WHERE i.issue_date >= ? AND i.issue_date <= ?
      AND i.status <> 'draft'
    GROUP BY month, c.id
    ORDER BY month, part_paid DESC, invoices DESC, c.code
"""


def part_payments(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per month and client: the invoices issued, the ones paid in pieces, and the pieces."""
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in as_of(database, end, PART_PAYMENT_SQL, (start, end)):
        invoices = int(str(row["invoices"]))
        part_paid = int(str(row["part_paid"]))
        payments = int(str(row["payments"]))
        rows.append(
            {
                "month": str(row["month"]),
                "client": str(row["client"]),
                "name": str(row["name"]),
                "invoices": invoices,
                "part_paid": part_paid,
                "payments": payments,
                "part_bp": 0 if invoices == 0 else part_paid * 10_000 // invoices,
                "payments_per_invoice_bp": 0 if invoices == 0 else payments * 10_000 // invoices,
            }
        )
    return rows
