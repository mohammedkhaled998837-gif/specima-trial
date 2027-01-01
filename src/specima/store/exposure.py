"""What each client owes against what the ledger still holds for them.

Two figures sit on opposite sides of the same account: the invoices that still
ask for money, and the cash that arrived and no invoice has claimed yet.
`report receivables` and `payment unapplied` answer them one at a time; the
number a credit controller acts on is the difference, so this module puts them
on one line per client. It composes those two reports rather than reading the
tables again, which is why the exposure can never disagree with either of them.
"""

from __future__ import annotations

from typing import Any

from specima.errors import require_found
from specima.store.base import Database
from specima.store.money_reports import receivables
from specima.store.payment_ledger import unapplied_payments


def exposure(database: Database, *, at: str) -> list[dict[str, Any]]:
    """Per client: what its invoices owe, what the ledger holds, and the difference.

    ``outstanding_cents`` is the invoice balances on the day, the same rule
    `report aging` buckets. ``unapplied_cents`` is money that had arrived by that
    day and that no invoice has claimed - the client's credit, not settlement.
    ``exposure_cents`` is what the account still costs if it never pays another
    penny, floored at zero because a client in credit owes nothing.

    A client that only holds credit is listed with nothing outstanding: the credit
    is the reason the account is quiet, and leaving it out would hide it. Money
    received after the report day is not counted, so a month-end reading stays
    what it was on that day.
    """
    owed = {str(row["client"]): row for row in receivables(database, at=at)}
    day = str(at)[:10]
    held: dict[str, int] = {}
    for row in unapplied_payments(database, at=at):
        if str(row["received_on"]) > day:
            continue
        code = str(row["client"])
        held[code] = held.get(code, 0) + int(row["unapplied_cents"])
    names = {
        str(row["code"]): str(row["name"])
        for row in database.query_all("SELECT code, name FROM clients")
    }
    rows: list[dict[str, Any]] = []
    for code in sorted(set(owed) | set(held)):
        owed_row = owed.get(code, {})
        outstanding = int(owed_row.get("outstanding_cents", 0))
        unapplied = held.get(code, 0)
        rows.append(
            {
                "client": code,
                "name": names.get(code, "?"),
                "invoices": int(owed_row.get("invoices", 0)),
                "outstanding_cents": outstanding,
                "unapplied_cents": unapplied,
                "exposure_cents": max(outstanding - unapplied, 0),
            }
        )
    return sorted(rows, key=lambda row: (-int(row["exposure_cents"]), str(row["client"])))


def exposure_for(database: Database, *, client_id: str, at: str) -> dict[str, int]:
    """One account's exposure on a day, asked for by client id.

    The invoice check needs the same figure the report prints, so it asks this
    function rather than computing a second version of it that could disagree.
    """
    row = require_found(
        database.query_one("SELECT code FROM clients WHERE id = ?", (client_id,)),
        "no such client",
        client_id=client_id,
    )
    for item in exposure(database, at=at):
        if item["client"] == row["code"]:
            return {
                "outstanding_cents": int(item["outstanding_cents"]),
                "unapplied_cents": int(item["unapplied_cents"]),
                "exposure_cents": int(item["exposure_cents"]),
            }
    return {"outstanding_cents": 0, "unapplied_cents": 0, "exposure_cents": 0}
