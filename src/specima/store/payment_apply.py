"""Applying a payment: to one invoice, across several, or to the oldest debt.

Split from :mod:`specima.store.payments` for the reason the payment module was itself split:
recording money and spending it are two jobs. Recording is a document and a rule about what it
is worth; applying is the choice of which invoice it settles, and that choice is where an office
gets it wrong - the wrong invoice, the newest transfer instead of the oldest, or half a transfer
applied because the third line was refused.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from specima.clock import parse_date
from specima.errors import InputError, RuleViolation
from specima.ids import validate_id
from specima.money import parse_cents
from specima.store.billing_contract import Billing
from specima.store.lookup import client_id_by_code
from specima.store.payment_ledger import unapplied_payments
from specima.store.payments import _apply, allocate, apply_to_oldest


def split_payment(
    payments: Billing, *, actor: str, payment_id: str, lines: Sequence[tuple[str, str]]
) -> list[dict[str, Any]]:
    """Apply one payment across several invoices in a single step.

    One transfer often settles three invoices, and entering that as three commands leaves a
    half-applied payment behind when the third one is refused. The lines are applied in the
    order they were given, inside the caller's transaction, so either the whole transfer lands
    or none of it does - and the refusal names the invoice that could not take its share.

    Each line is the allocation rule itself: never more than the invoice owes, never more than
    the payment has left. Nothing here re-implements that.
    """
    if not lines:
        raise InputError("a split needs at least one invoice", payment_id=payment_id)
    applied: list[dict[str, Any]] = []
    for invoice_id, amount in lines:
        invoice = allocate(
            payments, actor=actor, payment_id=payment_id, invoice_id=invoice_id, amount=amount
        )
        applied.append(
            {
                "invoice": invoice.number,
                "amount_cents": parse_cents(amount),
                "status": invoice.status,
                "outstanding_cents": invoice.outstanding_cents,
            }
        )
    return applied


def apply_day(
    payments: Billing, *, actor: str, on: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Apply the money that arrived on one day and no invoice has claimed yet.

    The month-end job done in one command: every payment received that day is applied to the
    client's oldest open invoices, in due-date order, until it runs out. A payment with nothing
    open to pay is left alone and says so - it is the client's credit, and the office still has
    to decide what it is for - rather than being an error that stops the run.

    Each payment is its own transaction, so one refusal does not undo the ones already applied.
    """
    day = parse_date(on).isoformat()
    rows: list[dict[str, Any]] = []
    for item in unapplied_payments(payments.database, client_code=client_code):
        if str(item["received_on"]) != day:
            continue
        entry: dict[str, Any] = {
            "reference": str(item["reference"]),
            "client": str(item["client"]),
            "unapplied_cents": int(item["unapplied_cents"]),
            "applied_cents": 0,
            "invoices": "",
            "note": "",
        }
        try:
            with payments.database.transaction():
                applied = apply_to_oldest(payments, actor=actor, payment_id=str(item["id"]))
        except RuleViolation as refused:
            entry["note"] = str(refused)
            rows.append(entry)
            continue
        entry["applied_cents"] = sum(int(row["amount_cents"]) for row in applied)
        entry["invoices"] = ", ".join(str(row["invoice"]) for row in applied)
        rows.append(entry)
    return rows


def apply_credit(
    payments: Billing,
    *,
    actor: str,
    client_code: str,
    invoice_id: str,
    amount_cents: int | None = None,
) -> dict[str, Any]:
    """Spend a client's unapplied money on one invoice, oldest money first.

    The case this exists for: a client pays in advance, or pays without saying which invoice,
    and the credit sits on the account until somebody decides where it goes. Picking the
    payments one at a time by hand is how the oldest transfer is forgotten and the newest
    used, so the money is taken oldest first and the invoice takes only what it owes.

    ``amount_cents`` narrows it to part of the balance; without it the whole balance is
    settled as far as the credit reaches. Nothing unapplied is a refusal rather than a
    silent no-op - the office has to know the credit was not there.
    """
    validate_id("inv", invoice_id)
    client_id = client_id_by_code(payments.database, client_code)
    invoice = payments.get_invoice(invoice_id)
    if invoice.client_id != client_id:
        raise RuleViolation(
            "that invoice belongs to another client",
            invoice=invoice.number,
            client=client_code,
        )
    owed = invoice.outstanding_cents
    if owed <= 0:
        raise RuleViolation("this invoice owes nothing", invoice=invoice.number)
    wanted = owed if amount_cents is None else amount_cents
    if wanted <= 0:
        raise RuleViolation("the amount must be positive", amount_cents=wanted)
    if wanted > owed:
        raise RuleViolation(
            "that is more than the invoice owes",
            invoice=invoice.number,
            outstanding_cents=owed,
            amount_cents=wanted,
        )
    rows = payments.database.query_all(
        """
        SELECT p.id AS id, p.reference AS reference, p.amount_cents AS amount_cents,
               coalesce((SELECT sum(a.amount_cents) FROM payment_allocations a
                         WHERE a.payment_id = p.id AND a.reversed_at IS NULL), 0) AS applied_cents,
               coalesce((SELECT sum(r.amount_cents) FROM payment_refunds r
                         WHERE r.payment_id = p.id), 0) AS refunded_cents
        FROM payments p
        WHERE p.client_id = ? AND p.status != 'reversed'
        ORDER BY p.received_on, p.id
        """,
        (client_id,),
    )
    left = wanted
    used: list[dict[str, Any]] = []
    for row in rows:
        if left <= 0:
            break
        spare = (
            int(str(row["amount_cents"]))
            - int(str(row["applied_cents"]))
            - int(str(row["refunded_cents"]))
        )
        if spare <= 0:
            continue
        cents = min(spare, left)
        _apply(
            payments,
            payment_id=str(row["id"]),
            invoice=invoice,
            invoice_id=invoice.id,
            cents=cents,
        )
        payments.audit.record(
            actor=actor,
            action="payment.allocate",
            entity_type="invoice",
            entity_id=invoice.id,
            after={
                "payment_id": row["id"],
                "reference": row["reference"],
                "amount_cents": cents,
                "invoice": invoice.number,
                "rule": "client_credit_oldest_first",
            },
        )
        used.append({"payment_id": row["id"], "reference": row["reference"], "amount_cents": cents})
        left -= cents
        invoice = payments.get_invoice(invoice_id)
    if not used:
        raise RuleViolation(
            "this client has no unapplied money to spend",
            client=client_code,
            invoice=invoice.number,
        )
    settled = payments.get_invoice(invoice_id)
    return {
        "invoice": settled.number,
        "client": client_code,
        "applied": used,
        "applied_cents": wanted - left,
        "uncovered_cents": left,
        "paid_cents": settled.paid_cents,
        "outstanding_cents": settled.outstanding_cents,
        "status": settled.status,
    }
