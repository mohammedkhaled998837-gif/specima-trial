"""Chasing the whole overdue book on one day.

A run records a reminder per invoice, so the tests that matter are the ones that keep it
safe to run twice, that leave a fresh debt alone, and that name why an invoice was skipped
instead of silently leaving it out.
"""

from __future__ import annotations

import pytest

import lab_setup
from specima.clock import FixedClock, format_instant
from specima.errors import RuleViolation
from specima.ids import new_id
from specima.store.chase_run import remind_overdue
from specima.store.db import Database

CLOCK = FixedClock(lab_setup.START)
NOW = format_instant(lab_setup.START)


def _invoice(database: Database, *, suffix: str, due: str, total: int) -> str:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, credited_cents,
            created_at, updated_at
        ) VALUES (?, ?, ?, '2026-01-01', '2026-01-31', 'issued', '2026-01-31', ?,
                  ?, 0, 0, ?, 0, 0, ?, ?)
        """,
        (ident, f"INV-{suffix}", lab_setup.CLIENT, due, total, total, NOW, NOW),
    )
    return ident


def test_every_overdue_invoice_gets_one_reminder(database: Database) -> None:
    _invoice(database, suffix="1", due="2026-03-01", total=5_000)
    _invoice(database, suffix="2", due="2026-03-10", total=2_000)
    rows = remind_overdue(
        database, actor="nour", on="2026-03-14", channel="email", note="first chase"
    )
    assert [row["status"] for row in rows] == ["recorded", "recorded"]
    assert rows[0]["days_overdue"] == 13
    assert rows[0]["outstanding_cents"] == 5_000
    assert database.scalar("SELECT count(*) FROM invoice_reminders") == 2


def test_a_second_run_on_the_same_day_records_nothing(database: Database) -> None:
    _invoice(database, suffix="3", due="2026-03-01", total=5_000)
    remind_overdue(database, actor="nour", on="2026-03-14", channel="email")
    rows = remind_overdue(database, actor="nour", on="2026-03-14", channel="email")
    assert rows[0]["status"] == "skipped"
    assert rows[0]["note"] == "already reminded today"
    assert database.scalar("SELECT count(*) FROM invoice_reminders") == 1


def test_a_fresh_debt_is_left_alone(database: Database) -> None:
    _invoice(database, suffix="4", due="2026-03-12", total=1_000)
    rows = remind_overdue(database, actor="nour", on="2026-03-14", channel="email", min_days=7)
    assert rows[0]["status"] == "skipped"
    assert "under the 7-day minimum" in rows[0]["note"]


def test_an_unknown_channel_is_refused(database: Database) -> None:
    with pytest.raises(RuleViolation, match="unknown reminder channel"):
        remind_overdue(database, actor="nour", on="2026-03-14", channel="carrier-pigeon")


def test_the_client_narrowing_chases_one_account(database: Database) -> None:
    _invoice(database, suffix="5", due="2026-03-01", total=5_000)
    rows = remind_overdue(
        database, actor="nour", on="2026-03-14", channel="phone", client_code="nw-1"
    )
    assert len(rows) == 1
    assert rows[0]["status"] == "recorded"
