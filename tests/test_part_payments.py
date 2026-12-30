"""Invoices settled in more than one payment.

The rules worth testing are that an invoice paid once is not counted as part paid, that a draft is
not counted at all, and that the shares are of the client's own invoices for the month.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.part_payment import part_payments

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _invoice(database: Database, *, suffix: str, status: str = "part_paid") -> str:
    invoice_id = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-10-01', '2026-10-31', ?, '2026-10-05', '2026-11-04',
                  10000, 0, 0, 10000, 0, ?, ?)
        """,
        (invoice_id, f"INV-{suffix}", CLIENT, status, NOW, NOW),
    )
    return invoice_id


def _payment(database: Database, invoice: str, *, suffix: str, amount: int) -> None:
    payment = new_id("pay", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES (?, ?, ?, '2026-10-20', ?, 'bank_transfer', 'allocated', ?)
        """,
        (payment, f"REF-{suffix}", CLIENT, amount, NOW),
    )
    database.execute(
        """
        INSERT INTO payment_allocations (id, payment_id, invoice_id, amount_cents, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (new_id("aud", clock=CLOCK), payment, invoice, amount, NOW),
    )


def test_an_invoice_paid_in_pieces_is_counted_once(database: Database) -> None:
    split = _invoice(database, suffix="a")
    _payment(database, split, suffix="a", amount=4_000)
    _payment(database, split, suffix="b", amount=6_000)
    _invoice(database, suffix="b", status="paid")
    rows = part_payments(database, since="2026-10-01", until="2026-10-31")
    assert [(row["invoices"], row["part_paid"], row["part_bp"]) for row in rows] == [(2, 1, 5_000)]
    assert rows[0]["payments_per_invoice_bp"] == 10_000


def test_a_draft_is_not_counted(database: Database) -> None:
    _invoice(database, suffix="c", status="draft")
    assert part_payments(database, since="2026-10-01", until="2026-10-31") == []
