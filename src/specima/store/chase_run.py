"""Chasing a whole month's overdue invoices in one pass.

The office chases on a day, not one invoice at a time, and doing it by hand is how an
account gets chased twice in a morning or not at all. This runs the sheet: every invoice
that is overdue by at least the minimum and still owes money gets one reminder recorded,
and the ones that are skipped say why - too soon, nothing owed, or already asked today.

A reminder is a record, not a message: it says the office asked, on which day, by which
route, so the next person can see who has been chased and how often.
"""

from __future__ import annotations

from typing import Any

from specima.clock import parse_date
from specima.domain.balance import outstanding_cents
from specima.errors import RuleViolation
from specima.store.base import Database
from specima.store.lookup import client_id_by_code
from specima.store.reminders import CHANNELS, record_reminder


def remind_overdue(
    database: Database,
    *,
    actor: str,
    on: str,
    channel: str,
    client_code: str | None = None,
    min_days: int = 1,
    note: str | None = None,
) -> list[dict[str, Any]]:
    """Record one reminder per overdue invoice that has not been asked about today.

    ``min_days`` keeps a fresh debt out of the run: an invoice that fell due yesterday is
    not late yet in any useful sense. An invoice reminded on the same day is skipped
    rather than recorded twice, which is what makes the command safe to run again.

    An invoice on a payment plan is left out entirely: the client is paying to a schedule
    somebody agreed to, and chasing the whole balance would undo that agreement. The chase
    list still shows the plan, so nothing is hidden - it is only not asked for.
    """
    if channel not in CHANNELS:
        raise RuleViolation("unknown reminder channel", channel=channel, known=list(CHANNELS))
    moment = parse_date(on)
    clauses = ["i.status IN ('issued', 'part_paid')", "i.due_date < ?"]
    parameters: list[object] = [moment.isoformat()]
    if client_code is not None:
        clauses.append("i.client_id = ?")
        parameters.append(client_id_by_code(database, client_code))
    rows = database.query_all(
        f"""
        SELECT i.id AS id, i.number AS number, c.code AS client, i.due_date AS due_date,
               i.total_cents AS total_cents, i.paid_cents AS paid_cents,
               i.credited_cents AS credited_cents,
               (SELECT max(r.sent_on) FROM invoice_reminders r WHERE r.invoice_id = i.id)
                   AS last_reminder_on
        FROM invoices i
        JOIN clients c ON c.id = i.client_id
        LEFT JOIN invoice_plans p ON p.invoice_id = i.id AND p.released_on IS NULL
        WHERE {" AND ".join(clauses)}
          AND p.id IS NULL
        ORDER BY i.due_date, i.number
        """,  # nosec B608 - the clauses are fixed strings, the values are bound
        tuple(parameters),
    )
    results: list[dict[str, Any]] = []
    for row in rows:
        days = (moment - parse_date(str(row["due_date"]))).days
        owed = outstanding_cents(
            total_cents=int(str(row["total_cents"])),
            paid_cents=int(str(row["paid_cents"])),
            credited_cents=int(str(row["credited_cents"])),
        )
        entry = {
            "invoice": str(row["number"]),
            "client": str(row["client"]),
            "days_overdue": days,
            "outstanding_cents": owed,
            "status": "skipped",
            "note": "",
        }
        if days < min_days:
            entry["note"] = f"overdue by {days} days, under the {min_days}-day minimum"
        elif owed <= 0:
            entry["note"] = "nothing owed"
        elif str(row["last_reminder_on"]) == moment.isoformat():
            entry["note"] = "already reminded today"
        else:
            try:
                with database.transaction():
                    record_reminder(
                        database,
                        actor=actor,
                        invoice_id=str(row["id"]),
                        sent_on=moment.isoformat(),
                        channel=channel,
                        note=note,
                    )
            except RuleViolation as refused:
                entry["note"] = str(refused)
            else:
                entry["status"] = "recorded"
        results.append(entry)
    return results
