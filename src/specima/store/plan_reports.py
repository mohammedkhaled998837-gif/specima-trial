"""The plan read models: what the schedules promise, and how they went.

The write side - agreeing, replacing, releasing and recording an installment - is in
:mod:`specima.store.plans`. This module answers the questions the office asks about the
schedules afterwards: the live ones, the ones behind, what they promise by month and by
account, and the history of one invoice. It reads the same rows through the same helpers, so a
schedule cannot be counted one way here and another way there.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from specima.clock import parse_date
from specima.domain.balance import outstanding_cents
from specima.errors import InputError, RuleViolation
from specima.store.base import Database
from specima.store.lookup import client_filter
from specima.store.money_days import as_of
from specima.store.plans import _installments_before, _schedule, _schedule_for

__all__ = [
    "late_installments",
    "plan_book",
    "plan_history",
    "plan_schedule_by_client",
    "plans_at",
]


def plans_at(
    database: Database, *, at: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Every live plan, with the installment due next from ``at`` and what is still owed.

    This is the sheet the office checks a client's word against: which invoices are on a
    schedule, when the next payment was promised, and how much of the invoice is still
    outstanding today. A plan whose installments have all fallen due shows ``None`` for the
    next day, which is the row that needs a conversation rather than a reminder.
    """
    moment = parse_date(at)
    clauses = ["p.released_on IS NULL", "i.status <> 'void'"]
    parameters: list[object] = []
    client_filter(database, clauses, parameters, client_code)
    rows = as_of(
        database,
        at,
        f"""
        SELECT p.invoice_id AS invoice_id, i.number AS number, c.code AS client,
               p.agreed_on AS agreed_on, p.first_on AS first_on, p.every_days AS every_days,
               p.installments AS installments, p.amount_cents AS amount_cents,
               i.total_cents AS total_cents, i.paid_cents AS paid_cents,
               i.credited_cents AS credited_cents
        FROM invoice_plans p
        JOIN invoices i ON i.id = p.invoice_id
        JOIN clients c ON c.id = i.client_id
        WHERE {" AND ".join(clauses)}
        ORDER BY p.first_on, i.number
        """,  # nosec B608 - the clauses are fixed strings, the values are bound
        tuple(parameters),
    )
    plans: list[dict[str, Any]] = []
    for row in rows:
        first = parse_date(str(row["first_on"]))
        step = int(str(row["every_days"]))
        count = int(str(row["installments"]))
        amount = int(str(row["amount_cents"]))
        schedule = _schedule(
            first_on=first, every_days=step, installments=count, amount_cents=amount
        )
        paid_installments = _installments_before(schedule=schedule, moment=moment)
        next_row = next(
            (item for item in schedule if parse_date(str(item["due_on"])) >= moment), None
        )
        plans.append(
            {
                "invoice": str(row["number"]),
                "client": str(row["client"]),
                "agreed_on": str(row["agreed_on"]),
                "installments": count,
                "every_days": step,
                "amount_cents": amount,
                "paid_installments": paid_installments,
                "next_on": None if next_row is None else next_row["due_on"],
                "next_cents": 0 if next_row is None else next_row["amount_cents"],
                "outstanding_cents": outstanding_cents(
                    total_cents=int(str(row["total_cents"])),
                    paid_cents=int(str(row["paid_cents"])),
                    credited_cents=int(str(row["credited_cents"])),
                ),
            }
        )
    return plans


def _credited_between(
    database: Database, *, invoice_id: str, since: str, until: str | None = None
) -> int:
    """Credit notes issued against one invoice in a window: they settle debt as payments do.

    A plan divides what the invoice still owes, and a credit note takes money off the same debt.
    Counting only the allocations would chase a client for an installment a credit note has
    already covered, which is the rule `Balance.settled_cents` states for the invoice itself.
    """
    if until is None:
        total = database.scalar(
            """
            SELECT coalesce(sum(amount_cents), 0) FROM credit_postings
            WHERE invoice_id = ? AND issued_on >= ?
            """,
            (invoice_id, since),
        )
    else:
        total = database.scalar(
            """
            SELECT coalesce(sum(amount_cents), 0) FROM credit_postings
            WHERE invoice_id = ? AND issued_on >= ? AND issued_on <= ?
            """,
            (invoice_id, since, until),
        )
    return int(str(total or 0))


def late_installments(
    database: Database, *, at: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Installments a plan promised by a day that the money has not covered.

    A plan is only worth recording if somebody checks the client keeps to it. This compares
    two figures: what the schedule said would be paid by the day, and what has actually been
    applied to the invoice since the plan was agreed. The difference is the shortfall - a
    broken promise, not a late invoice, and the conversation it needs is a different one.

    Money applied before the plan was agreed is not counted twice: the plan divided what was
    left after it, so only allocations from the agreed day onward are measured against the
    schedule. An invoice whose schedule has not started yet has nothing promised and is not
    listed.
    """
    moment = parse_date(at)
    clauses = ["p.released_on IS NULL", "p.first_on <= ?", "i.status <> 'void'"]
    parameters: list[object] = [moment.isoformat()]
    client_filter(database, clauses, parameters, client_code)
    rows = as_of(
        database,
        at,
        f"""
        SELECT p.invoice_id AS invoice_id, i.number AS number, c.code AS client,
               p.agreed_on AS agreed_on, p.first_on AS first_on, p.every_days AS every_days,
               p.installments AS installments, p.amount_cents AS amount_cents,
               coalesce((SELECT sum(a.amount_cents) FROM payment_allocations a
                         JOIN payments pay ON pay.id = a.payment_id
                         WHERE a.invoice_id = p.invoice_id
                           AND a.reversed_at IS NULL
                           AND pay.status != 'reversed'
                           AND pay.received_on >= p.agreed_on), 0) AS paid_since_cents
        FROM invoice_plans p
        JOIN invoices i ON i.id = p.invoice_id
        JOIN clients c ON c.id = i.client_id
        WHERE {" AND ".join(clauses)}
        ORDER BY p.first_on, i.number
        """,  # nosec B608 - the clauses are fixed strings, the values are bound
        tuple(parameters),
    )
    late: list[dict[str, Any]] = []
    for row in rows:
        schedule = _schedule_for(row)
        promised = [item for item in schedule if parse_date(str(item["due_on"])) < moment]
        if not promised:
            continue
        promised_cents = sum(int(item["amount_cents"]) for item in promised)
        credited_since = _credited_between(
            database, invoice_id=str(row["invoice_id"]), since=str(row["agreed_on"]), until=at
        )
        paid_since = int(str(row["paid_since_cents"])) + credited_since
        shortfall = promised_cents - paid_since
        if shortfall <= 0:
            continue
        late.append(
            {
                "invoice": str(row["number"]),
                "client": str(row["client"]),
                "agreed_on": str(row["agreed_on"]),
                "installments_due": len(promised),
                "promised_cents": promised_cents,
                "paid_since_cents": paid_since,
                "shortfall_cents": shortfall,
                "oldest_unpaid_on": promised[0]["due_on"],
            }
        )
    late.sort(key=lambda item: (-int(item["shortfall_cents"]), str(item["invoice"])))
    return late


def plan_book(
    database: Database, *, at: str, months: int = 6, client_code: str | None = None
) -> list[dict[str, Any]]:
    """The money the payment plans promise, month by month from a day.

    The cash forecast reads invoices on their due dates, which is the wrong date for an invoice
    on a schedule: the client is not going to pay it when it fell due, they are going to pay the
    installments they agreed to. This is that schedule read forward - what the arrangements
    promise in each calendar month, and how many plans stand behind each figure.

    Only installments on or after ``at`` are counted, and only within the horizon, so the report
    answers "what is coming" rather than "what was promised". An installment already paid is not
    subtracted: whether the client is keeping to the schedule is
    :func:`late_installments`'s question, and one report should not answer two.
    """
    moment = parse_date(at)
    if months <= 0:
        raise InputError("the horizon must be at least one month", months=months)
    horizon = _add_months(moment, months)
    clauses = ["p.released_on IS NULL", "i.status <> 'void'"]
    parameters: list[object] = []
    client_filter(database, clauses, parameters, client_code)
    rows = as_of(
        database,
        at,
        f"""
        SELECT p.first_on AS first_on, p.every_days AS every_days,
               p.installments AS installments, p.amount_cents AS amount_cents,
               i.number AS number
        FROM invoice_plans p
        JOIN invoices i ON i.id = p.invoice_id
        WHERE {" AND ".join(clauses)}
        """,  # nosec B608 - the clauses are fixed strings, the values are bound
        tuple(parameters),
    )
    buckets: dict[str, dict[str, Any]] = {}
    for row in rows:
        schedule = _schedule_for(row)
        for installment in schedule:
            day = parse_date(str(installment["due_on"]))
            if day < moment or day >= horizon:
                continue
            month = day.strftime("%Y-%m")
            entry = buckets.setdefault(
                month,
                {"month": month, "installments": 0, "plans": set(), "expected_cents": 0},
            )
            entry["installments"] = int(entry["installments"]) + 1
            entry["expected_cents"] = int(entry["expected_cents"]) + int(
                installment["amount_cents"]
            )
            names = entry["plans"]
            if isinstance(names, set):
                names.add(str(row["number"]))
    return [
        {
            "month": entry["month"],
            "installments": entry["installments"],
            "plans": len(entry["plans"]) if isinstance(entry["plans"], set) else 0,
            "expected_cents": entry["expected_cents"],
        }
        for entry in sorted(buckets.values(), key=lambda item: str(item["month"]))
    ]


def _add_months(day: date, months: int) -> date:
    """The same day a number of months later, clamped to the end of a short month."""
    month_index = day.month - 1 + months
    year = day.year + month_index // 12
    month = month_index % 12 + 1
    day_in_month = min(day.day, _days_in_month(year, month))
    return date(year, month, day_in_month)


def _days_in_month(year: int, month: int) -> int:
    """How many days the month has, leap years included."""
    if month == 12:
        return 31
    return (date(year, month + 1, 1) - timedelta(days=1)).day


def plan_schedule_by_client(
    database: Database, *, at: str, months: int = 12
) -> list[dict[str, Any]]:
    """What the payment plans promise each client, and when the next payment is due.

    The per-account view of :func:`plan_book`: a credit controller asks one client at a time,
    and the question is how much that account has promised, how much of it falls inside the
    horizon, and on which day the next installment is due. An account whose schedules have all
    run out is not listed - there is nothing promised to wait for.
    """
    moment = parse_date(at)
    if months <= 0:
        raise InputError("the horizon must be at least one month", months=months)
    horizon = _add_months(moment, months)
    rows = as_of(
        database,
        at,
        """
        SELECT c.code AS client, c.name AS name, p.first_on AS first_on,
               p.every_days AS every_days, p.installments AS installments,
               p.amount_cents AS amount_cents
        FROM invoice_plans p
        JOIN invoices i ON i.id = p.invoice_id
        JOIN clients c ON c.id = i.client_id
        WHERE p.released_on IS NULL AND i.status<>'void'
        ORDER BY c.code, p.first_on
        """,
    )
    accounts: dict[str, dict[str, Any]] = {}
    for row in rows:
        schedule = _schedule_for(row)
        ahead = [item for item in schedule if parse_date(str(item["due_on"])) >= moment]
        if not ahead:
            continue
        client = str(row["client"])
        entry = accounts.setdefault(
            client,
            {
                "client": client,
                "name": row["name"],
                "plans": 0,
                "installments_left": 0,
                "next_on": ahead[0]["due_on"],
                "inside_horizon_cents": 0,
                "promised_cents": 0,
            },
        )
        entry["plans"] = int(entry["plans"]) + 1
        entry["installments_left"] = int(entry["installments_left"]) + len(ahead)
        entry["next_on"] = min(str(entry["next_on"]), str(ahead[0]["due_on"]))
        entry["promised_cents"] = int(entry["promised_cents"]) + sum(
            int(item["amount_cents"]) for item in ahead
        )
        entry["inside_horizon_cents"] = int(entry["inside_horizon_cents"]) + sum(
            int(item["amount_cents"]) for item in ahead if parse_date(str(item["due_on"])) < horizon
        )
    listed = [entry for entry in accounts.values() if int(entry["promised_cents"]) > 0]
    listed.sort(key=lambda item: (-int(item["promised_cents"]), str(item["client"])))
    return listed


def plan_history(database: Database, *, invoice_id: str) -> list[dict[str, Any]]:
    """Every arrangement one invoice has been on, oldest first, with how it went.

    The statement the office shows when a client says "we had an agreement": what was agreed,
    when, on what schedule, whether it was replaced or released and why, and how much of it the
    money actually covered before it ended. A plan released with a shortfall is the row that
    explains a write-off later.
    """
    moment = parse_date(database.now_text()[:10])
    rows = database.query_all(
        """
        SELECT p.id AS id, p.agreed_on AS agreed_on, p.first_on AS first_on,
               p.every_days AS every_days, p.installments AS installments,
               p.amount_cents AS amount_cents, p.note AS note,
               p.released_on AS released_on, p.released_reason AS released_reason,
               i.number AS number
        FROM invoice_plans p
        JOIN invoices i ON i.id = p.invoice_id
        WHERE p.invoice_id = ?
        ORDER BY p.agreed_on, p.created_at
        """,
        (invoice_id,),
    )
    if not rows:
        raise RuleViolation("this invoice has never been on a plan", invoice_id=invoice_id)
    history: list[dict[str, Any]] = []
    for row in rows:
        schedule = _schedule_for(row)
        cut_off = parse_date(str(row["released_on"])) if row["released_on"] else moment
        promised = [item for item in schedule if parse_date(str(item["due_on"])) < cut_off]
        promised_cents = sum(int(item["amount_cents"]) for item in promised)
        paid = as_of(
            database,
            cut_off.isoformat(),
            """
            SELECT coalesce(sum(a.amount_cents), 0)
            FROM payment_allocations a
            JOIN payments pay ON pay.id = a.payment_id
            WHERE a.invoice_id = ?
              AND a.reversed_at IS NULL
              AND pay.status != 'reversed'
              AND pay.received_on >= ?
              AND pay.received_on <= ?
            """,
            (invoice_id, str(row["agreed_on"]), cut_off.isoformat()),
        )
        paid_cents = int(str(paid[0][0] or 0)) + _credited_between(
            database,
            invoice_id=invoice_id,
            since=str(row["agreed_on"]),
            until=cut_off.isoformat(),
        )
        history.append(
            {
                "invoice": str(row["number"]),
                "agreed_on": str(row["agreed_on"]),
                "first_on": str(row["first_on"]),
                "installments": int(str(row["installments"])),
                "every_days": int(str(row["every_days"])),
                "amount_cents": int(str(row["amount_cents"])),
                "installments_due": len(promised),
                "promised_cents": promised_cents,
                "paid_cents": paid_cents,
                "shortfall_cents": max(0, promised_cents - paid_cents),
                "released_on": row["released_on"],
                "released_reason": row["released_reason"],
                "note": row["note"],
            }
        )
    return history
