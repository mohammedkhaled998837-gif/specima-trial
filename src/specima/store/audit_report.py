"""Money changes read from the audit log, in the order they happened.

Every money mutation in Specima writes an audit entry with the values on both sides of it.
That log is the only place where the question "who changed what, and when" has one answer
for invoices, payments, credits and refunds together, so this report reads it directly
instead of asking each table about its own history.

The amount beside an entry is the one the entry itself carries - what a payment was worth,
what an allocation applied, what a write-off cleared - and an action that carries no single
amount (issuing an invoice, voiding one) shows none rather than a number it made up.
"""

from __future__ import annotations

import json
from typing import Any

from specima.store.base import Database
from specima.store.reports import day_window

MONEY_ACTIONS = (
    "invoice.issue",
    "invoice.void",
    "invoice.credit",
    "invoice.write_off",
    "payment.record",
    "payment.allocate",
    "payment.reverse",
    "payment.refund",
    "payment.unapply",
    "payment.transfer",
    "invoice.correct",
)

AMOUNT_KEYS = ("amount_cents", "outstanding_cents")


def money_changes(
    database: Database,
    *,
    since: str,
    until: str,
    actor: str | None = None,
    client_code: str | None = None,
) -> list[dict[str, Any]]:
    """Every money change recorded inside the window, oldest first.

    ``actor`` narrows it to one person, which is the question asked when a figure looks
    wrong: what did this person do that day. Both ends of the window are included, and the
    window is read on the day the change was recorded.
    """
    start, end = day_window(since, until)
    clauses = [
        "action IN (" + ", ".join("?" for _ in MONEY_ACTIONS) + ")",
        """NOT (action='invoice.void' AND EXISTS(SELECT 1 FROM invoices i
                 WHERE i.id=audit_entries.entity_id AND i.voided_draft=1))""",
        "substr(at, 1, 10) >= ?",
        "substr(at, 1, 10) <= ?",
    ]
    parameters: list[object] = [*MONEY_ACTIONS, start, end]
    if client_code:
        clauses.append("""EXISTS (SELECT 1 FROM clients c WHERE c.code=? AND (
            c.id=(SELECT client_id FROM invoices WHERE id=audit_entries.entity_id)
            OR c.code=coalesce((
                SELECT json_extract(t.before_json,'$.client') FROM audit_entries t
                WHERE t.action='payment.transfer' AND t.entity_id=audit_entries.entity_id
                AND t.rowid>audit_entries.rowid ORDER BY t.rowid LIMIT 1),
                (SELECT owner.code FROM payments p JOIN clients owner ON owner.id=p.client_id
                 WHERE p.id=audit_entries.entity_id))
            OR (action='payment.transfer' AND c.code=json_extract(before_json,'$.client'))))""")
        parameters.append(client_code.strip().upper())
    if actor is not None:
        clauses.append("actor = ?")
        parameters.append(actor.strip())
    rows = database.query_all(
        f"""
        SELECT substr(at, 1, 10) AS day, at AS at, actor AS actor, action AS action,
               entity_type AS entity_type, entity_id AS entity_id,
               before_json AS before_json, after_json AS after_json
        FROM audit_entries
        WHERE {" AND ".join(clauses)}
        ORDER BY at, id
        """,  # nosec B608 - the clauses are fixed strings, the values are bound
        tuple(parameters),
    )
    return [
        {
            "day": str(row["day"]),
            "actor": str(row["actor"]),
            "action": str(row["action"]),
            "entity": str(row["entity_type"]),
            "amount_cents": _amount(str(row["after_json"]), str(row["before_json"])),
        }
        for row in rows
    ]


def _amount(after_json: str | None, before_json: str | None) -> int | None:
    """The amount an audit entry carries, or ``None`` when it carries none.

    A payment records what it was worth, an allocation what it applied, a write-off what
    it cleared; the rest have no single figure, and inventing one would make a total that
    means nothing.
    """
    for payload in (after_json, before_json):
        if not payload:
            continue
        try:
            values = json.loads(payload)
        except json.JSONDecodeError:
            continue
        if not isinstance(values, dict):
            continue
        for key in AMOUNT_KEYS:
            if key in values:
                return int(values[key])
    return None
