"""Which day of the week the money arrives."""

from __future__ import annotations

from lab_setup import CLIENT
from specima.store.db import Database
from specima.store.receipt_weekday import receipt_weekday


def _payment(
    database: Database, index: int, day: str, amount: int, status: str = "received"
) -> None:
    database.execute(
        """
        INSERT INTO payments (id, reference, client_id, received_on, amount_cents, method, status,
                              created_at)
        VALUES (?, ?, ?, ?, ?, 'bank_transfer', ?, ?)
        """,
        (f"pay-rw-{index}", f"RC-RW{index}", CLIENT, day, amount, status, f"{day}T00:00:00Z"),
    )


def test_the_week_is_read_in_order(database: Database) -> None:
    _payment(database, 1, "2026-03-16", 4000)
    _payment(database, 2, "2026-03-16", 1000)
    _payment(database, 3, "2026-03-20", 5000)
    rows = receipt_weekday(database, since="2026-03-01", until="2026-03-31")
    assert [row["weekday"] for row in rows] == ["Monday", "Friday"]
    assert rows[0]["amount_cents"] == 5000
    assert rows[0]["share_bp"] == 5000
    assert rows[1]["receipts"] == 1


def test_a_reversed_payment_is_not_money(database: Database) -> None:
    _payment(database, 1, "2026-03-16", 4000)
    _payment(database, 2, "2026-03-17", 9000, status="reversed")
    rows = receipt_weekday(database, since="2026-03-01", until="2026-03-31")
    assert [row["weekday"] for row in rows] == ["Monday"]
    assert rows[0]["share_bp"] == 10_000
