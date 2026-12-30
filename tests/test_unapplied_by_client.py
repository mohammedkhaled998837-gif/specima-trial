"""Unapplied money added up per account.

The rules worth testing are that the oldest and newest ages are the extremes of the account's own
payments, that money arriving after the report day is not counted, and that the minimum age keeps
only the accounts whose oldest money is at least that old.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.unapplied_age import unapplied_by_client

NOW = format_instant(START)
CLOCK = FixedClock(START)
AT = "2026-10-31"


def _payment(database: Database, *, suffix: str, received: str, amount: int) -> None:
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES (?, ?, ?, ?, ?, 'bank_transfer', 'received', ?)
        """,
        (
            new_id("pay", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            f"REF-{suffix}",
            CLIENT,
            received,
            amount,
            NOW,
        ),
    )


def test_the_extremes_are_the_accounts_own(database: Database) -> None:
    _payment(database, suffix="a", received="2026-10-01", amount=5_000)
    _payment(database, suffix="b", received="2026-10-21", amount=2_000)
    rows = unapplied_by_client(database, at=AT)
    assert [
        (row["payments"], row["unapplied_cents"], row["oldest_days"], row["newest_days"])
        for row in rows
    ] == [(2, 7_000, 30, 10)]


def test_money_after_the_report_day_is_not_counted(database: Database) -> None:
    _payment(database, suffix="c", received="2026-11-02", amount=9_000)
    assert unapplied_by_client(database, at=AT) == []


def test_the_minimum_age_keeps_only_older_money(database: Database) -> None:
    _payment(database, suffix="d", received="2026-10-29", amount=1_000)
    assert unapplied_by_client(database, at=AT, min_days=7) == []
    assert len(unapplied_by_client(database, at=AT, min_days=2)) == 1
