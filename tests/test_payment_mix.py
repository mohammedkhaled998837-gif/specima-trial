"""How each account pays, quarter by quarter.

Three rules carry the report: a reversed payment is not money that arrived, a method's share is of
that account's own quarter rather than of the laboratory's, and the shares of a quarter add up to
the whole.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.payment_mix import payment_mix

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _payment(database: Database, *, suffix: str, received: str, amount: int, method: str) -> None:
    ident = new_id("pay", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, 'received', ?)
        """,
        (ident, f"REF-PM-{suffix}", CLIENT, received, amount, method, NOW),
    )


def test_each_method_keeps_its_share_of_the_quarter(database: Database) -> None:
    _payment(database, suffix="a", received="2026-02-05", amount=3_000, method="bank_transfer")
    _payment(database, suffix="b", received="2026-02-06", amount=1_000, method="card")
    rows = payment_mix(database, since="2026-01-01", until="2026-03-31")
    assert [(row["method"], row["received_cents"], row["share_bp"]) for row in rows] == [
        ("bank_transfer", 3_000, 7_500),
        ("card", 1_000, 2_500),
    ]


def test_a_reversed_payment_did_not_arrive(database: Database) -> None:
    _payment(database, suffix="c", received="2026-02-05", amount=3_000, method="cash")
    database.execute("UPDATE payments SET status = 'reversed'")
    assert payment_mix(database, since="2026-01-01", until="2026-03-31") == []


def test_the_quarter_is_worked_out_from_the_receipt_day(database: Database) -> None:
    _payment(database, suffix="d", received="2026-05-05", amount=3_000, method="cash")
    rows = payment_mix(database, since="2026-01-01", until="2026-06-30")
    assert [(row["quarter"], row["share_bp"]) for row in rows] == [("2026-Q2", 10_000)]
