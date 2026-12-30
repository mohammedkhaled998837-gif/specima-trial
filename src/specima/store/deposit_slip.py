"""One day's receipts by one route, as the slip that goes to the bank.

Cash and cheques leave the office physically, and the bank asks for a slip: each item, its
reference, and the total that has to match the envelope. `report receipts` answers the
month; this answers the walk to the bank - one day, one route, every payment that went into
it, and the number the clerk writes on the top.

A reversed payment is not money and is left out, for the same reason it is left out of every
other money report: it did not stay.
"""

from __future__ import annotations

from typing import Any

from specima.clock import parse_date
from specima.errors import InputError
from specima.store.base import Database
from specima.store.payments import PAYMENT_METHODS


def deposit_slip(database: Database, *, on: str, method: str) -> dict[str, Any]:
    """Every payment received on one day by one route, with the total that has to match.

    The day is a single calendar day - a slip covers one trip to the bank - and the route is
    one of the payment methods, because cash and a transfer do not go in the same envelope.
    """
    if method not in PAYMENT_METHODS:
        raise InputError("unknown payment method", method=method, known=list(PAYMENT_METHODS))
    day = parse_date(on).isoformat()
    rows = database.query_all(
        """
        SELECT p.reference AS reference, c.code AS client, p.received_on AS received_on,
               p.amount_cents AS amount_cents
        FROM payments p
        JOIN clients c ON c.id = p.client_id
        WHERE p.status <> 'reversed' AND p.method = ? AND p.received_on = ?
        ORDER BY p.reference
        """,
        (method, day),
    )
    items = [
        {
            "reference": str(row["reference"]),
            "client": str(row["client"]),
            "received_on": str(row["received_on"]),
            "amount_cents": int(str(row["amount_cents"])),
        }
        for row in rows
    ]
    return {
        "day": day,
        "method": method,
        "items": items,
        "payments": len(items),
        "total_cents": sum(item["amount_cents"] for item in items),
    }
