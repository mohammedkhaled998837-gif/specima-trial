"""Whether the rush premium is growing against the same month a year ago."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, START
from specima.clock import format_instant
from specima.store.db import Database
from specima.store.rush_pace import rush_pace

NOW = format_instant(START)


def _invoice(database: Database, *, suffix: str, issued: str, rush: int, base: int) -> None:
    invoice = f"inv-rp-{suffix}"
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, 'issued', ?, ?, ?, 0, 0, ?, 0, ?, ?)
        """,
        (
            invoice,
            f"INV-RP{suffix}",
            CLIENT,
            issued,
            issued,
            issued,
            issued,
            base + rush,
            base + rush,
            NOW,
            NOW,
        ),
    )
    database.execute(
        """
        INSERT INTO invoice_lines (
            id, invoice_id, position, kind, description, sample_test_id, quantity,
            unit_price_cents, amount_cents
        ) VALUES (?, ?, 1, 'test', 'Nitrate', NULL, 1, ?, ?)
        """,
        (f"inl-rp-{suffix}-a", invoice, base, base),
    )
    database.execute(
        """
        INSERT INTO invoice_lines (
            id, invoice_id, position, kind, description, sample_test_id, quantity,
            unit_price_cents, amount_cents
        ) VALUES (?, ?, 2, 'rush', 'Rush', NULL, 1, ?, ?)
        """,
        (f"inl-rp-{suffix}-b", invoice, rush, rush),
    )


@pytest.fixture
def bench(database: Database) -> Database:
    _invoice(database, suffix="a", issued="2025-03-10", rush=1000, base=4000)
    _invoice(database, suffix="b", issued="2026-03-10", rush=1500, base=4000)
    return database


def test_the_premium_is_read_against_the_same_month_last_year(bench: Database) -> None:
    rows = rush_pace(bench, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    assert rows[0]["month"] == "2026-03"
    assert rows[0]["rush_cents"] == 1500
    assert rows[0]["billed_cents"] == 5500
    assert rows[0]["share_bp"] == 2727
    assert rows[0]["prior_cents"] == 1000
    assert rows[0]["change_bp"] == 5000


def test_a_month_with_no_premium_last_year_has_no_change(bench: Database) -> None:
    _invoice(bench, suffix="c", issued="2026-06-10", rush=800, base=2000)
    rows = rush_pace(bench, since="2026-06-01", until="2026-06-30")
    assert rows[0]["prior_cents"] == 0
    assert "change_bp" not in rows[0]


def test_a_window_without_rush_work_has_no_rows(bench: Database) -> None:
    assert rush_pace(bench, since="2026-09-01", until="2026-09-30") == []
