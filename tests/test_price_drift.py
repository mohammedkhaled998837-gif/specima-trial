"""What one test on each method was billed at, quarter by quarter."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import format_instant
from specima.store.db import Database
from specima.store.price_drift import price_drift

NOW = format_instant(START)


@pytest.fixture
def billed(database: Database) -> Database:
    database.execute(
        """
        INSERT INTO samples (id, code, client_id, matrix, collected_at, status, created_at,
                             updated_at)
        VALUES ('smp-pd-1', 'S-PD1', ?, 'groundwater', '2026-03-14T07:00:00Z', 'released', ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                  price_cents, rush)
        VALUES ('tst-pd-1', 'smp-pd-1', ?, 'released', '2026-03-14T08:00:00Z',
                '2026-03-17T08:00:00Z', 3300, 0)
        """,
        (METHOD_ANALYTE,),
    )
    database.execute(
        """
        INSERT INTO invoices (id, number, client_id, period_start, period_end, status, issue_date,
                              due_date, net_cents, tax_rate_bp, tax_cents, total_cents,
                              paid_cents, created_at, updated_at)
        VALUES ('inv-pd-1', 'INV-PD-1', ?, '2026-01-01', '2026-03-31', 'issued', '2026-03-20',
                '2026-04-19', 6600, 0, 0, 6600, 0, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO invoice_lines (id, invoice_id, position, kind, description, sample_test_id,
                                  quantity, unit_price_cents, amount_cents)
        VALUES ('inl-pd-1', 'inv-pd-1', 1, 'test', 'S-PD1 nitrate', 'tst-pd-1', 2, 3300, 6600)
        """
    )
    database.execute(
        """
        INSERT INTO invoice_lines (id, invoice_id, position, kind, description, sample_test_id,
                                  quantity, unit_price_cents, amount_cents)
        VALUES ('inl-pd-2', 'inv-pd-1', 2, 'rush', 'rush premium', 'tst-pd-1', 1, 1000, 1000)
        """
    )
    return database


def test_the_quarter_carries_the_average_price_of_a_test(billed: Database) -> None:
    rows = price_drift(billed, since="2026-01-01", until="2026-12-31")
    assert len(rows) == 1
    row = rows[0]
    assert row["method"] == "IC-NO3"
    assert row["quarter"] == "2026-Q1"
    assert row["tests"] == 2
    assert row["billed_cents"] == 6600
    assert row["per_test_cents"] == 3300


def test_a_voided_invoice_is_not_a_price(billed: Database) -> None:
    billed.execute("UPDATE invoices SET status = 'void'")
    assert price_drift(billed, since="2026-01-01", until="2026-12-31") == []


def test_a_window_with_no_billing_is_empty(billed: Database) -> None:
    assert price_drift(billed, since="2026-05-01", until="2026-06-30") == []
