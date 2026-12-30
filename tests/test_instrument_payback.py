"""Whether each instrument pays for itself: the money in, the money out, and the difference."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, METHOD, METHOD_ANALYTE, START
from specima.clock import format_instant
from specima.store.db import Database
from specima.store.instrument_payback import instrument_payback

NOW = format_instant(START)


@pytest.fixture
def bench(database: Database) -> Database:
    database.execute(
        """
        INSERT INTO instruments (id, code, name, status, created_at, updated_at)
        VALUES ('ins-pb-1', 'IC-9', 'Ion chromatograph', 'active', ?, ?)
        """,
        (NOW, NOW),
    )
    database.execute("UPDATE methods SET instrument_id = 'ins-pb-1' WHERE id = ?", (METHOD,))
    database.execute(
        """
        INSERT INTO instrument_maintenance (id, instrument_id, started_on, reason, cost_cents,
                                           vendor, created_at)
        VALUES ('mnt-pb-1', 'ins-pb-1', '2026-03-02', 'service', 4000, 'Agilent', ?)
        """,
        (NOW,),
    )
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES ('smp-pb-1', 'S-PB1', ?, 'groundwater', '2026-03-02T07:00:00Z', 'released', ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES ('tst-pb-1', 'smp-pb-1', ?, 'released', '2026-03-02T07:00:00Z',
                  '2026-03-04T07:00:00Z', 10000, 0)
        """,
        (METHOD_ANALYTE,),
    )
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES ('inv-pb-1', 'INV-PB1', ?, '2026-03-01', '2026-03-31', 'issued', '2026-03-20',
                  '2026-04-19', 10000, 0, 0, 10000, 0, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO invoice_lines (
            id, invoice_id, position, kind, description, sample_test_id, quantity,
            unit_price_cents, amount_cents
        ) VALUES ('inl-pb-1', 'inv-pb-1', 1, 'test', 'Nitrate', 'tst-pb-1', 1, 10000, 10000)
        """
    )
    return database


def test_the_machine_earns_more_than_it_cost(bench: Database) -> None:
    rows = instrument_payback(bench, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    assert rows[0]["instrument"] == "IC-9"
    assert rows[0]["earned_cents"] == 10000
    assert rows[0]["cost_cents"] == 4000
    assert rows[0]["net_cents"] == 6000
    assert rows[0]["cover_percent"] == 250


def test_a_machine_that_earned_nothing_shows_a_zero_percentage(bench: Database) -> None:
    bench.execute("UPDATE invoices SET status = 'void' WHERE id = 'inv-pb-1'")
    rows = instrument_payback(bench, since="2026-03-01", until="2026-03-31")
    assert rows[0]["earned_cents"] == 0
    assert rows[0]["cover_percent"] == 0
    assert rows[0]["net_cents"] == -4000


def test_a_machine_with_no_cost_has_no_percentage(bench: Database) -> None:
    bench.execute("UPDATE instrument_maintenance SET cost_cents = 0")
    rows = instrument_payback(bench, since="2026-03-01", until="2026-03-31")
    assert "cover_percent" not in rows[0]
    assert rows[0]["net_cents"] == 10000


def test_a_window_without_work_still_names_the_machine(bench: Database) -> None:
    rows = instrument_payback(bench, since="2026-06-01", until="2026-06-30")
    assert len(rows) == 1
    assert rows[0]["earned_cents"] == 0
    assert rows[0]["cost_cents"] == 0
