"""The refunds report: money that left the account in a window, and why.

A receipt is money arriving and a refund is money going back out, so the two are read
together when the bank account is reconciled: the statement shows the outflow, and the
office has to say which client, which payment and which reason it was. This report is
that answer, oldest first, with the payment each refund came out of.

The window is read on the day the money left - not the day the payment arrived - because
that is the day the bank account moved, and both ends of the window are included.
"""

from __future__ import annotations

from typing import Any

from specima.store.base import Database
from specima.store.lookup import client_id_by_code
from specima.store.reports import day_window


def refunds_in_window(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Every refund paid out inside the window, oldest first, with the payment behind it.

    ``client_code`` narrows it to one account. A refund always belongs to a payment, so the
    client is read through the payment rather than stored twice - and a client that was
    renamed is still the same account.
    """
    start, end = day_window(since, until)
    clauses = ["r.refunded_on >= ?", "r.refunded_on <= ?"]
    parameters: list[object] = [start, end]
    if client_code is not None:
        clauses.append("p.client_id = ?")
        parameters.append(client_id_by_code(database, client_code))
    rows = database.query_all(
        f"""
        SELECT r.refunded_on AS refunded_on, r.method AS method, r.reason AS reason,
               r.amount_cents AS amount_cents, p.reference AS payment,
               c.code AS client, c.name AS name
        FROM payment_refunds r
        JOIN payments p ON p.id = r.payment_id
        JOIN clients c ON c.id = p.client_id
        WHERE {" AND ".join(clauses)}
        ORDER BY r.refunded_on, r.id
        """,  # nosec B608 - the clauses are fixed strings, the values are bound
        tuple(parameters),
    )
    return [
        {
            "refunded_on": str(row["refunded_on"]),
            "client": str(row["client"]),
            "name": str(row["name"]),
            "payment": str(row["payment"]),
            "method": str(row["method"]),
            "reason": str(row["reason"]),
            "amount_cents": int(str(row["amount_cents"])),
        }
        for row in rows
    ]
