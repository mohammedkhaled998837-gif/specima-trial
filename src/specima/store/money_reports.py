"""Money reports: what is owed, and what was invoiced and paid.

These are the reports an accountant asks for, and they share one definition of a
debt with :mod:`specima.domain.balance`: an invoice owes `total - paid - credited`,
with paid counted on the day the money was received and credited on the day the
credit note was issued. `aging` buckets that figure by lateness and `receivables`
groups it by client, so the two cannot disagree; `revenue_by_client` answers the
other question: what was invoiced and settled for a period of issue.
"""

import json
from datetime import date
from typing import Any

from specima.clock import parse_date
from specima.domain.balance import outstanding_cents
from specima.store.base import Database
from specima.store.lookup import client_id_by_code
from specima.store.payment_ledger import unapplied_payments
from specima.store.reports import day_window


def _outstanding_rows(database: Database, *, at: date) -> list[Any]:
    """Every invoice that existed on a day, with what was applied to it by then.

    Paid is what was allocated to the invoice, counted on the day the money was
    received - the business date, not the day the clerk typed the allocation.
    Cash that arrived and was not applied is the client's credit, not an
    invoice's settlement, so it is not here. Credited is the credit notes issued
    by that day. Both are read as of the report date, so an invoice aged at the
    end of March does not see April's cash.
    """
    moment = at.isoformat()
    return database.query_all(
        """
        SELECT i.number AS number, i.client_id AS client_id, i.due_date AS due_date,
               i.total_cents AS total_cents, i.status AS status,
               coalesce((SELECT sum(a.amount_cents)
                         FROM payment_allocations a
                         JOIN payments p ON p.id = a.payment_id
                         WHERE a.invoice_id = i.id AND p.received_on <= ?
                           AND p.status <> 'reversed'
                           AND a.reversed_at IS NULL), 0) AS paid_cents,
               coalesce((SELECT sum(c.amount_cents) FROM credit_notes c
                         WHERE c.invoice_id = i.id AND c.issued_on <= ?), 0) AS credited_cents
        FROM invoices i
        WHERE i.status NOT IN ('draft', 'void') AND i.issue_date <= ?
        ORDER BY i.due_date, i.number
        """,
        (moment, moment, moment),
    )


def open_invoices(database: Database, *, at: str) -> list[dict[str, Any]]:
    """Every invoice still owing money on a day, with the balance and the due date.

    One function answers "what is still owed" so the reports that read it - aging,
    receivables, the collection forecast - cannot disagree about which invoices count or
    what they owe: a draft was never sent, a void invoice asked for nothing, and an
    invoice whose balance reached zero owes nothing.
    """
    moment = parse_date(at[:10])
    rows: list[dict[str, Any]] = []
    for row in _outstanding_rows(database, at=moment):
        owed = outstanding_cents(
            total_cents=int(row["total_cents"]),
            paid_cents=int(row["paid_cents"]),
            credited_cents=int(row["credited_cents"]),
        )
        if owed == 0:
            continue
        rows.append(
            {
                "number": str(row["number"]),
                "client_id": str(row["client_id"]),
                "due_date": str(row["due_date"]),
                "outstanding_cents": owed,
            }
        )
    return rows


def aging(database: Database, *, at: str, client_code: str | None = None) -> list[dict[str, Any]]:
    """Outstanding invoices bucketed by how long they have been due.

    Buckets are calendar days past the due date, and the amounts are what was
    still owed on the report's own date: the balance rule's figure
    (total - paid - credited), with paid and credited read as of that day. A
    voided invoice never asked for money and a draft has not been sent, so neither
    is aged.
    """
    moment = parse_date(at[:10])
    buckets = (
        ("current", 0, 0),
        ("1-30", 1, 30),
        ("31-60", 31, 60),
        ("61-90", 61, 90),
        ("90+", 91, 10**6),
    )
    summary = {name: 0 for name, _, _ in buckets}
    only = None if client_code is None else client_id_by_code(database, client_code)
    for row in open_invoices(database, at=at):
        if only is not None and str(row["client_id"]) != only:
            continue
        owed = int(row["outstanding_cents"])
        late = (moment - parse_date(str(row["due_date"]))).days
        for name, low, high in buckets:
            if low <= late <= high:
                summary[name] += owed
                break
        else:
            summary["current"] += owed
    return [{"bucket": name, "outstanding_cents": total} for name, total in summary.items()]


def receivables(
    database: Database, *, at: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """What each client owed on a day, oldest invoice first.

    The per-client figure is the sum of that client's invoice balances as of the
    day, which is the same rule `aging` buckets and the same one `invoice show`
    prints for one invoice. Cash that arrived and was not applied is not here: it
    is the client's credit, and `report statement` shows it as received.
    """
    totals: dict[str, dict[str, Any]] = {}
    only = None if client_code is None else client_id_by_code(database, client_code)
    for row in open_invoices(database, at=at):
        if only is not None and str(row["client_id"]) != only:
            continue
        entry = totals.setdefault(
            str(row["client_id"]),
            {
                "client_id": str(row["client_id"]),
                "invoices": 0,
                "outstanding_cents": 0,
                "oldest_due": str(row["due_date"]),
            },
        )
        entry["invoices"] = int(entry["invoices"]) + 1
        entry["outstanding_cents"] = int(entry["outstanding_cents"]) + int(row["outstanding_cents"])
        entry["oldest_due"] = min(str(entry["oldest_due"]), str(row["due_date"]))
    codes = {
        str(row["id"]): (str(row["code"]), str(row["name"]))
        for row in database.query_all("SELECT id, code, name FROM clients")
    }
    rows = [
        {
            "client": codes.get(entry["client_id"], ("?", "?"))[0],
            "name": codes.get(entry["client_id"], ("?", "?"))[1],
            "invoices": entry["invoices"],
            "oldest_due": entry["oldest_due"],
            "outstanding_cents": entry["outstanding_cents"],
        }
        for entry in totals.values()
        if int(entry["outstanding_cents"]) > 0
    ]
    return sorted(rows, key=lambda row: (-int(str(row["outstanding_cents"])), str(row["client"])))


def late_fees(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Every late fee charged inside the window, with the invoice it was charged for.

    A fee is a document of its own, so the record of it is the audit entry the charge left:
    which invoice it was charged for, how many days late, at what rate and for how much. That
    is the list a client's query is answered from, and the figure the office reads when it
    asks whether charging interest is worth the argument.
    """
    start, end = day_window(since, until)
    clauses = [
        "a.action = 'invoice.late_fee'",
        "substr(a.at, 1, 10) >= ?",
        "substr(a.at, 1, 10) <= ?",
    ]
    parameters: list[object] = [start, end]
    if client_code is not None:
        clauses.append("c.id = ?")
        parameters.append(client_id_by_code(database, client_code))
    rows = database.query_all(
        f"""
        SELECT substr(a.at, 1, 10) AS day, a.after_json AS after_json,
               i.number AS fee_invoice, c.code AS client
        FROM audit_entries a
        JOIN invoices i ON i.id = a.entity_id
        JOIN clients c ON c.id = i.client_id
        WHERE {" AND ".join(clauses)}
        ORDER BY a.at, i.number
        """,  # nosec B608 - the clauses are fixed strings, the values are bound
        tuple(parameters),
    )
    listed: list[dict[str, Any]] = []
    for row in rows:
        try:
            payload = json.loads(str(row["after_json"]))
        except json.JSONDecodeError:
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        listed.append(
            {
                "day": str(row["day"]),
                "fee_invoice": str(row["fee_invoice"]),
                "client": str(row["client"]),
                "charged_for": str(payload.get("charged_for", "")),
                "days_late": int(payload.get("days_late", 0)),
                "rate_bp": int(payload.get("rate_bp", 0)),
                "amount_cents": int(payload.get("amount_cents", 0)),
                "total_cents": int(payload.get("total_cents", 0)),
            }
        )
    return listed


def writeoff_candidates(
    database: Database, *, at: str, min_days: int = 90, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Invoices overdue long enough that the office should decide whether to keep chasing.

    A write-off is a decision, and the report that precedes it is a list: what is still owed,
    by whom, for how long, and whether anyone has asked about it lately. The order is the
    amount, because the decision is taken on money, not on age.

    ``min_days`` is the line the office draws - 90 days by default - and an invoice younger
    than that is not a candidate however much it is worth.
    """
    moment = parse_date(at[:10])
    only = None if client_code is None else client_id_by_code(database, client_code)
    names = {
        str(row["id"]): str(row["code"])
        for row in database.query_all("SELECT id, code FROM clients")
    }
    chased = {
        str(row["invoice_id"]): str(row["last_on"] or "")
        for row in database.query_all(
            "SELECT invoice_id, max(sent_on) AS last_on FROM invoice_reminders GROUP BY invoice_id"
        )
    }
    numbers = {
        str(row["id"]): str(row["number"])
        for row in database.query_all("SELECT id, number FROM invoices")
    }
    candidates: list[dict[str, Any]] = []
    for row in open_invoices(database, at=at):
        if only is not None and str(row["client_id"]) != only:
            continue
        late = (moment - parse_date(str(row["due_date"]))).days
        if late < min_days:
            continue
        invoice_id = ""
        for ident, number in numbers.items():
            if number == row["number"]:
                invoice_id = ident
                break
        candidates.append(
            {
                "invoice": str(row["number"]),
                "client": names.get(str(row["client_id"]), "?"),
                "due_date": str(row["due_date"]),
                "days_late": late,
                "outstanding_cents": int(row["outstanding_cents"]),
                "last_reminder_on": chased.get(invoice_id, ""),
            }
        )
    return sorted(candidates, key=lambda row: (-int(row["outstanding_cents"]), str(row["invoice"])))


def client_credit(database: Database, *, at: str) -> list[dict[str, Any]]:
    """Money each client is holding with us, as of a day, biggest credit first.

    This is the other side of the receivables report: cash that arrived and no invoice has
    claimed. A client with 20,000 owed and 5,000 sitting unapplied does not owe 20,000 in
    any conversation the office is about to have, and a statement that does not say so is
    the one the client corrects.

    Only money received on or before ``at`` counts, so the report can be read for a past
    day rather than only for today, and a payment that has been refunded or reversed is not
    credit - it has gone back out.
    """
    moment = parse_date(at)
    rows = database.query_all(
        """
        SELECT c.code AS client, c.name AS name, count(*) AS payments,
               min(p.received_on) AS oldest_on, sum(p.amount_cents) AS received_cents,
               coalesce(sum((SELECT sum(a.amount_cents) FROM payment_allocations a
                             WHERE a.payment_id = p.id AND a.reversed_at IS NULL)), 0)
                   AS allocated_cents
        FROM payments p
        JOIN clients c ON c.id = p.client_id
        WHERE p.status != 'reversed' AND p.received_on <= ?
        GROUP BY c.code, c.name
        """,
        (moment.isoformat(),),
    )
    refunded = _refunded_by_client(database, moment=moment)
    held: list[dict[str, Any]] = []
    for row in rows:
        client = str(row["client"])
        unapplied = (
            int(str(row["received_cents"]))
            - int(str(row["allocated_cents"]))
            - refunded.get(client, 0)
        )
        if unapplied <= 0:
            continue
        held.append(
            {
                "client": client,
                "name": row["name"],
                "payments": int(str(row["payments"])),
                "oldest_on": row["oldest_on"],
                "credit_cents": unapplied,
            }
        )
    held.sort(key=lambda item: (-int(item["credit_cents"]), str(item["client"])))
    return held


def _refunded_by_client(database: Database, *, moment: date) -> dict[str, int]:
    """Refunds paid out of a client's money, up to a day, keyed by client code."""
    rows = database.query_all(
        """
        SELECT c.code AS client, coalesce(sum(r.amount_cents), 0) AS refunded_cents
        FROM payment_refunds r
        JOIN payments p ON p.id = r.payment_id
        JOIN clients c ON c.id = p.client_id
        WHERE r.refunded_on <= ?
        GROUP BY c.code
        """,
        (moment.isoformat(),),
    )
    return {str(row["client"]): int(str(row["refunded_cents"])) for row in rows}


CREDIT_BUCKETS = (("0-30", 0, 30), ("31-60", 31, 60), ("61-90", 61, 90), ("90+", 91, 10**6))


def credit_age(database: Database, *, at: str) -> list[dict[str, Any]]:
    r"""How long each client's unapplied money has been sitting with us.

    Credit is only a problem once it is old: a transfer from last week is money in flight, the
    same transfer from last year is either a client who overpaid and forgot or an account that
    will ask for it back. This buckets every unapplied payment by the days between the day it
    arrived and the day asked about, so the office can see how much of the credit is fresh and
    how much of it needs a letter.

    Reversed payments are not credit and refunded money has gone back out, so neither is
    counted - the balance is the same figure \`report client-credit\` sums per client.
    """
    moment = parse_date(at[:10])
    totals = {name: 0 for name, _, _ in CREDIT_BUCKETS}
    counts = {name: 0 for name, _, _ in CREDIT_BUCKETS}
    for row in unapplied_payments(database):
        age = (moment - parse_date(str(row["received_on"]))).days
        if age < 0:
            continue
        for name, low, high in CREDIT_BUCKETS:
            if low <= age <= high:
                totals[name] += int(row["unapplied_cents"])
                counts[name] += 1
                break
    return [
        {"bucket": name, "payments": counts[name], "unapplied_cents": totals[name]}
        for name, _, _ in CREDIT_BUCKETS
    ]
