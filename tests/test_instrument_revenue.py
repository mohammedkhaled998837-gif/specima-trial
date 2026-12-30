"""What each instrument earned: the tests it carried, the money, and the price of one test."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, METHOD, METHOD_ANALYTE, START
from specima.clock import format_instant
from specima.store.db import Database
from specima.store.instrument_revenue import instrument_revenue

NOW = format_instant(START)


def _instrument(database: Database, code: str, instrument_id: str) -> None:
    database.execute(
        """
        INSERT INTO instruments (id, code, name, status, created_at, updated_at)
        VALUES (?, ?, ?, 'active', ?, ?)
        """,
        (instrument_id, code, f"{code} bench", NOW, NOW),
    )


def _billed_test(database: Database, *, suffix: str, cents: int, on: str) -> None:
    sample = f"smp-ir-{suffix}"
    test = f"tst-ir-{suffix}"
    invoice = f"inv-ir-{suffix}"
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, ?, ?, 'groundwater', '2026-02-01T08:00:00Z', 'released', ?, ?)
        """,
        (sample, f"S-IR{suffix}", CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, 'released', '2026-02-01T08:00:00Z', '2026-02-10T08:00:00Z', ?, 0)
        """,
        (test, sample, METHOD_ANALYTE, cents),
    )
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-02-01', '2026-02-28', 'issued', ?, '2026-03-22', ?, 0, 0, ?, 0,
                  ?, ?)
        """,
        (invoice, f"INV-IR{suffix}", CLIENT, on, cents, cents, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO invoice_lines (
            id, invoice_id, position, kind, description, sample_test_id, quantity,
            unit_price_cents, amount_cents
        ) VALUES (?, ?, 1, 'test', 'Nitrate', ?, 1, ?, ?)
        """,
        (f"inl-ir-{suffix}", invoice, test, cents, cents),
    )


@pytest.fixture
def bench(database: Database) -> Database:
    _instrument(database, "IC-1", "ins-ir-1")
    database.execute("UPDATE methods SET instrument_id = 'ins-ir-1' WHERE id = ?", (METHOD,))
    _billed_test(database, suffix="1", cents=2500, on="2026-02-20")
    _billed_test(database, suffix="2", cents=3500, on="2026-02-21")
    return database


def test_the_year_adds_up_per_instrument(bench: Database) -> None:
    rows = instrument_revenue(bench, since="2026-01-01", until="2026-12-31")
    assert len(rows) == 1
    assert rows[0]["instrument"] == "IC-1"
    assert rows[0]["year"] == "2026"
    assert rows[0]["tests"] == 2
    assert rows[0]["billed_cents"] == 6000
    assert rows[0]["per_test_cents"] == 3000


def test_a_line_without_a_test_is_not_an_instrument_earning(bench: Database) -> None:
    bench.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES ('inv-ir-3', 'INV-IR3', ?, '2026-02-01', '2026-02-28', 'issued', '2026-02-22',
                  '2026-03-22', 900, 0, 0, 900, 0, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    bench.execute(
        """
        INSERT INTO invoice_lines (
            id, invoice_id, position, kind, description, sample_test_id, quantity,
            unit_price_cents, amount_cents
        ) VALUES ('inl-ir-3', 'inv-ir-3', 1, 'surcharge', 'Callout', NULL, 1, 900, 900)
        """
    )
    rows = instrument_revenue(bench, since="2026-01-01", until="2026-12-31")
    assert rows[0]["billed_cents"] == 6000


def test_a_window_without_invoicing_has_no_rows(bench: Database) -> None:
    assert instrument_revenue(bench, since="2026-05-01", until="2026-05-31") == []
