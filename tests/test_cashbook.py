"""The days that moved money, and the figure that runs across them.

A cash book is read for two things: what one day did, and where the window ended up. The
tests that matter are the ones that decide what counts - a reversed payment does not, a
refund comes off the day it left - and that the running figure adds the days in order.
"""

from __future__ import annotations

import pytest

import lab_setup
from specima.clock import FixedClock, format_instant
from specima.errors import InputError
from specima.ids import new_id
from specima.store.cashbook import cashbook
from specima.store.db import Database

CLOCK = FixedClock(lab_setup.START)
NOW = format_instant(lab_setup.START)


def _payment(
    database: Database, *, suffix: str, on: str, cents: int, status: str = "received"
) -> str:
    ident = new_id("pay", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES (?, ?, ?, ?, ?, 'bank_transfer', ?, ?)
        """,
        (ident, f"PAY-{suffix}", lab_setup.CLIENT, on, cents, status, NOW),
    )
    return ident


def _refund(database: Database, *, payment_id: str, suffix: str, on: str, cents: int) -> None:
    database.execute(
        """
        INSERT INTO payment_refunds (
            id, payment_id, amount_cents, method, refunded_on, reason, created_at
        ) VALUES (?, ?, ?, 'bank_transfer', ?, 'duplicate transfer', ?)
        """,
        (
            new_id("rfd", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            payment_id,
            cents,
            on,
            NOW,
        ),
    )


def test_a_day_carries_its_receipts_and_its_count(database: Database) -> None:
    _payment(database, suffix="a", on="2026-03-02", cents=5_000)
    _payment(database, suffix="b", on="2026-03-02", cents=2_500)
    rows = cashbook(database, since="2026-03-01", until="2026-03-31")
    assert rows == [
        {
            "day": "2026-03-02",
            "payments": 2,
            "received_cents": 7_500,
            "refunds": 0,
            "refunded_cents": 0,
            "net_cents": 7_500,
            "running_cents": 7_500,
        }
    ]


def test_a_refund_comes_off_the_day_it_left(database: Database) -> None:
    payment_id = _payment(database, suffix="c", on="2026-03-02", cents=5_000)
    _refund(database, payment_id=payment_id, suffix="d", on="2026-03-09", cents=2_000)
    rows = cashbook(database, since="2026-03-01", until="2026-03-31")
    assert [row["day"] for row in rows] == ["2026-03-02", "2026-03-09"]
    assert rows[1]["refunded_cents"] == 2_000
    assert rows[1]["net_cents"] == -2_000
    assert rows[1]["running_cents"] == 3_000


def test_a_reversed_payment_is_not_money(database: Database) -> None:
    _payment(database, suffix="e", on="2026-03-03", cents=9_000, status="reversed")
    assert cashbook(database, since="2026-03-01", until="2026-03-31") == []


def test_the_running_figure_adds_the_days_in_order(database: Database) -> None:
    _payment(database, suffix="f", on="2026-03-05", cents=1_000)
    _payment(database, suffix="g", on="2026-03-01", cents=3_000)
    _payment(database, suffix="h", on="2026-03-09", cents=500)
    rows = cashbook(database, since="2026-03-01", until="2026-03-31")
    assert [row["running_cents"] for row in rows] == [3_000, 4_000, 4_500]


def test_the_window_includes_its_first_and_last_day(database: Database) -> None:
    _payment(database, suffix="i", on="2026-03-01", cents=100)
    _payment(database, suffix="j", on="2026-03-31", cents=100)
    _payment(database, suffix="k", on="2026-04-01", cents=100)
    rows = cashbook(database, since="2026-03-01", until="2026-03-31")
    assert sum(row["received_cents"] for row in rows) == 200


def test_a_reversed_window_is_refused(database: Database) -> None:
    with pytest.raises(InputError, match="must end on or after"):
        cashbook(database, since="2026-03-31", until="2026-03-01")
