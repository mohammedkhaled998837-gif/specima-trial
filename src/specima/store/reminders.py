"""Reminders: the record of asking a client for money that has not arrived.

An invoice that has passed its due date is a fact; a reminder is an action, and a
laboratory that cannot show when it last asked cannot defend a late fee or explain a
gap to its accountant. So a reminder is a row with a day, a channel and an optional
note, kept against the invoice it chases.

Two rules make the record worth keeping:

* a reminder cannot be dated in the future - it is a record of something that
  happened, not a plan;
* a reminder is refused on an invoice that owes nothing: a paid or voided invoice is
  not being chased, and a reminder against it would make the chase list lie.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from specima.clock import format_instant, parse_date
from specima.domain.balance import outstanding_cents
from specima.errors import RuleViolation, require_found
from specima.ids import new_id
from specima.store.audit import AuditLog
from specima.store.base import Database
from specima.store.lookup import client_id_by_code
from specima.store.money_days import as_of
from specima.store.plans import next_installment
from specima.store.reports import day_window
from specima.store.validation import require_date_not_after, require_text

__all__ = ["CHANNELS", "chase_list", "record_reminder", "reminders_for"]

CHANNELS = ("email", "phone", "letter", "in_person", "other")


def record_reminder(
    database: Database,
    *,
    actor: str,
    invoice_id: str,
    sent_on: str,
    channel: str,
    note: str | None = None,
) -> str:
    """Record one reminder against one invoice, and audit it."""
    invoice = require_found(
        database.query_one(
            """
            SELECT id, number, status, total_cents, paid_cents, credited_cents
            FROM invoices WHERE id = ?
            """,
            (invoice_id,),
        ),
        "no such invoice",
        invoice_id=invoice_id,
    )
    day = require_date_not_after(
        parse_date(sent_on),
        parse_date(database.now_text()[:10]),
        message="a reminder cannot be sent in the future",
        field="sent_on",
        invoice=invoice["number"],
    )
    if invoice["status"] in ("draft", "void"):
        raise RuleViolation(
            "only an issued invoice is chased",
            invoice=invoice["number"],
            status=invoice["status"],
        )
    owed = outstanding_cents(
        total_cents=int(str(invoice["total_cents"])),
        paid_cents=int(str(invoice["paid_cents"])),
        credited_cents=int(str(invoice["credited_cents"])),
        voided=invoice["status"] == "void",
    )
    if owed == 0:
        raise RuleViolation("this invoice owes nothing to chase", invoice=invoice["number"])
    if channel not in CHANNELS:
        raise RuleViolation("unknown reminder channel", channel=channel, known=list(CHANNELS))
    reminder_id = new_id("rmd", clock=database.clock)
    database.execute(
        """
        INSERT INTO invoice_reminders (id, invoice_id, sent_on, channel, note, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            reminder_id,
            invoice_id,
            day.isoformat(),
            channel,
            None if note is None else require_text(note, "reminder note"),
            format_instant(database.clock.now()),
        ),
    )
    AuditLog(database).record(
        actor=actor,
        action="invoice.remind",
        entity_type="invoice",
        entity_id=invoice_id,
        before={"reminders": len(reminders_for(database, invoice_id=invoice_id)) - 1},
        after={
            "reminders": len(reminders_for(database, invoice_id=invoice_id)),
            "sent_on": day.isoformat(),
            "channel": channel,
            "outstanding_cents": owed,
        },
    )
    return reminder_id


def reminders_for(database: Database, *, invoice_id: str) -> list[dict[str, Any]]:
    """Every reminder recorded against one invoice, oldest first."""
    rows = database.query_all(
        """
        SELECT id, sent_on, channel, note, created_at
        FROM invoice_reminders
        WHERE invoice_id = ?
        ORDER BY sent_on, created_at
        """,
        (invoice_id,),
    )
    return [
        {
            "id": row["id"],
            "sent_on": row["sent_on"],
            "channel": row["channel"],
            "note": row["note"],
        }
        for row in rows
    ]


def chase_list(
    database: Database, *, at: str, client_id: str | None = None, skip_planned: bool = False
) -> list[dict[str, Any]]:
    """Invoices past their due date on ``at``, with what is owed and when we last asked.

    This is the sheet a credit controller works from: the oldest debt first, the amount
    still owed beside it, and the last reminder and how many there have been. An invoice
    that has been chased for weeks and an invoice nobody has touched look the same in
    the aging report; they do not look the same here.

    ``days_overdue`` is counted in whole days from the due date to ``at``, and the
    reminder columns are ``None`` and ``0`` for an invoice nobody has asked about yet.

    An invoice on a payment plan carries the next promised installment and is marked, because
    a client paying to a schedule should not be chased for the whole balance; ``skip_planned``
    leaves those rows out for the run that records reminders.
    """
    moment = parse_date(at)
    plan_clause = "AND p.id IS NULL" if skip_planned else ""
    rows = as_of(
        database,
        at,
        f"""
        SELECT i.id AS id, i.number AS number, c.code AS client, i.due_date AS due_date,
               i.total_cents AS total_cents, i.paid_cents AS paid_cents,
               i.credited_cents AS credited_cents,
               p.first_on AS plan_first_on, p.every_days AS plan_every_days,
               p.installments AS plan_installments,
               (SELECT max(r.sent_on) FROM invoice_reminders r WHERE r.invoice_id = i.id)
                   AS last_reminder_on,
               (SELECT count(*) FROM invoice_reminders r WHERE r.invoice_id = i.id)
                   AS reminders
        FROM invoices i
        JOIN clients c ON c.id = i.client_id
        LEFT JOIN invoice_plans p ON p.invoice_id = i.id AND p.released_on IS NULL
        WHERE i.status IN ('issued', 'part_paid')
          AND i.due_date < ?
          AND (? IS NULL OR i.client_id = ?)
          {plan_clause}
        ORDER BY i.due_date, i.number
        """,  # nosec B608 - the clause is a fixed string chosen here, the values are bound
        (moment.isoformat(), client_id, client_id),
    )
    chased = [
        {
            "invoice": row["number"],
            "client": row["client"],
            "due_date": row["due_date"],
            "days_overdue": (moment - parse_date(str(row["due_date"]))).days,
            "outstanding_cents": outstanding_cents(
                total_cents=int(str(row["total_cents"])),
                paid_cents=int(str(row["paid_cents"])),
                credited_cents=int(str(row["credited_cents"])),
            ),
            "last_reminder_on": row["last_reminder_on"],
            "reminders": int(str(row["reminders"])),
            "plan_next_on": _plan_next_on(row, moment),
        }
        for row in rows
    ]
    chased.sort(key=lambda item: (-int(item["days_overdue"]), str(item["invoice"])))
    return chased


def reminders_in_window(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Every reminder recorded inside the window, with whether the invoice was paid after it.

    A chase is only worth its postage if it works, so this is the log read back: which
    invoices were asked about, by which route, how many times in total, and whether the money
    arrived afterwards. ``paid_after`` is the day the invoice was settled if it has been, and
    an empty string if it has not - which is the row the office acts on.

    The settlement day is the day the last live allocation's payment was received, so a
    reversal puts the invoice back among the ones that have not paid.
    """
    start, end = day_window(since, until)
    clauses = ["r.sent_on >= ?", "r.sent_on <= ?"]
    parameters: list[object] = [start, end]
    if client_code is not None:
        clauses.append("i.client_id = ?")
        parameters.append(client_id_by_code(database, client_code))
    rows = as_of(
        database,
        end,
        f"""
        SELECT r.sent_on AS sent_on, r.channel AS channel, r.note AS note,
               i.number AS invoice, c.code AS client, i.total_cents AS total_cents,
               i.paid_cents AS paid_cents, i.credited_cents AS credited_cents,
               (SELECT count(*) FROM invoice_reminders other WHERE other.invoice_id = i.id)
                   AS reminders,
               (SELECT max(p.received_on) FROM payment_allocations a
                  JOIN payments p ON p.id = a.payment_id
                 WHERE a.invoice_id = i.id AND p.status <> 'reversed'
                   AND a.reversed_at IS NULL) AS paid_on
        FROM invoice_reminders r
        JOIN invoices i ON i.id = r.invoice_id
        JOIN clients c ON c.id = i.client_id
        WHERE {" AND ".join(clauses)}
        ORDER BY r.sent_on, i.number
        """,  # nosec B608 - the clauses are fixed strings, the values are bound
        tuple(parameters),
    )
    return [
        {
            "sent_on": str(row["sent_on"]),
            "invoice": str(row["invoice"]),
            "client": str(row["client"]),
            "channel": str(row["channel"]),
            "reminders": int(str(row["reminders"])),
            "outstanding_cents": outstanding_cents(
                total_cents=int(str(row["total_cents"])),
                paid_cents=int(str(row["paid_cents"])),
                credited_cents=int(str(row["credited_cents"])),
            ),
            "paid_after": str(row["paid_on"] or ""),
            "note": str(row["note"] or ""),
        }
        for row in rows
    ]


def _plan_next_on(row: sqlite3.Row, moment: date) -> str | None:
    """The next promised installment for a planned invoice, or ``None`` when there is no plan."""
    first_on = row["plan_first_on"]
    if first_on is None:
        return None
    return next_installment(
        first_on=parse_date(str(first_on)),
        every_days=int(str(row["plan_every_days"])),
        installments=int(str(row["plan_installments"])),
        moment=moment,
    )


CHASE_EFFECT_SQL = """
    WITH sent AS (
        SELECT r.sent_on AS sent_on,
               r.invoice_id AS invoice_id,
               c.code AS client,
               c.name AS name,
               (SELECT max(p.received_on) FROM payment_allocations a
                  JOIN payments p ON p.id = a.payment_id
                 WHERE a.invoice_id = r.invoice_id AND p.status <> 'reversed'
                   AND a.reversed_at IS NULL) AS paid_on
        FROM invoice_reminders r
        JOIN invoices i ON i.id = r.invoice_id
        JOIN clients c ON c.id = i.client_id
        WHERE r.sent_on >= ? AND r.sent_on <= ?
          AND (? IS NULL OR c.id = ?)
    )
    SELECT client,
           name,
           count(*) AS reminders,
           count(DISTINCT invoice_id) AS invoices,
           count(DISTINCT CASE WHEN paid_on IS NOT NULL THEN invoice_id END) AS paid_after,
           count(DISTINCT CASE WHEN paid_on IS NULL THEN invoice_id END) AS still_open,
           avg(CASE WHEN paid_on IS NOT NULL
                    THEN julianday(paid_on) - julianday(sent_on) END) AS mean_days
    FROM sent
    GROUP BY client
    ORDER BY still_open DESC, reminders DESC, client
"""


def chase_effect(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client: the reminders sent, the invoices they were about, and what came of them.

    `report reminders` is the log read back one reminder at a time. This is the same window added
    up per account, which is the question the office asks when it decides who to ring rather than
    write to: an account that pays two days after every reminder and one that has never paid after
    one look the same in a list of reminders sent.
    """
    start, end = day_window(since, until)
    client_id = None if client_code is None else client_id_by_code(database, client_code)
    rows: list[dict[str, Any]] = []
    for row in as_of(database, end, CHASE_EFFECT_SQL, (start, end, client_id, client_id)):
        invoices = int(str(row["invoices"]))
        paid_after = int(str(row["paid_after"]))
        rows.append(
            {
                "client": str(row["client"]),
                "name": str(row["name"]),
                "reminders": int(str(row["reminders"])),
                "invoices": invoices,
                "paid_after": paid_after,
                "still_open": int(str(row["still_open"])),
                "paid_bp": 0 if invoices == 0 else paid_after * 10_000 // invoices,
                "mean_days": round(float(str(row["mean_days"] or 0)), 1),
            }
        )
    return rows
