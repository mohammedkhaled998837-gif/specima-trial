"""Revenue and tax read month by month.

The tests that matter are that a month is the month the document was dated, that a draft and a
voided invoice are not revenue, and that a credit note lands in the month it was issued rather
than the month of the invoice it reversed.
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
from specima.store.revenue_reports import revenue_by_month
from specima.store.tax import tax_by_month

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


def test_revenue_is_grouped_by_the_month_the_invoice_was_issued(database: Database) -> None:
    _invoice(database, suffix="a", issued="2026-07-04", cents=1_000)
    _invoice(database, suffix="b", issued="2026-07-28", cents=2_000)
    _invoice(database, suffix="c", issued="2026-08-02", cents=4_000)
    rows = revenue_by_month(database, since="2026-07-01", until="2026-08-31")
    assert [(row["month"], row["total_cents"]) for row in rows] == [
        ("2026-07", 3_000),
        ("2026-08", 4_000),
    ]


def test_a_draft_or_void_invoice_is_not_revenue(database: Database) -> None:
    _invoice(database, suffix="d", issued="2026-07-04", cents=1_000, status="draft")
    _invoice(database, suffix="e", issued="2026-07-05", cents=1_000, status="void")
    assert revenue_by_month(database, since="2026-07-01", until="2026-07-31") == []


def test_a_month_outside_the_window_is_not_listed(database: Database) -> None:
    _invoice(database, suffix="f", issued="2026-06-30", cents=1_000)
    assert revenue_by_month(database, since="2026-07-01", until="2026-07-31") == []


def test_the_tax_months_carry_their_own_credits(database: Database) -> None:
    invoice_id = _invoice(database, suffix="g", issued="2026-07-04", cents=1_000)
    _credit(database, suffix="g", invoice_id=invoice_id, issued="2026-08-03", cents=500)
    rows = tax_by_month(database, since="2026-07-01", until="2026-08-31")
    assert [row["month"] for row in rows] == ["2026-07", "2026-08"]
    assert rows[0]["tax_cents"] == 100
    assert rows[0]["credits"] == 0
    assert rows[1]["invoices"] == 0
    assert rows[1]["credited_tax_cents"] == 50
    assert rows[1]["tax_after_credits_cents"] == -50


def test_a_tax_window_that_ends_before_it_starts_is_refused(database: Database) -> None:
    with pytest.raises(InputError, match="on or after"):
        tax_by_month(database, since="2026-08-31", until="2026-07-01")
