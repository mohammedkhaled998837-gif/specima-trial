"""What an hour of each method's bench time earns: the minutes and the money, divided."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import format_instant
from specima.store.bench_value import bench_value
from specima.store.db import Database

NOW = format_instant(START)


def _billed_and_released(
    database: Database, *, suffix: str, cents: int, ordered: str, verified: str
) -> None:
    sample = f"smp-bv-{suffix}"
    test = f"tst-bv-{suffix}"
    invoice = f"inv-bv-{suffix}"
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, ?, ?, 'groundwater', '2026-03-01T07:00:00Z', 'released', ?, ?)
        """,
        (sample, f"S-BV{suffix}", CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, 'released', ?, ?, ?, 0)
        """,
        (test, sample, METHOD_ANALYTE, ordered, ordered, cents),
    )
    database.execute(
        """
        INSERT INTO results (
            id, sample_test_id, value, qualifier, entered_at, entered_by, status, verified_at,
            verified_by
        ) VALUES (?, ?, '7.4', 'none', ?, 'hala', 'released', ?, 'nour')
        """,
        (f"res-bv-{suffix}", test, ordered, verified),
    )
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-03-01', '2026-03-31', 'issued', '2026-03-20', '2026-04-19', ?, 0,
                  0, ?, 0, ?, ?)
        """,
        (invoice, f"INV-BV{suffix}", CLIENT, cents, cents, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO invoice_lines (
            id, invoice_id, position, kind, description, sample_test_id, quantity,
            unit_price_cents, amount_cents
        ) VALUES (?, ?, 1, 'test', 'Nitrate', ?, 1, ?, ?)
        """,
        (f"inl-bv-{suffix}", invoice, test, cents, cents),
    )


@pytest.fixture
def bench(database: Database) -> Database:
    _billed_and_released(
        database,
        suffix="1",
        cents=5000,
        ordered="2026-03-02T07:00:00Z",
        verified="2026-03-02T08:00:00Z",
    )
    _billed_and_released(
        database,
        suffix="2",
        cents=5000,
        ordered="2026-03-03T07:00:00Z",
        verified="2026-03-03T08:00:00Z",
    )
    return database


def test_the_hour_is_the_money_over_the_minutes(bench: Database) -> None:
    rows = bench_value(bench, since="2026-03-01T00:00:00Z", until="2026-03-31T23:59:59Z")
    assert len(rows) == 1
    assert rows[0]["method"] == "IC-NO3"
    assert rows[0]["released"] == 2
    assert rows[0]["mean_minutes"] == 60
    assert rows[0]["billed_cents"] == 10000
    assert rows[0]["per_hour_cents"] == 5000


def test_a_method_with_no_released_work_has_no_hourly_figure(bench: Database) -> None:
    bench.execute("UPDATE results SET status = 'verified', verified_at = NULL")
    rows = bench_value(bench, since="2026-03-01T00:00:00Z", until="2026-03-31T23:59:59Z")
    assert rows[0]["released"] == 0
    assert "per_hour_cents" not in rows[0]


def test_a_window_without_billing_has_no_rows(bench: Database) -> None:
    assert bench_value(bench, since="2026-05-01T00:00:00Z", until="2026-05-31T23:59:59Z") == []
