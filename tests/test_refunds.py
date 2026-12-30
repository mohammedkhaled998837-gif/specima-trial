"""Money that went back out of a payment.

A refund is not a reversal: the payment arrived, the invoice it paid stays paid, and the
client got the difference back. The tests that matter are the boundary ones - money an
invoice has claimed cannot go back, and neither can money that already went back.
"""

from __future__ import annotations

import pytest

import lab_setup
from specima.clock import FixedClock, format_instant
from specima.errors import InputError, RuleViolation, StateError
from specima.ids import new_id
from specima.store.billing import BillingRepository
from specima.store.db import Database
from specima.store.payment_ledger import (
    list_payments,
    receipt_for,
    unapplied_payments,
)
from specima.store.payment_receipts import refunds_for

CLOCK = FixedClock(lab_setup.START)
NOW = format_instant(lab_setup.START)


def _payment(database: Database, *, amount: str = "500.00", reference: str = "PAY-1") -> str:
    return BillingRepository(database).record_payment(
        actor="nour",
        client_id=lab_setup.CLIENT,
        amount=amount,
        method="bank_transfer",
        received_on="2026-03-14",
        reference=reference,
    )


def _invoice(database: Database, *, total: int) -> str:
    ident = new_id("inv", clock=CLOCK, random_source=lambda n: b"\x09" * n)
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, 'INV-1', ?, '2026-03-01', '2026-03-31', 'issued', '2026-03-31',
                  '2026-04-30', ?, 0, 0, ?, 0, ?, ?)
        """,
        (ident, lab_setup.CLIENT, total, total, NOW, NOW),
    )
    return ident


def _allocate(database: Database, *, payment_id: str, invoice_id: str, cents: int) -> None:
    database.execute(
        """
        INSERT INTO payment_allocations (id, payment_id, invoice_id, amount_cents, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            new_id("pay", clock=CLOCK, random_source=lambda n: b"\x0a" * n),
            payment_id,
            invoice_id,
            cents,
            NOW,
        ),
    )


def test_a_refund_comes_off_what_is_still_unapplied(database: Database) -> None:
    payment_id = _payment(database)
    refund = BillingRepository(database).refund_payment(
        actor="nour",
        payment_id=payment_id,
        amount="200.00",
        method="bank_transfer",
        refunded_on="2026-03-14",
        reason="duplicate transfer",
    )
    assert refund["amount_cents"] == 20_000
    assert refund["refunded_cents"] == 20_000
    assert refund["unapplied_cents"] == 30_000
    listed = list_payments(database)
    assert listed[0]["refunded_cents"] == 20_000
    assert listed[0]["unapplied_cents"] == 30_000
    assert unapplied_payments(database)[0]["unapplied_cents"] == 30_000


def test_a_refund_larger_than_what_is_left_is_refused(database: Database) -> None:
    payment_id = _payment(database)
    with pytest.raises(RuleViolation, match="larger than what is left"):
        BillingRepository(database).refund_payment(
            actor="nour",
            payment_id=payment_id,
            amount="500.01",
            method="cash",
            refunded_on="2026-03-14",
            reason="too much",
        )


def test_money_an_invoice_has_claimed_cannot_be_refunded(database: Database) -> None:
    payment_id = _payment(database)
    invoice_id = _invoice(database, total=50_000)
    _allocate(database, payment_id=payment_id, invoice_id=invoice_id, cents=10_000)
    with pytest.raises(RuleViolation, match="larger than what is left"):
        BillingRepository(database).refund_payment(
            actor="nour",
            payment_id=payment_id,
            amount="450.00",
            method="bank_transfer",
            refunded_on="2026-03-14",
            reason="client asked for it back",
        )
    assert list_payments(database)[0]["unapplied_cents"] == 40_000


def test_a_reversed_payment_has_nothing_to_refund(database: Database) -> None:
    payment_id = _payment(database)
    repo = BillingRepository(database)
    repo.reverse_payment(actor="nour", payment_id=payment_id, reason="cheque bounced")
    with pytest.raises(StateError, match="nothing to refund"):
        repo.refund_payment(
            actor="nour",
            payment_id=payment_id,
            amount="10.00",
            method="cash",
            refunded_on="2026-03-14",
            reason="late",
        )


def test_a_refund_cannot_leave_in_the_future(database: Database) -> None:
    payment_id = _payment(database)
    with pytest.raises(InputError, match="in the future"):
        BillingRepository(database).refund_payment(
            actor="nour",
            payment_id=payment_id,
            amount="10.00",
            method="cash",
            refunded_on="2026-03-20",
            reason="tomorrow's refund",
        )


def test_refunds_are_listed_oldest_first_and_the_receipt_carries_them(
    database: Database,
) -> None:
    payment_id = _payment(database)
    repo = BillingRepository(database)
    for amount, day in (("100.00", "2026-03-12"), ("50.00", "2026-03-14")):
        repo.refund_payment(
            actor="nour",
            payment_id=payment_id,
            amount=amount,
            method="cash",
            refunded_on=day,
            reason=f"refund {day}",
        )
    rows = refunds_for(database, payment_id=payment_id)
    assert [row["refunded_on"] for row in rows] == ["2026-03-12", "2026-03-14"]
    assert sum(row["amount_cents"] for row in rows) == 15_000
    receipt = receipt_for(database, payment_id=payment_id)
    assert receipt["refunded_cents"] == 15_000
    assert receipt["unapplied_cents"] == 35_000
