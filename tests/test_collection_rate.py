"""How much of each quarter's billing the office actually collected.

Three rules carry the report: the money is tied to the invoices issued in the window rather than
to the day it arrived, a reversed payment collected nothing, and the share is against that
account's own quarter.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.collection_rate import collection_rate
from specima.store.db import Database

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _invoice(database: Database, *, suffix: str, total: int, issued: str) -> str:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, 'issued', ?, ?, ?, 0, 0, ?, 0, ?, ?)
        """,
        (ident, f"INV-{suffix}", CLIENT, issued, issued, issued, issued, total, total, NOW, NOW),
    )
    return ident


def _collect(
    database: Database, *, invoice_id: str, suffix: str, amount: int, status: str = "allocated"
) -> None:
    payment = f"pay-cr-{suffix}"
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES (?, ?, ?, '2026-02-10', ?, 'bank_transfer', ?, ?)
        """,
        (payment, f"REF-CR-{suffix}", CLIENT, amount, status, NOW),
    )
    database.execute(
        """
        INSERT INTO payment_allocations (id, payment_id, invoice_id, amount_cents, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (f"alc-cr-{suffix}", payment, invoice_id, amount, NOW),
    )


def test_the_collected_share_is_read_against_the_quarter(database: Database) -> None:
    first = _invoice(database, suffix="a", total=10_000, issued="2026-02-10")
    _invoice(database, suffix="b", total=10_000, issued="2026-03-10")
    _collect(database, invoice_id=first, suffix="1", amount=5_000)
    rows = collection_rate(database, since="2026-01-01", until="2026-03-31")
    assert [
        (row["invoiced_cents"], row["collected_cents"], row["collected_bp"]) for row in rows
    ] == [(20_000, 5_000, 2_500)]


def test_a_reversed_payment_collected_nothing(database: Database) -> None:
    invoice = _invoice(database, suffix="c", total=10_000, issued="2026-02-10")
    _collect(database, invoice_id=invoice, suffix="2", amount=4_000, status="reversed")
    rows = collection_rate(database, since="2026-01-01", until="2026-03-31")
    assert rows[0]["collected_cents"] == 0


def test_an_invoice_outside_the_window_is_not_read(database: Database) -> None:
    _invoice(database, suffix="d", total=10_000, issued="2026-05-10")
    assert collection_rate(database, since="2026-01-01", until="2026-03-31") == []
