"""How long a client's money has been waiting to be applied.

The list is read for the oldest payment, so the tests that matter are the ones about the age
being counted from the arrival day, a payment after the report day being left out, and the
oldest money coming first.
"""

from __future__ import annotations

import lab_setup
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.unapplied_age import unapplied_with_age

CLOCK = FixedClock(lab_setup.START)
NOW = format_instant(lab_setup.START)


def _payment(database: Database, *, suffix: str, on: str, cents: int) -> str:
    ident = new_id("pay", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES (?, ?, ?, ?, ?, 'cash', 'received', ?)
        """,
        (ident, f"PAY-{suffix}", lab_setup.CLIENT, on, cents, NOW),
    )
    return ident


def test_the_age_is_counted_from_the_day_the_money_arrived(database: Database) -> None:
    _payment(database, suffix="a", on="2026-03-01", cents=5_000)
    rows = unapplied_with_age(database, at="2026-03-14")
    assert rows[0]["days_held"] == 13
    assert rows[0]["unapplied_cents"] == 5_000
    assert rows[0]["client"] == "NW-1"


def test_money_that_arrived_today_is_zero_days_old(database: Database) -> None:
    _payment(database, suffix="b", on="2026-03-14", cents=1_000)
    assert unapplied_with_age(database, at="2026-03-14")[0]["days_held"] == 0


def test_a_payment_after_the_report_day_is_not_counted(database: Database) -> None:
    _payment(database, suffix="c", on="2026-03-20", cents=1_000)
    assert unapplied_with_age(database, at="2026-03-14") == []


def test_the_oldest_money_comes_first(database: Database) -> None:
    _payment(database, suffix="d", on="2026-03-10", cents=1_000)
    _payment(database, suffix="e", on="2026-02-01", cents=2_000)
    rows = unapplied_with_age(database, at="2026-03-14")
    assert [row["reference"] for row in rows] == ["PAY-e", "PAY-d"]
