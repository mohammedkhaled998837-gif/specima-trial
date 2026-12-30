"""A payment plan: the schedule the office agreed instead of chasing.

An invoice a client cannot settle on its due date is often not a bad debt, it is an
arrangement, and the difference matters twice: the chase list must stop asking for money
the client is paying to a schedule, and the forecast must count the installments on the
days they were promised rather than on the day the invoice fell due.

Three rules keep the row worth keeping:

* a plan divides what the invoice still owes on the day it was agreed, not what it was
  billed for, so a part payment made first is not paid twice;
* it cannot be agreed on an invoice that owes nothing - that is a settled debt, not a plan;
* it cannot start before the day it was agreed, because a schedule whose first installment
  has already passed is a record of a broken promise rather than a plan.

The installments are a division of the agreed amount, in whole cents, with the remainder
on the last one, so the schedule always adds up to exactly the amount it divided.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from specima.clock import format_instant, parse_date
from specima.domain.balance import outstanding_cents
from specima.errors import InputError, RuleViolation, require_found
from specima.ids import new_id
from specima.money import format_cents_plain as cents_to_text
from specima.store.audit import AuditLog
from specima.store.base import Database
from specima.store.billing import BillingRepository
from specima.store.validation import require_date_not_after, require_int_in_range, require_text

__all__ = [
    "MAX_EVERY_DAYS",
    "MAX_INSTALLMENTS",
    "agree_plan",
    "change_plan",
    "next_installment",
    "plan_for",
    "record_installment",
    "release_plan",
]

MAX_INSTALLMENTS = 60
MAX_EVERY_DAYS = 180


def agree_plan(
    database: Database,
    *,
    actor: str,
    invoice_id: str,
    agreed_on: str,
    first_on: str,
    installments: int,
    every_days: int = 30,
    note: str | None = None,
) -> dict[str, Any]:
    """Record a schedule for what one invoice still owes, and audit it."""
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
    today = parse_date(database.now_text()[:10])
    agreed = require_date_not_after(
        parse_date(agreed_on),
        today,
        message="a plan cannot be agreed in the future",
        field="agreed_on",
        invoice=invoice["number"],
    )
    first = parse_date(first_on)
    if first < agreed:
        raise RuleViolation(
            "the first installment cannot fall before the plan was agreed",
            agreed_on=agreed.isoformat(),
            first_on=first.isoformat(),
            invoice=invoice["number"],
        )
    count = require_int_in_range(installments, "installments", minimum=2, maximum=MAX_INSTALLMENTS)
    step = require_int_in_range(every_days, "every_days", minimum=1, maximum=MAX_EVERY_DAYS)
    if str(invoice["status"]) in ("draft", "void"):
        raise RuleViolation(
            "only an issued invoice can be put on a plan",
            invoice=invoice["number"],
            status=invoice["status"],
        )
    owed = outstanding_cents(
        total_cents=int(str(invoice["total_cents"])),
        paid_cents=int(str(invoice["paid_cents"])),
        credited_cents=int(str(invoice["credited_cents"])),
    )
    if owed <= 0:
        raise RuleViolation("this invoice owes nothing to plan", invoice=invoice["number"])
    if plan_for(database, invoice_id=invoice_id) is not None:
        raise RuleViolation("this invoice is already on a plan", invoice=invoice["number"])
    plan_id = new_id("pln", clock=database.clock)
    database.execute(
        """
        INSERT INTO invoice_plans (
            id, invoice_id, agreed_on, first_on, every_days, installments, amount_cents,
            note, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            plan_id,
            invoice_id,
            agreed.isoformat(),
            first.isoformat(),
            step,
            count,
            owed,
            None if note is None else require_text(note, "plan note"),
            format_instant(database.clock.now()),
        ),
    )
    AuditLog(database).record(
        actor=actor,
        action="invoice.plan",
        entity_type="invoice",
        entity_id=invoice_id,
        before={"plan": None},
        after={
            "installments": count,
            "every_days": step,
            "first_on": first.isoformat(),
            "amount_cents": owed,
        },
    )
    agreed_plan = plan_for(database, invoice_id=invoice_id)
    if agreed_plan is None:  # pragma: no cover - the row was just written
        raise RuleViolation("the plan did not persist", invoice=invoice["number"])
    return agreed_plan


def plan_for(database: Database, *, invoice_id: str) -> dict[str, Any] | None:
    """The live plan on one invoice, with its installments worked out.

    ``schedule`` is the installment list - one row per payment, its day and its amount - so
    a caller that has to send a client the dates does not have to redo the arithmetic. A
    released plan is not live and is not returned; the row stays so the history shows the
    arrangement existed.
    """
    row = database.query_one(
        """
        SELECT p.id AS id, p.invoice_id AS invoice_id, i.number AS number, c.code AS client,
               p.agreed_on AS agreed_on, p.first_on AS first_on, p.every_days AS every_days,
               p.installments AS installments, p.amount_cents AS amount_cents, p.note AS note
        FROM invoice_plans p
        JOIN invoices i ON i.id = p.invoice_id
        JOIN clients c ON c.id = i.client_id
        WHERE p.invoice_id = ? AND p.released_on IS NULL
        """,
        (invoice_id,),
    )
    if row is None:
        return None
    return {
        "id": row["id"],
        "invoice": row["number"],
        "client": row["client"],
        "agreed_on": row["agreed_on"],
        "first_on": row["first_on"],
        "every_days": int(str(row["every_days"])),
        "installments": int(str(row["installments"])),
        "amount_cents": int(str(row["amount_cents"])),
        "note": row["note"],
        "schedule": _schedule(
            first_on=parse_date(str(row["first_on"])),
            every_days=int(str(row["every_days"])),
            installments=int(str(row["installments"])),
            amount_cents=int(str(row["amount_cents"])),
        ),
    }


def release_plan(
    database: Database, *, actor: str, invoice_id: str, released_on: str, reason: str
) -> dict[str, Any]:
    """End a plan: the schedule stops counting and the invoice is chased again.

    The row stays with the day and the reason, because a client taken off a schedule and
    chased is a decision somebody made and may have to explain.
    """
    plan = plan_for(database, invoice_id=invoice_id)
    if plan is None:
        raise RuleViolation("this invoice is not on a plan", invoice_id=invoice_id)
    day = require_date_not_after(
        parse_date(released_on),
        parse_date(database.now_text()[:10]),
        message="a plan cannot be released in the future",
        field="released_on",
        invoice=plan["invoice"],
    )
    database.execute(
        """
        UPDATE invoice_plans
        SET released_on = ?, released_reason = ?
        WHERE invoice_id = ? AND released_on IS NULL
        """,
        (day.isoformat(), require_text(reason, "release reason"), invoice_id),
    )
    AuditLog(database).record(
        actor=actor,
        action="invoice.plan-release",
        entity_type="invoice",
        entity_id=invoice_id,
        before={"plan": plan["id"], "installments": plan["installments"]},
        after={"released_on": day.isoformat(), "reason": reason},
    )
    return {"invoice": plan["invoice"], "released_on": day.isoformat(), "reason": reason}


def _schedule(
    *, first_on: date, every_days: int, installments: int, amount_cents: int
) -> list[dict[str, Any]]:
    """Divide an amount into installments, the remainder on the last one."""
    base = amount_cents // installments
    rows: list[dict[str, Any]] = []
    for number in range(1, installments + 1):
        last = number == installments
        rows.append(
            {
                "number": number,
                "due_on": (first_on + timedelta(days=every_days * (number - 1))).isoformat(),
                "amount_cents": amount_cents - base * (installments - 1) if last else base,
            }
        )
    return rows


def next_installment(
    *, first_on: date, every_days: int, installments: int, moment: date
) -> str | None:
    """The first installment day on or after ``moment``, or ``None`` when they have all passed."""
    for number in range(installments):
        day = first_on + timedelta(days=every_days * number)
        if day >= moment:
            return day.isoformat()
    return None


def _installments_before(*, schedule: list[dict[str, Any]], moment: date) -> int:
    """How many installments had fallen due before ``moment``."""
    return sum(1 for item in schedule if parse_date(str(item["due_on"])) < moment)


def change_plan(
    database: Database,
    *,
    actor: str,
    invoice_id: str,
    agreed_on: str,
    first_on: str,
    installments: int,
    every_days: int = 30,
    reason: str,
    note: str | None = None,
) -> dict[str, Any]:
    """Replace the plan on an invoice with a new one, in one step.

    A client who misses the first schedule usually gets a second one, and doing that by hand
    means releasing the old plan and agreeing the new one in two commands - with a window in
    between where the invoice is on no plan at all and a chase run could pick it up.

    So the release and the agreement happen together: the old row is ended with the reason and
    the new one divides what the invoice owes now, which is what the old schedule promised minus
    whatever has been paid since. The old plan is not deleted; it is the record of an
    arrangement that was replaced, and its reason is why.
    """
    previous = plan_for(database, invoice_id=invoice_id)
    if previous is None:
        raise RuleViolation("this invoice is not on a plan", invoice_id=invoice_id)
    day = require_date_not_after(
        parse_date(agreed_on),
        parse_date(database.now_text()[:10]),
        message="a plan cannot be agreed in the future",
        field="agreed_on",
        invoice=previous["invoice"],
    )
    with database.transaction():
        release_plan(
            database,
            actor=actor,
            invoice_id=invoice_id,
            released_on=day.isoformat(),
            reason=reason,
        )
        return agree_plan(
            database,
            actor=actor,
            invoice_id=invoice_id,
            agreed_on=day.isoformat(),
            first_on=first_on,
            installments=installments,
            every_days=every_days,
            note=note,
        )


def record_installment(
    database: Database,
    *,
    actor: str,
    invoice_id: str,
    installment: int,
    received_on: str,
    method: str,
    reference: str | None = None,
) -> dict[str, Any]:
    """Record one installment of a plan as money received and applied, in one step.

    The office takes the call, hears "the second one went through", and has to write two rows:
    the payment that arrived and the allocation that claims it. Doing that by hand is how an
    installment gets recorded as received and left unapplied, so the schedule reads behind while
    the bank is ahead.

    The amount is the installment's own, so the money and the promise cannot disagree; the
    reference defaults to the invoice number and the installment, which is what the client will
    quote back. The invoice is re-read after the allocation, so the answer is the state the
    payment left behind rather than the state it found.
    """
    plan = plan_for(database, invoice_id=invoice_id)
    if plan is None:
        raise RuleViolation("this invoice is not on a plan", invoice_id=invoice_id)
    schedule = plan["schedule"]
    if installment < 1 or installment > len(schedule):
        raise InputError(
            "that installment is not on the schedule",
            installment=installment,
            installments=len(schedule),
        )
    due = schedule[installment - 1]
    invoice = require_found(
        database.query_one(
            """
            SELECT i.number AS number, i.client_id AS client_id, i.status AS status,
                   i.total_cents AS total_cents, i.paid_cents AS paid_cents,
                   i.credited_cents AS credited_cents
            FROM invoices i WHERE i.id = ?
            """,
            (invoice_id,),
        ),
        "no such invoice",
        invoice_id=invoice_id,
    )
    owed = outstanding_cents(
        total_cents=int(str(invoice["total_cents"])),
        paid_cents=int(str(invoice["paid_cents"])),
        credited_cents=int(str(invoice["credited_cents"])),
    )
    amount_cents = int(due["amount_cents"])
    if owed < amount_cents:
        raise RuleViolation(
            "the invoice owes less than that installment",
            invoice=invoice["number"],
            outstanding_cents=owed,
            installment_cents=amount_cents,
        )
    billing = BillingRepository(database)
    payment_id = billing.record_payment(
        actor=actor,
        client_id=str(invoice["client_id"]),
        amount=cents_to_text(amount_cents),
        method=method,
        received_on=received_on,
        reference=reference or f"{invoice['number']}/{installment}",
    )
    settled = billing.allocate(
        actor=actor,
        payment_id=payment_id,
        invoice_id=invoice_id,
        amount=cents_to_text(amount_cents),
    )
    AuditLog(database).record(
        actor=actor,
        action="invoice.plan-installment",
        entity_type="invoice",
        entity_id=invoice_id,
        after={
            "installment": installment,
            "due_on": due["due_on"],
            "amount_cents": amount_cents,
            "payment_id": payment_id,
            "received_on": received_on,
        },
    )
    return {
        "invoice": settled.number,
        "installment": installment,
        "due_on": due["due_on"],
        "amount_cents": amount_cents,
        "payment_id": payment_id,
        "paid_cents": settled.paid_cents,
        "outstanding_cents": settled.outstanding_cents,
        "status": settled.status,
    }


def _schedule_for(row: sqlite3.Row) -> list[dict[str, Any]]:
    """The installment list a stored plan promises, from the row that holds it."""
    return _schedule(
        first_on=parse_date(str(row["first_on"])),
        every_days=int(str(row["every_days"])),
        installments=int(str(row["installments"])),
        amount_cents=int(str(row["amount_cents"])),
    )
