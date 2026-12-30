"""Money that left the account, and which payment it came out of.

A refund is read on the day it left, not the day the payment arrived, so the tests that
matter are the ones about the window, the client narrowing and the reason - the three
things the bank reconciliation and the client's statement both ask for.
"""

from __future__ import annotations

import pytest

import lab_setup
from specima.clock import FixedClock, format_instant
from specima.errors import InputError, NotFoundError
from specima.ids import new_id
from specima.store.db import Database
from specima.store.refund_report import refunds_in_window

CLOCK = FixedClock(lab_setup.START)
NOW = format_instant(lab_setup.START)


def _payment(database: Database, *, suffix: str, on: str, cents: int) -> str:
    ident = new_id("pay", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES (?, ?, ?, ?, ?, 'bank_transfer', 'received', ?)
        """,
        (ident, f"PAY-{suffix}", lab_setup.CLIENT, on, cents, NOW),
    )
    return ident


def _refund(
    database: Database, *, payment_id: str, suffix: str, on: str, cents: int, reason: str
) -> None:
    database.execute(
        """
        INSERT INTO payment_refunds (
            id, payment_id, amount_cents, method, refunded_on, reason, created_at
        ) VALUES (?, ?, ?, 'bank_transfer', ?, ?, ?)
        """,
        (
            new_id("rfd", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            payment_id,
            cents,
            on,
            reason,
            NOW,
        ),
    )


def test_a_refund_carries_its_client_payment_and_reason(database: Database) -> None:
    payment_id = _payment(database, suffix="a", on="2026-03-02", cents=5_000)
    _refund(
        database,
        payment_id=payment_id,
        suffix="b",
        on="2026-03-09",
        cents=2_000,
        reason="duplicate transfer",
    )
    rows = refunds_in_window(database, since="2026-03-01", until="2026-03-31")
    assert rows == [
        {
            "refunded_on": "2026-03-09",
            "client": "NW-1",
            "name": "Northline Water",
            "payment": "PAY-a",
            "method": "bank_transfer",
            "reason": "duplicate transfer",
            "amount_cents": 2_000,
        }
    ]


def test_the_window_is_read_on_the_day_the_money_left(database: Database) -> None:
    payment_id = _payment(database, suffix="c", on="2026-03-02", cents=5_000)
    _refund(
        database, payment_id=payment_id, suffix="d", on="2026-04-02", cents=1_000, reason="late"
    )
    assert refunds_in_window(database, since="2026-03-01", until="2026-03-31") == []
    assert len(refunds_in_window(database, since="2026-04-01", until="2026-04-30")) == 1


def test_both_ends_of_the_window_are_included(database: Database) -> None:
    payment_id = _payment(database, suffix="e", on="2026-03-02", cents=5_000)
    _refund(database, payment_id=payment_id, suffix="f", on="2026-03-01", cents=100, reason="first")
    _refund(database, payment_id=payment_id, suffix="g", on="2026-03-31", cents=100, reason="last")
    rows = refunds_in_window(database, since="2026-03-01", until="2026-03-31")
    assert [row["refunded_on"] for row in rows] == ["2026-03-01", "2026-03-31"]


def test_the_client_narrowing_keeps_one_account(database: Database) -> None:
    payment_id = _payment(database, suffix="h", on="2026-03-02", cents=5_000)
    _refund(database, payment_id=payment_id, suffix="i", on="2026-03-09", cents=900, reason="x")
    assert (
        len(refunds_in_window(database, since="2026-03-01", until="2026-03-31", client_code="nw-1"))
        == 1
    )
    with pytest.raises(NotFoundError, match="no such client"):
        refunds_in_window(database, since="2026-03-01", until="2026-03-31", client_code="ZZ-9")


def test_a_reversed_window_is_refused(database: Database) -> None:
    with pytest.raises(InputError, match="must end on or after"):
        refunds_in_window(database, since="2026-03-31", until="2026-03-01")
