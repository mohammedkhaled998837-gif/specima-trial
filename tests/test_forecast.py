"""What the open invoices should bring in, in the buckets a plan is written in.

The forecast is read for two things: the money already late, which is expected now, and the
weeks after it. The tests that matter are the ones that decide where an invoice lands - the
report day itself, the edge of a week, and past the horizon - and that the buckets add up to
what the invoices owe.
"""

from __future__ import annotations

import pytest

import lab_setup
from specima.clock import FixedClock, format_instant
from specima.errors import InputError
from specima.ids import new_id
from specima.store.db import Database
from specima.store.forecast import expected_collections

CLOCK = FixedClock(lab_setup.START)
NOW = format_instant(lab_setup.START)


def _invoice(database: Database, *, suffix: str, due: str, total: int, paid: int = 0) -> str:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    status = "paid" if paid >= total else ("issued" if paid == 0 else "part_paid")
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-03-01', '2026-03-31', ?, '2026-03-31', ?,
                  ?, 0, 0, ?, ?, ?, ?)
        """,
        (ident, f"INV-{suffix}", lab_setup.CLIENT, status, due, total, total, paid, NOW, NOW),
    )
    return ident


def test_an_invoice_due_before_the_report_day_is_overdue(database: Database) -> None:
    _invoice(database, suffix="1", due="2026-06-01", total=5_000)
    rows = expected_collections(database, at="2026-06-10", within_days=28)
    assert rows[0] == {"bucket": "overdue", "invoices": 1, "expected_cents": 5_000}


def test_the_report_day_starts_the_first_week(database: Database) -> None:
    _invoice(database, suffix="2", due="2026-06-10", total=2_000)
    _invoice(database, suffix="3", due="2026-06-16", total=3_000)
    rows = expected_collections(database, at="2026-06-10", within_days=28)
    assert rows == [
        {"bucket": "2026-06-10..2026-06-16", "invoices": 2, "expected_cents": 5_000},
    ]


def test_a_week_edge_opens_the_next_bucket(database: Database) -> None:
    _invoice(database, suffix="4", due="2026-06-17", total=1_000)
    rows = expected_collections(database, at="2026-06-10", within_days=28)
    assert rows[0]["bucket"] == "2026-06-17..2026-06-23"
    assert rows[0]["expected_cents"] == 1_000


def test_an_invoice_past_the_horizon_is_named_rather_than_dropped(database: Database) -> None:
    _invoice(database, suffix="5", due="2026-12-01", total=7_000)
    rows = expected_collections(database, at="2026-06-10", within_days=28)
    assert rows == [{"bucket": "beyond", "invoices": 1, "expected_cents": 7_000}]


def test_a_settled_invoice_is_not_expected(database: Database) -> None:
    invoice_id = _invoice(database, suffix="6", due="2026-06-12", total=4_000)
    payment = new_id("pay", clock=CLOCK, random_source=lambda _: b"settledpay"[:10])
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES (?, 'PAY-S', ?, '2026-06-05', 4000, 'bank_transfer', 'allocated', ?)
        """,
        (payment, lab_setup.CLIENT, NOW),
    )
    database.execute(
        """
        INSERT INTO payment_allocations (id, payment_id, invoice_id, amount_cents, created_at)
        VALUES (?, ?, ?, 4000, ?)
        """,
        (
            new_id("pay", clock=CLOCK, random_source=lambda _: b"settledalc"[:10]),
            payment,
            invoice_id,
            NOW,
        ),
    )
    assert expected_collections(database, at="2026-06-10", within_days=28) == []


def test_the_buckets_add_up_to_what_the_invoices_owe(database: Database) -> None:
    _invoice(database, suffix="7", due="2026-06-01", total=1_000)
    _invoice(database, suffix="8", due="2026-06-12", total=2_000)
    _invoice(database, suffix="9", due="2026-09-01", total=3_000)
    rows = expected_collections(database, at="2026-06-10", within_days=28)
    assert sum(row["expected_cents"] for row in rows) == 6_000
    assert [row["bucket"] for row in rows] == [
        "overdue",
        "2026-06-10..2026-06-16",
        "beyond",
    ]


def test_a_horizon_of_no_days_is_refused(database: Database) -> None:
    with pytest.raises(InputError, match="at least one day"):
        expected_collections(database, at="2026-06-10", within_days=0)
