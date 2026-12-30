"""Applying a day's unapplied money to the oldest open invoices.

The month-end job in one command, so the tests that matter are that it takes the money that
arrived that day and no other, that it fills the oldest invoice first, and that a client with
nothing open keeps the money as credit and says so.
"""

from __future__ import annotations

import lab_setup
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.billing import BillingRepository
from specima.store.db import Database
from specima.store.payment_ledger import unapplied_payments

CLOCK = FixedClock(lab_setup.START)
NOW = format_instant(lab_setup.START)


def _invoice(database: Database, *, suffix: str, total: int, due: str) -> str:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-02-01', '2026-02-28', 'issued', '2026-02-01', ?,
                  ?, 0, 0, ?, 0, ?, ?)
        """,
        (ident, f"INV-{suffix}", lab_setup.CLIENT, due, total, total, NOW, NOW),
    )
    return ident


def _payment(database: Database, *, reference: str, amount: str, on: str = "2026-03-14") -> str:
    return BillingRepository(database).record_payment(
        actor="nour",
        client_id=lab_setup.CLIENT,
        amount=amount,
        method="bank_transfer",
        received_on=on,
        reference=reference,
    )


def test_the_money_fills_the_oldest_invoice_first(database: Database) -> None:
    _invoice(database, suffix="1", total=10_000, due="2026-02-20")
    _invoice(database, suffix="2", total=10_000, due="2026-03-05")
    _payment(database, reference="PAY-D1", amount="150.00")
    rows = BillingRepository(database).apply_day(actor="nour", on="2026-03-14")
    assert rows[0]["applied_cents"] == 15_000
    assert rows[0]["invoices"] == "INV-1, INV-2"
    assert unapplied_payments(database) == []


def test_money_from_another_day_is_left_alone(database: Database) -> None:
    _invoice(database, suffix="3", total=10_000, due="2026-02-20")
    _payment(database, reference="PAY-D2", amount="50.00", on="2026-03-13")
    assert BillingRepository(database).apply_day(actor="nour", on="2026-03-14") == []
    assert unapplied_payments(database)[0]["reference"] == "PAY-D2"


def test_a_client_with_nothing_open_keeps_the_money_and_says_so(database: Database) -> None:
    _payment(database, reference="PAY-D3", amount="50.00")
    rows = BillingRepository(database).apply_day(actor="nour", on="2026-03-14")
    assert rows[0]["applied_cents"] == 0
    assert "no open invoice" in rows[0]["note"]
    assert unapplied_payments(database)[0]["unapplied_cents"] == 5_000
