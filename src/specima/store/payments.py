"""Payments, their allocation to invoices, and credit notes.

Money arrives after the invoice was issued and rarely in the shape the invoice
expects: a payment can be smaller than the invoice, cover several invoices, or
arrive before the client disputes a line. This module keeps the three rules that
make that auditable: a payment never allocates more than it is worth, an invoice
never receives more than it is owed, and a credit note reduces the invoice it
names without rewriting the invoice that was sent.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from specima.clock import parse_date, parse_instant
from specima.domain.balance import is_open, outstanding_cents, status_after_money
from specima.domain.state import advance
from specima.errors import DuplicateError, InputError, RuleViolation, StateError, require_found
from specima.ids import new_id, validate_id
from specima.money import parse_cents
from specima.store.billing_contract import Billing
from specima.store.validation import require_not_after, require_text

STATUS_ACTION: dict[str, str] = {"paid": "settle", "part_paid": "part_pay"}

# The routes money can arrive by, and leave by. One list, so a method that can be
# recorded can also be refunded and put on a deposit slip.
PAYMENT_METHODS = ("bank_transfer", "card", "cash", "cheque", "other")

if TYPE_CHECKING:  # the invoice record lives beside the repository that returns it
    from specima.store.billing import Invoice


def record_payment(
    payments: Billing,
    *,
    actor: str,
    client_id: str,
    amount: str,
    method: str,
    received_on: str,
    reference: str,
) -> str:
    if method not in PAYMENT_METHODS:
        raise InputError("unknown payment method", method=method)
    require_found(
        payments.database.query_one("SELECT id FROM clients WHERE id = ?", (client_id,)),
        "no such client",
        client_id=client_id,
    )
    cents = parse_cents(amount)
    if cents <= 0:
        raise InputError("a payment must be positive", amount=amount)
    # Money cannot arrive tomorrow: a date after today would count as received in the
    # receivables, the statement and the revenue of a period that has not happened, and
    # the client's balance would read settled before the cash exists. "Today" is the
    # clock the database was opened with, the reference every other date is measured
    # against.
    today = parse_instant(payments.database.now_text())
    received_on_day = datetime.combine(
        parse_date(received_on), datetime.min.time(), tzinfo=today.tzinfo
    )
    require_not_after(
        received_on_day,
        today,
        message="a payment cannot be received in the future",
        field="received_on",
    )
    reference = require_text(reference, "payment reference")
    existing = payments.database.scalar("SELECT id FROM payments WHERE reference=?", (reference,))
    if existing is not None:
        raise DuplicateError(
            f"Reference {reference!r} is already used by payment {existing}",
            reference=reference,
            payment_id=existing,
        )
    payment_id = new_id("pay", clock=payments.database.clock)
    payments.database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method,
            external_reference, status, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, NULL, 'received', ?)
        """,
        (
            payment_id,
            reference,
            client_id,
            parse_date(received_on).isoformat(),
            cents,
            method,
            payments.database.now_text(),
        ),
    )
    payments.audit.record(
        actor=actor,
        action="payment.record",
        entity_type="payment",
        entity_id=payment_id,
        after={"amount_cents": cents, "client_id": client_id, "method": method},
    )
    return payment_id


def allocate(
    payments: Billing, *, actor: str, payment_id: str, invoice_id: str, amount: str
) -> Invoice:
    validate_id("pay", payment_id)
    payment = _load_payment(payments, payment_id)
    if payment["status"] == "reversed":
        raise StateError("a reversed payment cannot be allocated", payment_id=payment_id)
    invoice = payments.get_invoice(invoice_id)
    if invoice.client_id != payment["client_id"]:
        raise RuleViolation(
            "the payment and the invoice belong to different clients",
            payment_id=payment_id,
            invoice_id=invoice_id,
        )
    if not is_open(invoice.status):
        raise StateError("only an open invoice can take an allocation", state=invoice.status)
    cents = parse_cents(amount)
    if cents <= 0:
        raise InputError("an allocation must be positive", amount=amount)
    _refuse_what_the_payment_cannot_cover(
        payments, payment=payment, payment_id=payment_id, cents=cents
    )
    if cents > invoice.outstanding_cents:
        raise RuleViolation(
            "the allocation is larger than the invoice balance",
            outstanding_cents=invoice.outstanding_cents,
            credited_cents=invoice.credited_cents,
        )
    paid = _apply(
        payments, payment_id=payment_id, invoice=invoice, invoice_id=invoice_id, cents=cents
    )
    payments.audit.record(
        actor=actor,
        action="payment.allocate",
        entity_type="invoice",
        entity_id=invoice_id,
        after={"payment_id": payment_id, "amount_cents": cents, "paid_cents": paid},
    )
    return payments.get_invoice(invoice_id)


def _refuse_what_the_payment_cannot_cover(
    payments: Billing, *, payment: Any, payment_id: str, cents: int
) -> None:
    """A payment covers what is left of it, never more.

    Asked before the invoice balance, because a payment that is already spent is the
    wrong answer whatever the invoice says.
    """
    allocated_cents = _allocated_cents(payments, payment_id=payment_id)
    refunded_cents = _refunded_cents(payments, payment_id=payment_id)
    payment_cents = int(str(payment["amount_cents"]))
    if cents + allocated_cents + refunded_cents > payment_cents:
        raise RuleViolation(
            "the allocation is larger than the payment",
            payment_cents=payment_cents,
            already_allocated=allocated_cents,
            already_refunded=refunded_cents,
        )


def _apply(payments: Billing, *, payment_id: str, invoice: Any, invoice_id: str, cents: int) -> int:
    """Write the allocation, the invoice's balance and the payment's state.

    Returns the invoice's paid total, which the audit entry records.
    """
    payments.database.execute(
        """
        INSERT INTO payment_allocations (id, payment_id, invoice_id, amount_cents, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            new_id("pay", clock=payments.database.clock),
            payment_id,
            invoice_id,
            cents,
            payments.database.now_text(),
        ),
    )
    paid = _invoice_paid(payments, invoice_id)
    target = status_after_money(
        invoice.status,
        total_cents=invoice.total_cents,
        paid_cents=paid,
        credited_cents=invoice.credited_cents,
    )
    new_status = (
        invoice.status
        if target == invoice.status
        else advance("invoice", invoice.status, STATUS_ACTION[target])
    )
    payments.database.execute(
        "UPDATE invoices SET paid_cents = ?, status = ?, updated_at = ? WHERE id = ?",
        (paid, new_status, payments.database.now_text(), invoice_id),
    )
    payments.database.execute(
        "UPDATE payments SET status = 'allocated' WHERE id = ? AND status = 'received'",
        (payment_id,),
    )
    return int(paid)


def reverse_payment(
    payments: Billing, *, actor: str, payment_id: str, reason: str
) -> dict[str, Any]:
    """Take back a payment that never reached an invoice.

    Money is reversed when it should not have been recorded: a cheque that
    bounced, a transfer entered twice, cash booked against the wrong client. Once
    any of it has been allocated, the invoice it paid is wrong too, so the
    reversal is refused rather than silently leaving an invoice looking settled
    by money that is no longer there.
    """
    validate_id("pay", payment_id)
    payment = _load_payment(payments, payment_id)
    if payment["status"] == "reversed":
        raise StateError("this payment is already reversed", payment_id=payment_id)
    allocated = payments.database.scalar(
        "SELECT coalesce(sum(amount_cents), 0) FROM payment_allocations"
        " WHERE payment_id = ? AND reversed_at IS NULL",
        (payment_id,),
    )
    refunded = _refunded_cents(payments, payment_id=payment_id)
    if int(str(allocated or 0)) > 0:
        steps = " Then ".join(
            f'payment unapply "{payment["reference"]}" --invoice {row["number"]} '
            f"--allocation {row['id']} --reason correction"
            for row in payments.database.query_all(
                "SELECT a.id,i.number FROM payment_allocations a "
                "JOIN invoices i ON i.id=a.invoice_id "
                "WHERE a.payment_id=? AND a.reversed_at IS NULL ORDER BY a.rowid",
                (payment_id,),
            )
        )
        if refunded:
            steps += (
                f'. A refund also blocks reversal. Check payment receipt "{payment["reference"]}"'
            )
        raise RuleViolation(
            "a payment that has been allocated cannot be reversed. " + steps,
            payment_id=payment_id,
            allocated_cents=int(str(allocated or 0)),
        )
    clean_reason = require_text(reason, "reason")
    if refunded:
        raise RuleViolation(
            "a refunded payment cannot also be reversed. "
            f'Check payment receipt "{payment["reference"]}"'
        )
    new_status = advance("payment", str(payment["status"]), "reverse")
    payments.database.execute(
        "UPDATE payments SET status = ?, reversed_on = ? WHERE id = ?",
        (new_status, payments.database.clock.today().isoformat(), payment_id),
    )
    payments.audit.record(
        actor=actor,
        action="payment.reverse",
        entity_type="payment",
        entity_id=payment_id,
        before={"status": payment["status"]},
        after={"status": new_status, "reason": clean_reason},
    )
    return {
        "id": payment_id,
        "status": new_status,
        "amount_cents": int(str(payment["amount_cents"])),
        "reason": clean_reason,
    }


def apply_to_oldest(payments: Billing, *, actor: str, payment_id: str) -> list[dict[str, Any]]:
    """Apply a payment to the client's oldest open invoices, in due-date order.

    The office's common case: money arrives for a client with three open invoices and the
    question is not which one it was meant for but how far it goes. This walks the open
    invoices by due date, oldest first, and fills each one up to its balance until the
    payment runs out - the same allocation rule as `allocate`, applied repeatedly, so an
    invoice never takes more than it owes and the payment never covers more than it is.

    Nothing open is a refusal rather than a silent no-op: a payment with nowhere to go is
    the client's credit, and the office has to know that it stayed unapplied.
    """
    validate_id("pay", payment_id)
    payment = _load_payment(payments, payment_id)
    if payment["status"] == "reversed":
        raise StateError("a reversed payment cannot be allocated", payment_id=payment_id)
    left = int(str(payment["amount_cents"])) - _allocated_cents(payments, payment_id=payment_id)
    left -= _refunded_cents(payments, payment_id=payment_id)
    if left <= 0:
        raise RuleViolation("this payment is already fully applied", payment_id=payment_id)
    candidates = payments.database.query_all(
        """
        SELECT id FROM invoices
        WHERE client_id = ? AND status IN ('issued', 'part_paid')
        ORDER BY due_date, number
        """,
        (payment["client_id"],),
    )
    applied: list[dict[str, Any]] = []
    for row in candidates:
        if left <= 0:
            break
        invoice = payments.get_invoice(str(row["id"]))
        owed = invoice.outstanding_cents
        if owed <= 0:
            continue
        cents = min(owed, left)
        _apply(
            payments,
            payment_id=payment_id,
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
                "payment_id": payment_id,
                "amount_cents": cents,
                "invoice": invoice.number,
                "rule": "oldest_first",
            },
        )
        applied.append({"invoice": invoice.number, "amount_cents": cents})
        left -= cents
    if not applied:
        raise RuleViolation(
            "this client has no open invoice to apply the payment to",
            payment_id=payment_id,
            unapplied_cents=left,
        )
    return applied


def _invoice_paid(payments: Billing, invoice_id: str) -> int:
    total = payments.database.scalar(
        "SELECT sum(amount_cents) FROM payment_allocations"
        " WHERE invoice_id = ? AND reversed_at IS NULL",
        (invoice_id,),
    )
    return int(str(total or 0))


def _allocated_cents(payments: Billing, *, payment_id: str) -> int:
    """How much of one payment has already been applied to invoices."""
    total = payments.database.scalar(
        "SELECT coalesce(sum(amount_cents), 0) FROM payment_allocations"
        " WHERE payment_id = ? AND reversed_at IS NULL",
        (payment_id,),
    )
    return int(str(total or 0))


def _load_payment(payments: Billing, payment_id: str) -> Any:
    """One payment row by id, or the documented not-found refusal.

    Four commands start from a payment and each asked the same question first, so
    the question - and the refusal it raises - is asked in one place.
    """
    return require_found(
        payments.database.query_one("SELECT * FROM payments WHERE id = ?", (payment_id,)),
        "no such payment",
        payment_id=payment_id,
    )


def unapply_allocation(
    payments: Billing,
    *,
    actor: str,
    payment_id: str,
    invoice_id: str,
    reason: str,
    allocation_id: str | None = None,
) -> dict[str, Any]:
    """Undo one allocation: the invoice owes the money again and the payment holds it back.

    Money applied to the wrong invoice is the commonest mistake in a ledger. Deleting the
    row would erase the fact that it happened, so the row stays and is marked, and every sum
    over allocations reads only the live ones. The invoice's paid total and status are then
    recomputed from what remains, which is the same rule the allocation applied in the first
    place - a reversal is the allocation read backwards, not a second rule.

    A payment with more than one live allocation to the same invoice is refused rather than
    guessed at: which one to undo is a decision, and the command has no way to ask.
    """
    validate_id("pay", payment_id)
    validate_id("inv", invoice_id)
    cleaned = require_text(reason, "unapplied reason")
    invoice = payments.get_invoice(invoice_id)
    rows = payments.database.query_all(
        """
        SELECT id, amount_cents FROM payment_allocations
        WHERE payment_id = ? AND invoice_id = ? AND reversed_at IS NULL
        ORDER BY created_at, id
        """,
        (payment_id, invoice_id),
    )
    if allocation_id is not None:
        rows = [row for row in rows if row["id"] == allocation_id]
    if not rows:
        raise RuleViolation(
            "this payment has no live allocation to that invoice. "
            f"Check invoice payments {invoice.number}",
            payment_id=payment_id,
            invoice=invoice.number,
        )
    if len(rows) > 1:
        raise RuleViolation(
            "this payment was applied to that invoice more than once. "
            "Repeat payment unapply with --allocation and one of "
            + ", ".join(f"{row['id']} ({row['amount_cents']} cents)" for row in rows),
            payment_id=payment_id,
            invoice=invoice.number,
            allocations=len(rows),
        )
    allocation_id = str(rows[0]["id"])
    cents = int(str(rows[0]["amount_cents"]))
    payments.database.execute(
        "UPDATE payment_allocations SET reversed_at = ?, reversed_reason = ? WHERE id = ?",
        (payments.database.now_text(), cleaned, allocation_id),
    )
    paid = _invoice_paid(payments, invoice_id)
    owed = outstanding_cents(
        total_cents=invoice.total_cents,
        paid_cents=paid,
        credited_cents=invoice.credited_cents,
    )
    status = "paid" if owed == 0 else ("part_paid" if paid or invoice.credited_cents else "issued")
    payments.database.execute(
        "UPDATE invoices SET paid_cents = ?, status = ?, updated_at = ? WHERE id = ?",
        (paid, status, payments.database.now_text(), invoice_id),
    )
    if _allocated_cents(payments, payment_id=payment_id) == 0:
        payments.database.execute(
            "UPDATE payments SET status = 'received' WHERE id = ? AND status = 'allocated'",
            (payment_id,),
        )
    payments.audit.record(
        actor=actor,
        action="payment.unapply",
        entity_type="invoice",
        entity_id=invoice_id,
        before={"paid_cents": invoice.paid_cents, "status": invoice.status},
        after={
            "paid_cents": paid,
            "status": status,
            "amount_cents": cents,
            "payment_id": payment_id,
            "allocation_id": allocation_id,
            "reason": cleaned,
        },
    )
    return {
        "payment_id": payment_id,
        "invoice": invoice.number,
        "allocation_id": allocation_id,
        "amount_cents": cents,
        "paid_cents": paid,
        "outstanding_cents": owed,
        "status": status,
    }


def _refunded_cents(payments: Billing, *, payment_id: str) -> int:
    """How much of one payment has already gone back to the client."""
    total = payments.database.scalar(
        "SELECT coalesce(sum(amount_cents), 0) FROM payment_refunds WHERE payment_id = ?",
        (payment_id,),
    )
    return int(str(total or 0))
