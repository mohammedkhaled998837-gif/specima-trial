"""Credit notes issued in a window: what was given back, to whom, and why.

A credit note is money leaving without cash moving, so an accountant reads them as a group:
how much was credited, against which invoices, and for what reason. `report revenue` nets
them into a client's figures and `invoice credits` lists one invoice's; this is the window
view that answers "what did we give back last quarter, and was it the same reason every
time".

Voided invoices are excluded: a credit against an invoice that was cancelled was reversing
a charge nobody owed, and it is not money the laboratory gave back.
"""

from __future__ import annotations

from typing import Any

from specima.store.base import Database
from specima.store.lookup import client_id_by_code
from specima.store.reports import day_window

__all__ = ["credit_notes_in_window"]


def credit_notes_in_window(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Every credit note issued inside the window, oldest first, with its reason."""
    start, end = day_window(since, until)
    clauses = ["i.status <> 'void'", "c.issued_on >= ?", "c.issued_on <= ?"]
    parameters: list[object] = [start, end]
    if client_code is not None:
        clauses.append("i.client_id = ?")
        parameters.append(client_id_by_code(database, client_code))
    rows = database.query_all(
        f"""
        SELECT c.number AS number, c.issued_on AS issued_on, c.reason AS reason,
               c.amount_cents AS amount_cents, c.net_cents AS net_cents,
               c.tax_cents AS tax_cents, i.number AS invoice, cl.code AS client
        FROM credit_notes c
        JOIN invoices i ON i.id = c.invoice_id
        JOIN clients cl ON cl.id = i.client_id
        WHERE {" AND ".join(clauses)}
        ORDER BY c.issued_on, c.number
        """,  # nosec B608 - the clauses are fixed strings, the values are bound
        tuple(parameters),
    )
    return [
        {
            "number": row["number"],
            "issued_on": row["issued_on"],
            "client": row["client"],
            "invoice": row["invoice"],
            "reason": row["reason"],
            "amount_cents": int(str(row["amount_cents"])),
            "net_cents": int(str(row["net_cents"])),
            "tax_cents": int(str(row["tax_cents"])),
        }
        for row in rows
    ]
