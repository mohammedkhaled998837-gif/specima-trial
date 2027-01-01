"""What the office gave up on: invoices written off in a window.

A write-off is not a credit note like any other: it is the decision that a debt will not be
paid, and the number an owner asks for at the end of a quarter. The record of it is the
audit entry the write-off leaves - `invoice.write_off`, with the balance it cleared - so
this report reads the audit log and joins the invoice, the client and the reason the credit
note carries.

A plain credit note is not a write-off and does not appear here: crediting part of an
invoice is a correction, and writing off the rest of it is giving up. The two are counted
apart on purpose.
"""

from __future__ import annotations

import json
from typing import Any

from specima.store.base import Database
from specima.store.lookup import client_id_by_code
from specima.store.reports import day_window


def write_offs_in_window(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Every invoice written off inside the window, oldest first, with what it cost.

    The amount is the balance the write-off cleared, read from the audit entry that
    recorded it, so a debt credited in two steps cannot be reported as the whole invoice.
    ``client_code`` narrows it to one account.
    """
    start, end = day_window(since, until)
    clauses = [
        "a.action = 'invoice.write_off'",
        "coalesce(n.issued_on,substr(a.at,1,10)) >= ?",
        "coalesce(n.issued_on,substr(a.at,1,10)) <= ?",
    ]
    parameters: list[object] = [start, end]
    if client_code is not None:
        clauses.append("c.id = ?")
        parameters.append(client_id_by_code(database, client_code))
    rows = database.query_all(
        f"""
        SELECT coalesce(n.issued_on,substr(a.at,1,10)) AS day, a.at AS at, a.actor AS actor,
               a.entity_id AS invoice_id, a.before_json AS before_json,
               i.number AS invoice, c.code AS client, c.name AS name
        FROM audit_entries a
        JOIN invoices i ON i.id = a.entity_id
        LEFT JOIN credit_notes n ON n.invoice_id=i.id AND n.write_off=1
        JOIN clients c ON c.id = i.client_id
        WHERE {" AND ".join(clauses)}
        ORDER BY a.at
        """,  # nosec B608 - the clauses are fixed strings, the values are bound
        tuple(parameters),
    )
    reasons = _reasons(database, rows)
    return [
        {
            "day": str(row["day"]),
            "invoice": str(row["invoice"]),
            "client": str(row["client"]),
            "name": str(row["name"]),
            "actor": str(row["actor"]),
            "amount_cents": _cleared(str(row["before_json"])),
            "reason": reasons.get((str(row["invoice_id"]), str(row["day"])), ""),
        }
        for row in rows
    ]


def _cleared(before_json: str) -> int:
    """The balance the write-off cleared, from the audit entry that recorded it."""
    try:
        before = json.loads(before_json)
    except json.JSONDecodeError:
        return 0
    if not isinstance(before, dict):
        return 0
    return int(before.get("outstanding_cents", 0))


def _reasons(database: Database, rows: list[Any]) -> dict[tuple[str, str], str]:
    """The reason each write-off's credit note carries, keyed by invoice and day."""
    if not rows:
        return {}
    found: dict[tuple[str, str], str] = {}
    for row in rows:
        note = database.query_one(
            """
            SELECT reason FROM credit_notes
            WHERE invoice_id = ? AND issued_on = ?
            ORDER BY write_off DESC,amount_cents DESC,id
            LIMIT 1
            """,
            (str(row["invoice_id"]), str(row["day"])),
        )
        if note is not None:
            found[(str(row["invoice_id"]), str(row["day"]))] = str(note["reason"])
    return found
