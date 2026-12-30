"""What an average test costs each client, year by year, and how much that moved."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import format_instant
from specima.store.db import Database
from specima.store.price_index import price_index

NOW = format_instant(START)


def _sample_with_test(database: Database, *, suffix: str, cents: int, collected: str) -> None:
    sample = f"smp-pi-{suffix}"
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, ?, ?, 'groundwater', ?, 'in_testing', ?, ?)
        """,
        (sample, f"S-PI{suffix}", CLIENT, collected, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, 'ordered', ?, ?, ?, 0)
        """,
        (f"tst-pi-{suffix}", sample, METHOD_ANALYTE, collected, collected, cents),
    )


@pytest.fixture
def bench(database: Database) -> Database:
    _sample_with_test(database, suffix="1", cents=2000, collected="2025-05-10T08:00:00Z")
    _sample_with_test(database, suffix="2", cents=2500, collected="2026-05-10T08:00:00Z")
    return database


def test_the_year_over_year_change_is_in_basis_points(bench: Database) -> None:
    rows = price_index(bench, since="2025-01-01", until="2026-12-31")
    assert len(rows) == 2
    first, second = rows
    assert (first["year"], first["per_test_cents"]) == ("2025", 2000)
    assert "change_bp" not in first
    assert (second["year"], second["per_test_cents"]) == ("2026", 2500)
    assert second["previous_year"] == "2025"
    assert second["change_bp"] == 2500


def test_a_price_that_fell_reads_as_a_negative_change(bench: Database) -> None:
    bench.execute("UPDATE sample_tests SET price_cents = 1500 WHERE id = 'tst-pi-2'")
    rows = price_index(bench, since="2025-01-01", until="2026-12-31")
    assert rows[1]["change_bp"] == -2500


def test_a_client_read_in_one_year_has_no_change(bench: Database) -> None:
    rows = price_index(bench, since="2026-01-01", until="2026-12-31")
    assert len(rows) == 1
    assert "change_bp" not in rows[0]


def test_the_window_can_be_read_for_one_client(bench: Database) -> None:
    rows = price_index(bench, since="2025-01-01", until="2026-12-31", client_code="NW-1")
    assert len(rows) == 2
