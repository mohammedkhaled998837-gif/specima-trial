"""Revenue and tax read quarter by quarter.

A quarter is a filing period, not a second set of rules: every test here checks that the
quarter is exactly the months it is made of added together, and that a quarter boundary falls
where the calendar says it does.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest

from specima.clock import FixedClock, format_instant
from specima.errors import InputError
from specima.ids import new_id
from specima.store.db import Database
from specima.store.migrations import apply_migrations
from specima.store.reports import quarter_of
from specima.store.revenue_reports import revenue_by_month, revenue_by_quarter
from specima.store.tax import tax_by_month, tax_by_quarter

START = datetime(2026, 9, 20, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)
CLIENT = new_id("clt", clock=CLOCK, random_source=lambda n: b"\x01" * n)
NOW = format_instant(START)


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    handle = Database(tmp_path / "lab.db", CLOCK).open()
    apply_migrations(handle)
    handle.execute(
        """
        INSERT INTO clients (id, code, name, created_at, updated_at)
        VALUES (?, 'NW-1', 'Northline', ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    yield handle
    handle.close()


def _invoice(
    database: Database, *, suffix: str, issued: str, cents: int, status: str = "issued"
) -> str:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    tax = cents // 10
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1000, ?, ?, 0, ?, ?)
        """,
        (
            ident,
            f"INV-{suffix}",
            CLIENT,
            issued,
            issued,
            status,
            issued,
            issued,
            cents - tax,
            tax,
            cents,
            NOW,
            NOW,
        ),
    )
    return ident


def _credit(database: Database, *, suffix: str, invoice_id: str, issued: str, cents: int) -> None:
    tax = cents // 10
    database.execute(
        """
        INSERT INTO credit_notes (
            id, number, invoice_id, amount_cents, net_cents, tax_cents, reason, issued_on,
            created_at
        ) VALUES (?, ?, ?, ?, ?, ?, 'goodwill', ?, ?)
        """,
        (
            new_id("crn", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            f"CRN-{suffix}",
            invoice_id,
            cents,
            cents - tax,
            tax,
            issued,
            NOW,
        ),
    )


@pytest.mark.parametrize(
    ("month", "quarter"),
    [
        ("2026-01", "2026-Q1"),
        ("2026-03", "2026-Q1"),
        ("2026-04", "2026-Q2"),
        ("2026-09", "2026-Q3"),
        ("2026-12", "2026-Q4"),
    ],
)
def test_a_month_falls_in_the_quarter_the_calendar_says(month: str, quarter: str) -> None:
    assert quarter_of(month) == quarter


def test_two_months_of_one_quarter_are_added_together(database: Database) -> None:
    _invoice(database, suffix="a", issued="2026-07-04", cents=1_000)
    _invoice(database, suffix="b", issued="2026-08-02", cents=2_000)
    _invoice(database, suffix="c", issued="2026-09-30", cents=4_000)
    rows = revenue_by_quarter(database, since="2026-07-01", until="2026-09-30")
    assert [(row["quarter"], row["invoices"], row["total_cents"]) for row in rows] == [
        ("2026-Q3", 3, 7_000)
    ]


def test_a_quarter_never_mixes_in_the_one_before_it(database: Database) -> None:
    _invoice(database, suffix="d", issued="2026-06-30", cents=1_000)
    _invoice(database, suffix="e", issued="2026-07-01", cents=2_000)
    rows = revenue_by_quarter(database, since="2026-06-01", until="2026-08-31")
    assert [(row["quarter"], row["total_cents"]) for row in rows] == [
        ("2026-Q2", 1_000),
        ("2026-Q3", 2_000),
    ]


def test_the_quarter_is_the_months_it_is_made_of(database: Database) -> None:
    _invoice(database, suffix="f", issued="2026-07-04", cents=1_000)
    _invoice(database, suffix="g", issued="2026-09-02", cents=5_000)
    months = revenue_by_month(database, since="2026-07-01", until="2026-09-30")
    quarters = revenue_by_quarter(database, since="2026-07-01", until="2026-09-30")
    assert quarters[0]["total_cents"] == sum(row["total_cents"] for row in months)
    assert quarters[0]["outstanding_cents"] == sum(row["outstanding_cents"] for row in months)


def test_a_quarter_carries_the_credits_issued_inside_it(database: Database) -> None:
    invoice = _invoice(database, suffix="h", issued="2026-07-04", cents=1_000)
    _credit(database, suffix="i", invoice_id=invoice, issued="2026-08-11", cents=200)
    months = tax_by_month(database, since="2026-07-01", until="2026-09-30")
    quarters = tax_by_quarter(database, since="2026-07-01", until="2026-09-30")
    assert [(row["quarter"], row["credits"]) for row in quarters] == [("2026-Q3", 1)]
    assert quarters[0]["tax_after_credits_cents"] == sum(
        row["tax_after_credits_cents"] for row in months
    )


def test_a_window_that_ends_before_it_starts_is_refused(database: Database) -> None:
    with pytest.raises(InputError, match="must end on or after"):
        revenue_by_quarter(database, since="2026-09-30", until="2026-07-01")
    with pytest.raises(InputError, match="must end on or after"):
        tax_by_quarter(database, since="2026-09-30", until="2026-07-01")
