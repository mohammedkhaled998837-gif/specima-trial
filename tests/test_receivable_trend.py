"""Whether the money owed is growing, month end by month end."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, START
from specima.clock import format_instant
from specima.errors import InputError
from specima.store.db import Database
from specima.store.receivable_trend import receivable_trend

NOW = format_instant(START)


def _invoice(database: Database, *, suffix: str, issued: str, cents: int) -> None:
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, 'issued', ?, ?, ?, 0, 0, ?, 0, ?, ?)
        """,
        (
            f"inv-rt-{suffix}",
            f"INV-RT{suffix}",
            CLIENT,
            issued,
            issued,
            issued,
            issued,
            cents,
            cents,
            NOW,
            NOW,
        ),
    )


@pytest.fixture
def bench(database: Database) -> Database:
    _invoice(database, suffix="1", issued="2026-01-10", cents=4000)
    _invoice(database, suffix="2", issued="2026-02-10", cents=6000)
    return database


def test_the_balance_is_read_at_each_month_end(bench: Database) -> None:
    rows = receivable_trend(bench, at="2026-03-15", months=3)
    assert [row["month"] for row in rows] == ["2026-01", "2026-02", "2026-03"]
    assert rows[0]["outstanding_cents"] == 4000
    assert rows[1]["outstanding_cents"] == 10000
    assert rows[1]["change_cents"] == 6000
    assert rows[1]["change_bp"] == 15000


def test_a_balance_that_does_not_move_has_a_zero_change(bench: Database) -> None:
    rows = receivable_trend(bench, at="2026-03-15", months=2)
    assert rows[1]["change_cents"] == 0
    assert rows[1]["change_bp"] == 0


def test_the_overdue_count_reads_the_due_date(bench: Database) -> None:
    rows = receivable_trend(bench, at="2026-03-31", months=1)
    assert rows[0]["overdue"] == 2


def test_the_trend_can_be_read_for_one_client(bench: Database) -> None:
    rows = receivable_trend(bench, at="2026-02-28", months=1, client_code="NW-1")
    assert rows[0]["outstanding_cents"] == 10000


def test_a_window_of_no_months_is_refused(bench: Database) -> None:
    with pytest.raises(InputError):
        receivable_trend(bench, at="2026-03-15", months=0)
