"""Whether the corrections are growing faster than the work, month by month."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, START
from specima.clock import format_instant
from specima.store.credit_pace import credit_pace
from specima.store.db import Database

NOW = format_instant(START)


def _invoice(database: Database, *, suffix: str) -> None:
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-03-01', '2026-03-31', 'issued', '2026-03-10', '2026-04-09',
                  9000, 0, 0, 9000, 0, ?, ?)
        """,
        (f"inv-cp-{suffix}", f"INV-CP{suffix}", CLIENT, NOW, NOW),
    )


def _credit(database: Database, *, suffix: str, cents: int, on: str) -> None:
    database.execute(
        """
        INSERT INTO credit_notes (
            id, number, invoice_id, reason, amount_cents, issued_on, created_at
        ) VALUES (?, ?, ?, 'rework', ?, ?, ?)
        """,
        (f"crn-cp-{suffix}", f"CN-CP{suffix}", "inv-cp-1", cents, on, NOW),
    )


@pytest.fixture
def bench(database: Database) -> Database:
    _invoice(database, suffix="1")
    _credit(database, suffix="a", cents=2000, on="2025-03-20")
    _credit(database, suffix="b", cents=3000, on="2026-03-20")
    return database


def test_the_month_is_read_against_the_same_month_last_year(bench: Database) -> None:
    rows = credit_pace(bench, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    assert rows[0]["month"] == "2026-03"
    assert rows[0]["notes"] == 1
    assert rows[0]["credited_cents"] == 3000
    assert rows[0]["prior_cents"] == 2000
    assert rows[0]["change_cents"] == 1000
    assert rows[0]["change_bp"] == 5000


def test_a_month_with_nothing_last_year_has_no_change(bench: Database) -> None:
    _credit(bench, suffix="c", cents=500, on="2026-06-05")
    rows = credit_pace(bench, since="2026-06-01", until="2026-06-30")
    assert rows[0]["prior_cents"] == 0
    assert "change_bp" not in rows[0]


def test_a_window_without_credit_notes_has_no_rows(bench: Database) -> None:
    assert credit_pace(bench, since="2026-09-01", until="2026-09-30") == []
