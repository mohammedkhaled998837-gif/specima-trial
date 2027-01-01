"""Invoices that were withdrawn after they went out.

A void invoice is the billing side of an amended result: the client has a document with a number
on it, and the number is wrong. The receivable reports skip it on purpose - it is not money owed -
which is exactly why nothing in the report set showed how often it happens.

Each row is a month of issue: what was issued and what it came to, what was voided and what that
came to, and the voided share of the issued value in basis points. The share is measured on value
rather than count, because one voided month-end invoice matters more than a handful of small ones.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import day_window

VOID_SQL = """
    SELECT substr(day,1,7) AS month,
           sum(kind='invoice') AS invoices,
           sum(CASE WHEN kind='invoice' THEN billed ELSE 0 END) AS issued_cents,
           sum(kind='void') AS voided,
           sum(CASE WHEN kind='void' THEN -billed ELSE 0 END) AS voided_cents
    FROM money_movements WHERE kind IN ('invoice','void') AND day BETWEEN ? AND ?
    GROUP BY month
    ORDER BY month
"""


def void_invoices(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per month of issue: invoices raised, invoices voided, and the voided value share."""
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(VOID_SQL, (start, end)):
        invoices = int(str(row["invoices"]))
        issued = int(str(row["issued_cents"] or 0))
        voided = int(str(row["voided"] or 0))
        voided_cents = int(str(row["voided_cents"] or 0))
        rows.append(
            {
                "month": str(row["month"]),
                "invoices": invoices,
                "issued_cents": issued,
                "voided": voided,
                "voided_cents": voided_cents,
                "void_bp": 0 if issued == 0 else voided_cents * 10_000 // issued,
            }
        )
    return rows
