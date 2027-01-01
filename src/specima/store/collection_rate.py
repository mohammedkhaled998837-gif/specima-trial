"""How much of each quarter's billing the office actually collected.

The revenue report says what was invoiced and the cash-flow report says what arrived; neither ties
the money that arrived to the invoices that asked for it, so a quarter can look healthy while its
own invoices sit unpaid and the receipts are clearing last year's work.

This reads the invoices issued in a window and the cash allocated to them, per client and quarter,
and states the collected share in basis points. Allocations count only when the payment stayed: a
reversed payment collected nothing, and an allocation taken back is not money. A client who pays
part of an invoice shows the part, which is the honest reading of a quarter still running.
"""

from typing import Any

from specima.store.base import Database
from specima.store.money_days import as_of
from specima.store.reports import scope_and_rows

RATE_SQL = """
    SELECT c.code AS client,
           c.name AS name,
           substr(i.issue_date, 1, 4) || '-Q'
             || ((cast(substr(i.issue_date, 6, 2) AS integer) + 2) / 3) AS quarter,
           count(*) AS invoices,
           sum(i.total_cents) AS invoiced_cents,
           coalesce(sum((
               SELECT coalesce(sum(a.amount_cents), 0)
               FROM payment_allocations a
               JOIN payments p ON p.id = a.payment_id
               WHERE a.invoice_id = i.id AND a.reversed_at IS NULL AND p.status <> 'reversed'
           )), 0) AS collected_cents
    FROM invoices i JOIN clients c ON c.id=i.client_id
    WHERE i.status<>'void' AND i.issue_date BETWEEN ? AND ?
      AND (? IS NULL OR c.id=?)
    GROUP BY c.id, quarter
    ORDER BY quarter, c.code
"""


def collection_rate(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client and quarter: invoiced, collected against those invoices, and the share."""
    (start, end, client_id), rows = scope_and_rows(
        database, since=since, until=until, client_code=client_code
    )
    for row in as_of(database, end, RATE_SQL, (start, end, client_id, client_id)):
        invoiced = int(str(row["invoiced_cents"] or 0))
        collected = int(str(row["collected_cents"] or 0))
        rows.append(
            {
                "client": str(row["client"]),
                "name": str(row["name"]),
                "quarter": str(row["quarter"]),
                "invoices": int(str(row["invoices"])),
                "invoiced_cents": invoiced,
                "collected_cents": collected,
                "collected_bp": 0 if invoiced == 0 else collected * 10_000 // invoiced,
            }
        )
    return rows
