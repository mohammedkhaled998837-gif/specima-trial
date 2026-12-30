"""Money that has been sitting long enough to ask about.

`payment unapplied --min-days` is the filter the office uses to leave this morning's receipts out
of the conversation, so the tests that matter are the age line and that a minimum of zero keeps
everything.
"""

from __future__ import annotations

import lab_setup
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.payment_ledger import unapplied_payments

CLOCK = FixedClock(lab_setup.START)
NOW = format_instant(lab_setup.START)


def _payment(database: Database, *, suffix: str, on: str, cents: int) -> None:
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES (?, ?, ?, ?, ?, 'cash', 'received', ?)
        """,
        (
            new_id("pay", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            f"PAY-{suffix}",
            lab_setup.CLIENT,
            on,
            cents,
            NOW,
        ),
    )


def test_the_age_line_leaves_fresh_money_out(database: Database) -> None:
    _payment(database, suffix="a", on="2026-03-10", cents=1000)
    _payment(database, suffix="b", on="2026-03-01", cents=2000)
    assert len(unapplied_payments(database)) == 2
    old = unapplied_payments(database, min_days=7)
    assert [row["reference"] for row in old] == ["PAY-b"]


def test_a_minimum_of_zero_keeps_everything(database: Database) -> None:
    _payment(database, suffix="c", on="2026-03-14", cents=1000)
    assert len(unapplied_payments(database, min_days=0)) == 1
