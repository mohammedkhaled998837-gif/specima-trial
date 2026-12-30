"""What became of the invoices raised each month.

The revenue report says what was invoiced and the aging report says what is still owed; neither
says how the book ended up. A month whose invoices were all paid is a month that worked, a month
with a third of its value credited is a month of wrong bills, and a month with written-off invoices
is a month of clients who did not pay - and the three look the same in every total.

Each row is one month of issue and one outcome - paid in full, part paid, still open, voided,
written off or credited - with the number of invoices and their value. An invoice is written off
when the audit trail holds the write-off, because a write-off is a decision rather than a status,
and it is read before the credit it leaves: the invoice is written off, not merely credited.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import scope_and_rows

FATE_SQL = """
    SELECT substr(i.issue_date, 1, 7) AS month,
           CASE
               WHEN i.status = 'void' THEN 'voided'
               WHEN EXISTS (SELECT 1 FROM audit_entries a
                            WHERE a.action = 'invoice.write_off' AND a.entity_id = i.id)
                   THEN 'written off'
               WHEN i.paid_cents >= i.total_cents THEN 'paid'
               WHEN i.paid_cents > 0 THEN 'part paid'
               WHEN EXISTS (SELECT 1 FROM credit_notes n WHERE n.invoice_id = i.id) THEN 'credited'
               ELSE 'open'
           END AS fate,
           count(*) AS invoices,
           sum(i.total_cents) AS value_cents
    FROM invoices i
    JOIN clients c ON c.id = i.client_id
    WHERE i.status <> 'draft'
      AND substr(i.issue_date, 1, 10) BETWEEN ? AND ?
      AND (? IS NULL OR c.id = ?)
    GROUP BY month, fate
    ORDER BY month, value_cents DESC
"""


def invoice_fate(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Invoices issued in the window, grouped by month and by what became of them."""
    (start, end, client_id), rows = scope_and_rows(
        database, since=since, until=until, client_code=client_code
    )
    month_totals: dict[str, int] = {}
    for row in database.query_all(FATE_SQL, (start, end, client_id, client_id)):
        value = int(str(row["value_cents"] or 0))
        month = str(row["month"])
        month_totals[month] = month_totals.get(month, 0) + value
        rows.append(
            {
                "month": month,
                "fate": str(row["fate"]),
                "invoices": int(str(row["invoices"])),
                "value_cents": value,
                "share_bp": 0,
            }
        )
    for entry in rows:
        total = month_totals[str(entry["month"])]
        entry["share_bp"] = 0 if total == 0 else int(entry["value_cents"]) * 10_000 // total
    return rows
