"""Void invoices: how much of a month's billing was withdrawn.

The rules worth testing are that a draft is not counted at all, that a void counts once at its
full value, and that the share is measured on value rather than count.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.void_invoices import void_invoices

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _invoice(database: Database, *, suffix: str, issued: str, total: int, status: str) -> None:
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-10-01', '2026-10-31', ?, ?, '2026-11-30', ?, 0, 0, ?, 0, ?, ?)
        """,
        (
            new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            f"INV-{suffix}",
            CLIENT,
            status,
            issued,
            total,
            total,
            NOW,
            NOW,
        ),
    )
    if status == "void":
        database.execute(
            "UPDATE invoices SET voided_on=issue_date,voided_draft=0 WHERE number=?",
            (f"INV-{suffix}",),
        )


def test_a_month_counts_issued_and_voided_value(database: Database) -> None:
    _invoice(database, suffix="a", issued="2026-10-02", total=100_000, status="issued")
    _invoice(database, suffix="b", issued="2026-10-05", total=300_000, status="void")
    rows = void_invoices(database, since="2026-10-01", until="2026-10-31")
    assert rows == [
        {
            "month": "2026-10",
            "invoices": 2,
            "issued_cents": 400_000,
            "voided": 1,
            "voided_cents": 300_000,
            "void_bp": 7_500,
        }
    ]


def test_a_draft_is_not_counted(database: Database) -> None:
    _invoice(database, suffix="c", issued="2026-10-02", total=100_000, status="draft")
    assert void_invoices(database, since="2026-10-01", until="2026-10-31") == []


def test_a_month_without_a_void_says_zero(database: Database) -> None:
    _invoice(database, suffix="d", issued="2026-10-02", total=100_000, status="paid")
    rows = void_invoices(database, since="2026-10-01", until="2026-10-31")
    assert [(row["voided"], row["void_bp"]) for row in rows] == [(0, 0)]
