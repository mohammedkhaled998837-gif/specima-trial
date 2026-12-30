"""What the rush surcharge was worth, per account and month.

Rush work is the premium the laboratory charges for turning a test around faster than the method
needs, and it is billed as its own invoice line so the client can see what they paid for. The
rush-share report counts how much of each client's work was rushed; this reads the money, which is
the half of the question a price negotiation turns on.

Each row is one account and month with what was billed at the ordinary price, what was billed as the
rush surcharge, and the surcharge's share of the account's month in basis points. The amounts come
from the invoice lines rather than from the price list, so a discount applied at billing time is
reflected in the premium the client actually paid.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import scope_and_rows

RUSH_SQL = """
    SELECT c.code AS client,
           c.name AS name,
           substr(i.issue_date, 1, 7) AS month,
           coalesce(sum(CASE WHEN l.kind = 'rush' THEN l.amount_cents ELSE 0 END), 0)
               AS rush_cents,
           coalesce(sum(CASE WHEN l.kind <> 'rush' THEN l.amount_cents ELSE 0 END), 0)
               AS base_cents
    FROM invoices i
    JOIN clients c ON c.id = i.client_id
    JOIN invoice_lines l ON l.invoice_id = i.id
    WHERE i.status IN ('issued', 'part_paid', 'paid')
      AND substr(i.issue_date, 1, 10) BETWEEN ? AND ?
      AND (? IS NULL OR c.id = ?)
    GROUP BY c.id, month
    ORDER BY month, rush_cents DESC, c.code
"""


def rush_revenue(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client and month: the ordinary billing, the rush premium, and the premium's share."""
    (start, end, client_id), rows = scope_and_rows(
        database, since=since, until=until, client_code=client_code
    )
    for row in database.query_all(RUSH_SQL, (start, end, client_id, client_id)):
        base = int(str(row["base_cents"] or 0))
        rush = int(str(row["rush_cents"] or 0))
        billed = base + rush
        rows.append(
            {
                "client": str(row["client"]),
                "name": str(row["name"]),
                "month": str(row["month"]),
                "base_cents": base,
                "rush_cents": rush,
                "billed_cents": billed,
                "rush_bp": 0 if billed == 0 else rush * 10_000 // billed,
            }
        )
    return rows
