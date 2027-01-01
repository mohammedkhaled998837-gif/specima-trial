"""Invoices that are late and have never had a late fee charged on them.

Charging interest is a decision the office makes per account, and the decision is easy to postpone
until nobody makes it: the fee report shows what was charged, and nothing showed what was not. This
reads the invoices past their due date that still owe money and carry no late-fee entry, so the
figure on the table is the fee income the office chose not to ask for.

A fee is recorded on the audit entry the charge leaves, which is where the fee report reads it from,
so the same entry answers both questions and the two reports cannot disagree.

What the invoice still owes is the balance rule the aging report buckets: the total, less the
payments applied to it and less the credit notes issued against it. A credit note reduces the debt
without rewriting the total, so a report that subtracts the payments alone asks for interest on
money the laboratory already gave back.
"""

from typing import Any

from specima.clock import parse_date
from specima.store.base import Database
from specima.store.lookup import client_id_by_code
from specima.store.money_days import as_of

CANDIDATE_SQL = """
    SELECT c.code AS client,
           c.name AS name,
           count(*) AS invoices,
           sum(i.total_cents - i.paid_cents - i.credited_cents) AS owed_cents,
           min(i.due_date) AS oldest_due,
           max(julianday(?) - julianday(i.due_date)) AS worst_days
    FROM invoices i
    JOIN clients c ON c.id = i.client_id
    WHERE i.status IN ('issued', 'part_paid')
      AND substr(i.due_date, 1, 10) < ?
      AND NOT EXISTS (
          SELECT 1 FROM audit_entries a
          WHERE a.action = 'invoice.late_fee' AND a.entity_id = i.id
      )
      AND (? IS NULL OR c.id = ?)
    GROUP BY c.id
    ORDER BY owed_cents DESC, c.code
"""


def late_fee_candidates(
    database: Database, *, at: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client: the late unpaid invoices with no fee on them, what they owe and how late."""
    day = parse_date(at[:10]).isoformat()
    client_id = None if client_code is None else client_id_by_code(database, client_code)
    rows: list[dict[str, Any]] = []
    for row in as_of(database, day, CANDIDATE_SQL, (day, day, client_id, client_id)):
        oldest = str(row["oldest_due"] or "")
        rows.append(
            {
                "client": str(row["client"]),
                "name": str(row["name"]),
                "invoices": int(str(row["invoices"])),
                "owed_cents": int(str(row["owed_cents"] or 0)),
                "oldest_due": oldest[:10],
                "worst_days": round(float(str(row["worst_days"] or 0))),
            }
        )
    return rows
