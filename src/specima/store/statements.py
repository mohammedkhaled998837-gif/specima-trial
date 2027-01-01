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

from typing import Any

from specima.clock import parse_date
from specima.errors import InputError, require_found
from specima.store.base import Database
from specima.store.money_days import movements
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
    journal = movements(database, client_id=client_id, until=end.isoformat())
    opening = _opening(journal, start.isoformat())
    period = [m for m in journal if m["day"] >= start.isoformat()]
    invoiced = sum(m["billed"] for m in period)
    credited = sum(m["credited"] for m in period)
    paid = sum(m["cash"] for m in period)
    applied = sum(m["paid"] for m in period)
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


def _opening(journal: list[Any], start: str) -> int:
    return sum(m["billed"] - m["credited"] - m["cash"] for m in journal if m["day"] < start)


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
    journal = movements(database, client_id=client_id, until=end)
    opening = _opening(journal, start)
    rows: list[dict[str, Any]] = [
        {
            "day": m["day"],
            "document": m["document"],
            "kind": m["kind"],
            "amount_cents": m["billed"] - m["credited"] - m["cash"],
        }
        for m in journal
        if m["day"] >= start and m["kind"] not in ("apply", "unapply")
    ]
    order = {
        "invoice": 0,
        "credit": 1,
        "payment": 2,
        "void": 3,
        "reverse": 4,
        "refund": 5,
        "transfer": 6,
    }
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
