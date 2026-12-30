"""One account's whole relationship with the laboratory, in the order it happened.

An account's file is spread across the quote book, the sample register and the invoice book, and the
question a manager asks when an account goes quiet is always the same: when did they last send a
sample, what did we quote them, what do they still owe, and when did they last pay. Five tables each
hold a part of that answer and none of them holds the shape.

This reads them into one list, oldest first. Each row is one thing that happened: the instant, the
kind of event, what it was, and the money or the detail that makes the row worth reading.
"""

from typing import Any

from specima.errors import require_found
from specima.store.base import Database

CLIENT_SQL = """
    SELECT id, code, name, status, payment_terms_days, created_at
    FROM clients
    WHERE code = ?
"""

QUOTES_SQL = """
    SELECT number, status, issue_date, total_cents
    FROM quotes
    WHERE client_id = ?
"""

SAMPLES_SQL = """
    SELECT code, matrix, collected_at, status
    FROM samples
    WHERE client_id = ?
"""

INVOICES_SQL = """
    SELECT number, status, issue_date, total_cents
    FROM invoices
    WHERE client_id = ?
"""

PAYMENTS_SQL = """
    SELECT reference, received_on, amount_cents, method
    FROM payments
    WHERE client_id = ? AND status <> 'reversed'
"""

CREDITS_SQL = """
    SELECT cn.number AS number, cn.issued_on AS issued_on, cn.amount_cents AS amount_cents,
           cn.reason AS reason
    FROM credit_notes cn
    JOIN invoices i ON i.id = cn.invoice_id
    WHERE i.client_id = ?
"""

KIND_ORDER = {
    "opened": 0,
    "quote": 1,
    "sample": 2,
    "invoice": 3,
    "credit": 4,
    "payment": 5,
}


def _event(at: str, kind: str, what: str, detail: str) -> dict[str, Any]:
    return {"at": at, "kind": kind, "what": what, "detail": detail}


def client_timeline(database: Database, *, code: str) -> list[dict[str, Any]]:
    """Every quote, sample, invoice, credit and payment of one account, oldest first."""
    client = require_found(
        database.query_one(CLIENT_SQL, (code.strip().upper(),)),
        "no such client",
        code=code,
    )
    client_id = str(client["id"])
    events: list[dict[str, Any]] = [
        _event(
            str(client["created_at"]),
            "opened",
            f"account opened as {client['code']}",
            f"terms {client['payment_terms_days']} days",
        )
    ]
    for row in database.query_all(QUOTES_SQL, (client_id,)):
        events.append(
            _event(
                str(row["issue_date"]),
                "quote",
                f"quote {row['number']} {row['status']}",
                f"{row['total_cents']} cents",
            )
        )
    for row in database.query_all(SAMPLES_SQL, (client_id,)):
        events.append(
            _event(
                str(row["collected_at"]),
                "sample",
                f"sample {row['code']}",
                f"{row['matrix']} {row['status']}",
            )
        )
    for row in database.query_all(INVOICES_SQL, (client_id,)):
        events.append(
            _event(
                str(row["issue_date"]),
                "invoice",
                f"invoice {row['number']} {row['status']}",
                f"{row['total_cents']} cents",
            )
        )
    for row in database.query_all(CREDITS_SQL, (client_id,)):
        events.append(
            _event(
                str(row["issued_on"]),
                "credit",
                f"credit {row['number']}",
                f"{row['amount_cents']} cents {row['reason']}",
            )
        )
    for row in database.query_all(PAYMENTS_SQL, (client_id,)):
        events.append(
            _event(
                str(row["received_on"]),
                "payment",
                f"payment {row['reference']}",
                f"{row['amount_cents']} cents by {row['method']}",
            )
        )
    # The account is opened before anything happens on it. Backfilled data can carry a creation date
    # later than the first quote, and a file that starts with a quote from an account that did not
    # exist yet reads as a mistake, so the opening is pinned to the top.
    events.sort(
        key=lambda item: (
            str(item["kind"]) != "opened",
            str(item["at"]),
            KIND_ORDER.get(str(item["kind"]), 9),
        )
    )
    return events
