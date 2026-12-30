"""The invoices a laboratory should decide about: old, unpaid, still owed.

A write-off is a decision, and the list that precedes it is money-ordered rather than age-ordered,
because the decision is taken on money. The tests that matter are the age line, the balance, the
client narrowing, and the last time anyone asked.
"""

from __future__ import annotations

import lab_setup
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.money_reports import writeoff_candidates

CLOCK = FixedClock(lab_setup.START)
NOW = format_instant(lab_setup.START)


def _invoice(database: Database, *, suffix: str, total: int, due: str) -> str:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2025-12-01', '2025-12-31', 'issued', '2025-10-01', ?,
                  ?, 0, 0, ?, 0, ?, ?)
        """,
        (ident, f"INV-{suffix}", lab_setup.CLIENT, due, total, total, NOW, NOW),
    )
    return ident


def test_an_invoice_younger_than_the_line_is_not_a_candidate(database: Database) -> None:
    _invoice(database, suffix="1", total=50_000, due="2026-01-15")
    assert writeoff_candidates(database, at="2026-03-14", min_days=90) == []


def test_an_old_debt_is_listed_with_its_age_and_balance(database: Database) -> None:
    _invoice(database, suffix="2", total=50_000, due="2025-11-01")
    rows = writeoff_candidates(database, at="2026-03-14", min_days=90)
    assert len(rows) == 1
    assert rows[0]["invoice"] == "INV-2"
    assert rows[0]["client"] == "NW-1"
    assert rows[0]["days_late"] == 133
    assert rows[0]["outstanding_cents"] == 50_000


def test_the_biggest_debt_is_first(database: Database) -> None:
    _invoice(database, suffix="3", total=10_000, due="2025-11-01")
    _invoice(database, suffix="4", total=90_000, due="2025-12-01")
    rows = writeoff_candidates(database, at="2026-03-14", min_days=90)
    assert [row["invoice"] for row in rows] == ["INV-4", "INV-3"]


def test_the_last_reminder_comes_with_the_row(database: Database) -> None:
    invoice_id = _invoice(database, suffix="5", total=30_000, due="2025-11-01")
    database.execute(
        """
        INSERT INTO invoice_reminders (id, invoice_id, sent_on, channel, note, created_at)
        VALUES (?, ?, '2026-02-01', 'email', 'chased', ?)
        """,
        (new_id("rmd", clock=CLOCK, random_source=lambda _: b"\x17" * 10), invoice_id, NOW),
    )
    rows = writeoff_candidates(database, at="2026-03-14", min_days=90)
    assert rows[0]["last_reminder_on"] == "2026-02-01"
