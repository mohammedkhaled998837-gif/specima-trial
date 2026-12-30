"""How long money sits before anyone applies it to an invoice.

Three rules carry the report: the clock runs from the day the money arrived to the day it was first
allocated, a payment nobody has applied is counted as received but not in the mean, and a payment
applied the same day reads as zero.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.application_lag import application_lag
from specima.store.db import Database

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _invoice(database: Database, *, suffix: str) -> str:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-02-01', '2026-02-28', 'issued', '2026-02-01', '2026-03-03',
                  10000, 0, 0, 10000, 0, ?, ?)
        """,
        (ident, f"INV-{suffix}", CLIENT, NOW, NOW),
    )
    return ident


def _payment(database: Database, *, suffix: str, received: str) -> str:
    ident = new_id("pay", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES (?, ?, ?, ?, 1000, 'bank_transfer', 'received', ?)
        """,
        (ident, f"REF-AL-{suffix}", CLIENT, received, NOW),
    )
    return ident


def _allocate(
    database: Database, *, payment_id: str, invoice_id: str, suffix: str, when: str
) -> None:
    database.execute(
        """
        INSERT INTO payment_allocations (id, payment_id, invoice_id, amount_cents, created_at)
        VALUES (?, ?, ?, 1000, ?)
        """,
        (f"alc-al-{suffix}", payment_id, invoice_id, f"{when}T08:00:00Z"),
    )


def test_the_wait_is_counted_from_the_receipt(database: Database) -> None:
    invoice = _invoice(database, suffix="a")
    payment = _payment(database, suffix="1", received="2026-02-05")
    _allocate(database, payment_id=payment, invoice_id=invoice, suffix="1", when="2026-02-08")
    rows = application_lag(database, since="2026-02-01", until="2026-02-28")
    assert [(row["payments"], row["applied"], row["mean_days"]) for row in rows] == [(1, 1, 3)]


def test_a_payment_nobody_applied_is_not_in_the_mean(database: Database) -> None:
    _payment(database, suffix="2", received="2026-02-05")
    rows = application_lag(database, since="2026-02-01", until="2026-02-28")
    assert [(row["payments"], row["applied"], row["mean_days"]) for row in rows] == [(1, 0, 0)]


def test_a_reversed_payment_is_not_counted(database: Database) -> None:
    payment = _payment(database, suffix="3", received="2026-02-05")
    database.execute("UPDATE payments SET status = 'reversed' WHERE id = ?", (payment,))
    assert application_lag(database, since="2026-02-01", until="2026-02-28") == []
