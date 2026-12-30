"""A client's statement of account: what moved, and what it comes to.

A statement answers one question a client asks on the phone: "what do I owe you
and why?" It is built from the documents, by their own dates:

    outstanding(at) = invoiced(at) - credited(at) - paid(at)

where each term counts the documents dated on or before ``at``. A voided invoice
is not a document that asked for money, so it is excluded by name; a credit note
reduces what is owed without pretending cash arrived; a payment counts on the day
it was received.

The three terms are the same three the balance rule uses on one invoice
(:mod:`specima.domain.balance`), applied across the client's documents. Cash the
client has paid but nobody has applied to an invoice is the one place the two
views legitimately differ: the invoice balance counts only allocations, while a
client who has handed over the money expects it to show. The statement therefore
prints `unapplied_cents` beside the closing figure, and the difference between the
closing figure and the sum of the per-invoice balances is exactly that amount -
which the test asserts, because two numbers for one debt with no explanation is
the failure this module exists to prevent.

This is document-date accounting: an allocation made today against an invoice from
March does not move March's closing figure. The statement says what was invoiced,
credited and paid in a window, which is what a client reconciles against.
"""

from datetime import date
from typing import Any

from specima.clock import parse_date
from specima.errors import InputError, require_found
from specima.store.base import Database
from specima.store.reports import day_window


def client_statement(
    database: Database, *, client_code: str, since: str, until: str
) -> dict[str, Any]:
    """What one client was invoiced, credited and paid in a window, and the balance."""
    client = require_found(
        database.query_one(
            "SELECT id, code, name FROM clients WHERE code = ?", (client_code.strip().upper(),)
        ),
        "no such client",
        code=client_code,
    )
    start = parse_date(since[:10])
    end = parse_date(until[:10])
    if end < start:
        raise InputError("the statement ends before it starts", **{"from": since, "to": until})
    client_id = str(client["id"])
    opening = _outstanding_at(database, client_id, end=start, inclusive=False)
    invoiced = _invoiced(database, client_id, start, end)
    credited = _credited(database, client_id, start, end)
    paid = _paid(database, client_id, start, end)
    applied = _applied(database, client_id, start, end)
    closing = opening + invoiced - credited - paid
    return {
        "client": client["code"],
        "name": client["name"],
        "from": start.isoformat(),
        "to": end.isoformat(),
        "opening_cents": opening,
        "invoiced_cents": invoiced,
        "credited_cents": credited,
        "paid_cents": paid,
        "unapplied_cents": paid - applied,
        "closing_cents": closing,
    }


def _outstanding_at(database: Database, client_id: str, *, end: date, inclusive: bool) -> int:
    """What the client owed on a day: every document dated up to it, netted."""
    boundary = end if inclusive else date.fromordinal(end.toordinal() - 1)
    return (
        _invoiced(database, client_id, None, boundary)
        - _credited(database, client_id, None, boundary)
        - _paid(database, client_id, None, boundary)
    )


def _sum_over_window(
    database: Database, sql: str, *, client_id: str, start: date | None, end: date
) -> int:
    """Run one windowed sum for a client, with the optional start written once.

    The four terms of a statement differ in the table they read and in nothing else: the
    client, the last day and the optional first day are the same three parameters every
    time. Writing them once keeps the four queries the four queries they are.
    """
    boundary = end.isoformat()
    opening = None if start is None else start.isoformat()
    row = database.query_one(sql, (client_id, boundary, opening, opening))
    return 0 if row is None else int(str(row["total"]))


def _invoiced(database: Database, client_id: str, start: date | None, end: date) -> int:
    return _sum_over_window(
        database,
        """
        SELECT coalesce(sum(total_cents), 0) AS total
        FROM invoices
        WHERE client_id = ? AND status <> 'void'
          AND issue_date <= ?
          AND (? IS NULL OR issue_date >= ?)
        """,
        client_id=client_id,
        start=start,
        end=end,
    )


def _applied(database: Database, client_id: str, start: date | None, end: date) -> int:
    """How much of the money received in the window reached an invoice."""
    return _sum_over_window(
        database,
        """
        SELECT coalesce(sum(a.amount_cents), 0) AS total
        FROM payment_allocations a
        JOIN payments p ON p.id = a.payment_id
        WHERE p.client_id = ? AND p.status <> 'reversed'
          AND p.received_on <= ?
          AND (? IS NULL OR p.received_on >= ?)
        """,
        client_id=client_id,
        start=start,
        end=end,
    )


def _credited(database: Database, client_id: str, start: date | None, end: date) -> int:
    return _sum_over_window(
        database,
        """
        SELECT coalesce(sum(cn.amount_cents), 0) AS total
        FROM credit_notes cn
        JOIN invoices i ON i.id = cn.invoice_id
        WHERE i.client_id = ?
          AND cn.issued_on <= ?
          AND (? IS NULL OR cn.issued_on >= ?)
        """,
        client_id=client_id,
        start=start,
        end=end,
    )


def _paid(database: Database, client_id: str, start: date | None, end: date) -> int:
    return _sum_over_window(
        database,
        """
        SELECT coalesce(sum(amount_cents), 0) AS total
        FROM payments
        WHERE client_id = ? AND status <> 'reversed'
          AND received_on <= ?
          AND (? IS NULL OR received_on >= ?)
        """,
        client_id=client_id,
        start=start,
        end=end,
    )


def client_ledger(
    database: Database, *, client_code: str, since: str, until: str
) -> list[dict[str, Any]]:
    """One document per row, oldest first, with the balance running behind it.

    A statement summarises the window; a ledger is the window itself, line by line, which is
    what a client's accountant asks for when a balance is disputed. Every invoice, credit note
    and payment of the account is a row with its day, its reference and what it did to the
    balance, and the balance is the same figure the statement closes on.

    The rows are ordered by day and, within a day, documents before money: an invoice issued
    and paid the same morning reads as a bill and then a payment, never the other way round.
    """
    client = require_found(
        database.query_one(
            "SELECT id, code FROM clients WHERE code = ?", (client_code.strip().upper(),)
        ),
        "no such client",
        code=client_code,
    )
    start, end = day_window(since, until)
    client_id = str(client["id"])
    opening = _outstanding_at(database, client_id, end=parse_date(start), inclusive=False)
    rows: list[dict[str, Any]] = []
    for invoice in database.query_all(
        """
        SELECT number, issue_date AS day, total_cents AS amount
        FROM invoices
        WHERE client_id = ? AND status NOT IN ('draft', 'void')
          AND issue_date >= ? AND issue_date <= ?
        """,
        (client_id, start, end),
    ):
        rows.append(
            {
                "day": str(invoice["day"]),
                "document": str(invoice["number"]),
                "kind": "invoice",
                "amount_cents": int(str(invoice["amount"])),
            }
        )
    for note in database.query_all(
        """
        SELECT c.number AS number, c.issued_on AS day, c.amount_cents AS amount
        FROM credit_notes c
        JOIN invoices i ON i.id = c.invoice_id
        WHERE i.client_id = ? AND c.issued_on >= ? AND c.issued_on <= ?
        """,
        (client_id, start, end),
    ):
        rows.append(
            {
                "day": str(note["day"]),
                "document": str(note["number"]),
                "kind": "credit",
                "amount_cents": -int(str(note["amount"])),
            }
        )
    for payment in database.query_all(
        """
        SELECT reference, received_on AS day, amount_cents AS amount
        FROM payments
        WHERE client_id = ? AND status <> 'reversed'
          AND received_on >= ? AND received_on <= ?
        """,
        (client_id, start, end),
    ):
        rows.append(
            {
                "day": str(payment["day"]),
                "document": str(payment["reference"]),
                "kind": "payment",
                "amount_cents": -int(str(payment["amount"])),
            }
        )
    order = {"invoice": 0, "credit": 1, "payment": 2}
    rows.sort(key=lambda row: (row["day"], order[row["kind"]], row["document"]))
    running = opening
    for row in rows:
        running += int(row["amount_cents"])
        row["balance_cents"] = running
    opening_row = {
        "day": "",
        "document": "opening",
        "kind": "opening",
        "amount_cents": 0,
        "balance_cents": opening,
    }
    return [opening_row, *rows]
