"""How much of the money that came in went back out.

Three rules carry the report: a reversed payment is not received money, a refund is counted in the
month it was refunded rather than the month the payment arrived, and a refund with no receipts in
the window still appears with a base of zero.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.store.db import Database
from specima.store.refund_share import refund_share

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _payment(
    database: Database, *, suffix: str, received: str, amount: int, status: str = "received"
) -> str:
    ident = f"pay-rs-{suffix}"
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES (?, ?, ?, ?, ?, 'bank_transfer', ?, ?)
        """,
        (ident, f"REF-RS-{suffix}", CLIENT, received, amount, status, NOW),
    )
    return ident


def _refund(
    database: Database, *, suffix: str, payment_id: str, refunded: str, amount: int
) -> None:
    database.execute(
        """
        INSERT INTO payment_refunds (
            id, payment_id, amount_cents, method, refunded_on, reason, created_at
        ) VALUES (?, ?, ?, 'bank_transfer', ?, 'duplicate payment', ?)
        """,
        (f"rfd-rs-{suffix}", payment_id, amount, refunded, NOW),
    )


def test_the_refunded_share_is_read_against_the_receipts(database: Database) -> None:
    payment = _payment(database, suffix="a", received="2026-02-05", amount=4_000)
    _refund(database, suffix="1", payment_id=payment, refunded="2026-02-12", amount=2_000)
    rows = refund_share(database, since="2026-02-01", until="2026-02-28")
    assert [(row["received_cents"], row["refunded_cents"], row["refunded_bp"]) for row in rows] == [
        (4_000, 2_000, 5_000)
    ]
    assert rows[0]["refunds"] == 1


def test_a_reversed_payment_is_not_received_money(database: Database) -> None:
    _payment(database, suffix="b", received="2026-02-05", amount=4_000, status="reversed")
    assert refund_share(database, since="2026-02-01", until="2026-02-28") == []


def test_a_refund_is_counted_in_the_month_it_was_refunded(database: Database) -> None:
    payment = _payment(database, suffix="c", received="2026-01-20", amount=4_000)
    _refund(database, suffix="2", payment_id=payment, refunded="2026-02-03", amount=1_000)
    rows = refund_share(database, since="2026-02-01", until="2026-02-28")
    assert [(row["month"], row["received_cents"], row["refunded_cents"]) for row in rows] == [
        ("2026-02", 0, 1_000)
    ]
