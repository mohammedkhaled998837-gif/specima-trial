"""Whether the laboratory is writing off more than it did a year ago."""

from __future__ import annotations

import json

import pytest

from lab_setup import CLIENT, START
from specima.clock import format_instant
from specima.store.db import Database
from specima.store.writeoff_pace import writeoff_pace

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
        (f"inv-wp-{suffix}", f"INV-WP{suffix}", CLIENT, NOW, NOW),
    )


def _write_off(database: Database, *, suffix: str, at: str, cents: int) -> None:
    database.execute(
        """
        INSERT INTO audit_entries (
            id, at, actor, action, entity_type, entity_id, before_json, after_json
        ) VALUES (?, ?, 'nour', 'invoice.write_off', 'invoice', ?, ?, '{}')
        """,
        (f"aud-wp-{suffix}", at, f"inv-wp-{suffix}", json.dumps({"outstanding_cents": cents})),
    )


@pytest.fixture
def bench(database: Database) -> Database:
    _invoice(database, suffix="a")
    _invoice(database, suffix="b")
    _write_off(database, suffix="a", at="2025-03-20T09:00:00Z", cents=2000)
    _write_off(database, suffix="b", at="2026-03-20T09:00:00Z", cents=3000)
    return database


def test_the_month_is_read_against_the_same_month_last_year(bench: Database) -> None:
    rows = writeoff_pace(bench, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    assert rows[0]["month"] == "2026-03"
    assert rows[0]["invoices"] == 1
    assert rows[0]["written_off_cents"] == 3000
    assert rows[0]["prior_cents"] == 2000
    assert rows[0]["change_cents"] == 1000
    assert rows[0]["change_bp"] == 5000


def test_a_month_with_nothing_written_off_last_year_has_no_change(bench: Database) -> None:
    _invoice(bench, suffix="c")
    _write_off(bench, suffix="c", at="2026-06-05T09:00:00Z", cents=700)
    rows = writeoff_pace(bench, since="2026-06-01", until="2026-06-30")
    assert rows[0]["prior_cents"] == 0
    assert "change_bp" not in rows[0]


def test_a_window_without_write_offs_has_no_rows(bench: Database) -> None:
    assert writeoff_pace(bench, since="2026-09-01", until="2026-09-30") == []
