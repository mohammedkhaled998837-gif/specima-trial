"""Money going back out: refunds, and refunds taken out of a client's credit.

A refund is not a correction. The payment did arrive, the invoice it paid stays paid, and the
client got part of it back, so the refund can only come out of what is still unapplied: money an
invoice has claimed belongs to that invoice, and giving it back would leave the invoice looking
settled by cash that is no longer there.

Its own module because the payment module is at the size a reader holds in one go, and because the
refund rules are their own subject.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from specima.clock import parse_date, parse_instant
from specima.errors import InputError, RuleViolation, StateError
from specima.ids import new_id, validate_id
from specima.money import format_cents_plain, parse_cents
from specima.store.billing_contract import Billing
from specima.store.payment_ledger import unapplied_payments
from specima.store.payments import (
    PAYMENT_METHODS,
    _allocated_cents,
    _load_payment,
    _refunded_cents,
)
from specima.store.validation import require_not_after, require_text

__all__ = ["refund_from_credit", "refund_payment"]


def refund_payment(
    payments: Billing,
    *,
    actor: str,
    payment_id: str,
    amount: str,
    method: str,
    refunded_on: str,
    reason: str,
) -> dict[str, Any]:
    """Send part of a payment back to the client.

    A refund is money leaving the account, not a correction. The payment did arrive,
    the invoice it paid stays paid, and the client got the difference back, so the
    refund can only come out of what is still unapplied: money an invoice has claimed
    belongs to that invoice, and giving it back would leave the invoice looking settled
    by cash that is no longer there. A payment that was reversed has no money to give
    back at all - it never stayed.

    The refund carries its own day, route and reason, because the statement, the bank
    account and the client each ask a different one of those three questions.
    """
    validate_id("pay", payment_id)
    if method not in PAYMENT_METHODS:
        raise InputError("unknown payment method", method=method)
    payment = _load_payment(payments, payment_id)
    if payment["status"] == "reversed":
        raise StateError("a reversed payment has nothing to refund", payment_id=payment_id)
    cents = parse_cents(amount)
    if cents <= 0:
        raise InputError("a refund must be positive", amount=amount)
    # The same rule as a receipt, for the same reason: money cannot leave tomorrow,
    # and a day that has not happened would take the refund out of a period whose
    # unapplied balance has not been read yet.
    today = parse_instant(payments.database.now_text())
    refunded_on_day = datetime.combine(
        parse_date(refunded_on), datetime.min.time(), tzinfo=today.tzinfo
    )
    require_not_after(
        refunded_on_day,
        today,
        message="a refund cannot leave in the future",
        field="refunded_on",
    )
    payment_cents = int(str(payment["amount_cents"]))
    allocated = _allocated_cents(payments, payment_id=payment_id)
    returned = _refunded_cents(payments, payment_id=payment_id)
    available = payment_cents - allocated - returned
    if cents > available:
        raise RuleViolation(
            "the refund is larger than what is left of the payment",
            payment_cents=payment_cents,
            allocated_cents=allocated,
            refunded_cents=returned,
            available_cents=available,
        )
    refund_id = new_id("rfd", clock=payments.database.clock)
    payments.database.execute(
        """
        INSERT INTO payment_refunds (
            id, payment_id, amount_cents, method, refunded_on, reason, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            refund_id,
            payment_id,
            cents,
            method,
            parse_date(refunded_on).isoformat(),
            require_text(reason, "refund reason"),
            payments.database.now_text(),
        ),
    )
    payments.audit.record(
        actor=actor,
        action="payment.refund",
        entity_type="payment",
        entity_id=payment_id,
        after={"refund_id": refund_id, "amount_cents": cents, "method": method},
    )
    return {
        "id": refund_id,
        "payment_id": payment_id,
        "amount_cents": cents,
        "refunded_cents": returned + cents,
        "unapplied_cents": available - cents,
    }


def refund_from_credit(
    payments: Billing,
    *,
    actor: str,
    client_code: str,
    amount: str,
    method: str,
    refunded_on: str,
    reason: str,
) -> dict[str, Any]:
    """Send money back out of a client's unapplied credit, oldest money first.

    The client overpaid, or paid for work that was cancelled, and asks for it back. Which
    payment it comes out of is not the office's decision to make one at a time: the oldest
    money is the money that has been sitting there longest, so that is what goes back, and the
    rest is taken from the next oldest until the amount is covered.

    A refund larger than the credit is refused rather than part-paid: the office has to know it
    is being asked for money that is not there. Money an invoice has claimed is not credit, so
    it cannot be refunded from here - that would leave the invoice settled by cash that has gone
    back out.
    """
    wanted = parse_cents(amount)
    if wanted <= 0:
        raise InputError("a refund must be positive", amount=amount)
    credit = unapplied_payments(payments.database, client_code=client_code)
    available = sum(int(row["unapplied_cents"]) for row in credit)
    if available < wanted:
        raise RuleViolation(
            "the client's credit is smaller than the refund",
            client=client_code,
            credit_cents=available,
            amount_cents=wanted,
        )
    left = wanted
    refunded: list[dict[str, Any]] = []
    for row in credit:
        if left <= 0:
            break
        cents = min(int(row["unapplied_cents"]), left)
        refund_payment(
            payments,
            actor=actor,
            payment_id=str(row["id"]),
            amount=format_cents_plain(cents),
            method=method,
            refunded_on=refunded_on,
            reason=reason,
        )
        refunded.append(
            {"payment_id": row["id"], "reference": row["reference"], "amount_cents": cents}
        )
        left -= cents
    return {
        "client": client_code,
        "amount_cents": wanted,
        "refunded": refunded,
        "credit_left_cents": available - wanted,
    }
