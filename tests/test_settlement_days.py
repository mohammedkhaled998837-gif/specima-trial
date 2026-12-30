"""Invoice settlement: how long each invoice took, and which ones are still open.

The rules worth testing are that the wait is from issue to the last live payment, that an open
invoice carries its age so far and says it is not settled, and that the minimum wait keeps the slow
ones.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.settlement import settlement_days

NOW = format_instant(START)
CLOCK = FixedClock(START)
AT = "2026-10-31"


def _invoice(database: Database, *, suffix: str, issued: str, total: int = 10_000) -> str:
    invoice_id = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-09-01', '2026-09-30', 'issued', ?, '2026-12-01',
                  ?, 0, 0, ?, 0, ?, ?)
        """,
        (invoice_id, f"INV-{suffix}", CLIENT, issued, total, total, NOW, NOW),
    )
    return invoice_id


def _payment(database: Database, invoice: str, *, suffix: str, received: str) -> None:
    payment = new_id("pay", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES (?, ?, ?, ?, 1000, 'bank_transfer', 'allocated', ?)
        """,
        (payment, f"REF-{suffix}", CLIENT, received, NOW),
    )
    database.execute(
        """
        INSERT INTO payment_allocations (id, payment_id, invoice_id, amount_cents, created_at)
        VALUES (?, ?, ?, 1000, ?)
        """,
        (new_id("aud", clock=CLOCK), payment, invoice, NOW),
    )


def test_a_settled_invoice_carries_its_wait(database: Database) -> None:
    invoice = _invoice(database, suffix="a", issued="2026-10-01")
    _payment(database, invoice, suffix="a", received="2026-10-21")
    rows = settlement_days(database, since="2026-10-01", until="2026-10-31", at=AT)
    assert [(row["settled"], row["days"], row["settled_on"]) for row in rows] == [
        ("yes", 20, "2026-10-21")
    ]


def test_an_open_invoice_carries_its_age(database: Database) -> None:
    _invoice(database, suffix="b", issued="2026-10-11")
    rows = settlement_days(database, since="2026-10-01", until="2026-10-31", at=AT)
    assert [(row["settled"], row["days"], row["settled_on"]) for row in rows] == [("no", 20, "")]


def test_the_minimum_wait_keeps_the_slow_ones(database: Database) -> None:
    quick = _invoice(database, suffix="c", issued="2026-10-01")
    _payment(database, quick, suffix="b", received="2026-10-03")
    slow = _invoice(database, suffix="d", issued="2026-10-01")
    _payment(database, slow, suffix="c", received="2026-10-29")
    rows = settlement_days(database, since="2026-10-01", until="2026-10-31", at=AT, min_days=14)
    assert [(row["invoice"], row["days"]) for row in rows] == [("INV-d", 28)]
