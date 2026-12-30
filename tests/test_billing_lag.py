"""The billing lag: how long the work waits between its last day and its invoice.

The rules worth testing are that the gap is measured from the end of the period the invoice
covers, that a draft is not billed, and that the worst invoice is the one named.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.billing_lag import billing_lag
from specima.store.db import Database

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _invoice(
    database: Database,
    *,
    suffix: str,
    period_end: str,
    issued: str,
    status: str = "issued",
) -> None:
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1000, 1000, 100, 1100, 0, ?, ?)
        """,
        (
            new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            f"INV-{suffix}",
            CLIENT,
            period_end,
            period_end,
            status,
            issued,
            issued,
            NOW,
            NOW,
        ),
    )


def test_the_lag_is_measured_from_the_end_of_the_work(database: Database) -> None:
    _invoice(database, suffix="a", period_end="2026-01-31", issued="2026-02-10")
    _invoice(database, suffix="b", period_end="2026-02-28", issued="2026-03-30")
    rows = billing_lag(database, since="2026-02-01", until="2026-03-31")
    assert [(row["invoices"], row["mean_days"], row["worst_days"]) for row in rows] == [(2, 20, 30)]


def test_the_worst_invoice_is_named(database: Database) -> None:
    _invoice(database, suffix="c", period_end="2026-01-31", issued="2026-02-02")
    _invoice(database, suffix="d", period_end="2026-01-31", issued="2026-03-05")
    rows = billing_lag(database, since="2026-02-01", until="2026-03-31")
    assert [(row["worst_days"], row["worst_invoice"]) for row in rows] == [(33, "INV-d")]


def test_a_draft_is_not_billed_yet(database: Database) -> None:
    _invoice(database, suffix="e", period_end="2026-01-31", issued="2026-02-10", status="draft")
    assert billing_lag(database, since="2026-02-01", until="2026-03-31") == []


def test_the_window_is_read_on_the_issue_date(database: Database) -> None:
    _invoice(database, suffix="f", period_end="2026-01-31", issued="2026-02-10")
    assert billing_lag(database, since="2026-03-01", until="2026-03-31") == []


def test_an_advance_invoice_is_a_negative_lag(database: Database) -> None:
    _invoice(database, suffix="g", period_end="2026-02-28", issued="2026-02-20")
    rows = billing_lag(database, since="2026-02-01", until="2026-02-28")
    assert [(row["mean_days"], row["worst_days"]) for row in rows] == [(-8, -8)]
