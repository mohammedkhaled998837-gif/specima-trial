"""Receipts month by month: the same money as the window total, split by how it arrived.

The rules worth testing are that a reversed payment is not money, that each method's share is of
its own month, and that a month with one method says ten thousand basis points.
"""

from __future__ import annotations

from lab_setup import START
from specima.clock import format_instant
from specima.store.db import Database
from specima.store.payment_receipts import receipts_by_month_and_method

NOW = format_instant(START)


def _payment(
    database: Database,
    *,
    suffix: str,
    received: str,
    method: str,
    amount: int,
    status: str = "received",
) -> None:
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES (?, ?, (SELECT id FROM clients LIMIT 1), ?, ?, ?, ?, ?)
        """,
        (f"pay-{suffix}", f"REF-{suffix}", received, amount, method, status, NOW),
    )


def test_each_method_gets_its_share_of_its_own_month(database: Database) -> None:
    _payment(database, suffix="a", received="2026-10-02", method="bank_transfer", amount=300_000)
    _payment(database, suffix="b", received="2026-10-09", method="card", amount=100_000)
    _payment(database, suffix="c", received="2026-11-02", method="card", amount=50_000)
    rows = receipts_by_month_and_method(database, since="2026-10-01", until="2026-11-30")
    seen = [(row["month"], row["method"], row["amount_cents"], row["share_bp"]) for row in rows]
    assert seen == [
        ("2026-10", "bank_transfer", 300_000, 7_500),
        ("2026-10", "card", 100_000, 2_500),
        ("2026-11", "card", 50_000, 10_000),
    ]


def test_a_reversed_payment_is_not_money(database: Database) -> None:
    _payment(
        database,
        suffix="d",
        received="2026-10-02",
        method="card",
        amount=10_000,
        status="reversed",
    )
    assert receipts_by_month_and_method(database, since="2026-10-01", until="2026-10-31") == []
