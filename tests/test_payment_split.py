"""One transfer across several invoices, all of it or none of it.

A payment that settles three invoices is entered as three allocations, and the tests that matter
are that the shares land in order, that a share larger than its invoice refuses the whole split,
and that the payment's own limit is the rule for the total rather than something the split adds.
"""

from __future__ import annotations

import pytest

import lab_setup
from specima.clock import FixedClock, format_instant
from specima.errors import RuleViolation
from specima.ids import new_id
from specima.store.billing import BillingRepository
from specima.store.db import Database
from specima.store.payment_ledger import unapplied_payments

CLOCK = FixedClock(lab_setup.START)
NOW = format_instant(lab_setup.START)


def _invoice(database: Database, *, suffix: str, total: int) -> str:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-02-01', '2026-02-28', 'issued', '2026-02-28', '2026-03-01',
                  ?, 0, 0, ?, 0, ?, ?)
        """,
        (ident, f"INV-{suffix}", lab_setup.CLIENT, total, total, NOW, NOW),
    )
    return ident


def _payment(database: Database, *, amount: str = "300.00") -> str:
    return BillingRepository(database).record_payment(
        actor="nour",
        client_id=lab_setup.CLIENT,
        amount=amount,
        method="bank_transfer",
        received_on="2026-03-14",
        reference="PAY-S1",
    )


def test_the_shares_land_in_the_order_they_were_given(database: Database) -> None:
    first = _invoice(database, suffix="1", total=10_000)
    second = _invoice(database, suffix="2", total=20_000)
    payment_id = _payment(database)
    applied = BillingRepository(database).split_payment(
        actor="nour",
        payment_id=payment_id,
        lines=[(first, "100.00"), (second, "200.00")],
    )
    assert [row["invoice"] for row in applied] == ["INV-1", "INV-2"]
    assert [row["amount_cents"] for row in applied] == [10_000, 20_000]
    assert applied[0]["status"] == "paid"
    assert applied[1]["status"] == "paid"
    assert unapplied_payments(database) == []


def test_a_share_larger_than_its_invoice_refuses_the_line(database: Database) -> None:
    invoice_id = _invoice(database, suffix="3", total=5_000)
    payment_id = _payment(database)
    with pytest.raises(RuleViolation, match="larger than the invoice balance"):
        BillingRepository(database).split_payment(
            actor="nour", payment_id=payment_id, lines=[(invoice_id, "90.00")]
        )


def test_the_payment_is_the_limit_for_the_total(database: Database) -> None:
    first = _invoice(database, suffix="4", total=20_000)
    second = _invoice(database, suffix="5", total=20_000)
    payment_id = _payment(database)
    with pytest.raises(RuleViolation, match="larger than the payment"):
        BillingRepository(database).split_payment(
            actor="nour",
            payment_id=payment_id,
            lines=[(first, "200.00"), (second, "200.00")],
        )


def test_a_split_with_no_lines_is_refused(database: Database) -> None:
    payment_id = _payment(database)
    with pytest.raises(Exception, match="at least one invoice"):
        BillingRepository(database).split_payment(actor="nour", payment_id=payment_id, lines=[])
