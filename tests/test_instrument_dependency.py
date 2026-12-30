"""What stops if one instrument stops."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, METHOD, METHOD_ANALYTE, START
from specima.clock import format_instant
from specima.store.db import Database
from specima.store.instrument_dependency import instrument_dependency

NOW = format_instant(START)


@pytest.fixture
def bench(database: Database) -> Database:
    database.execute(
        """
        INSERT INTO instruments (id, code, name, status, created_at, updated_at)
        VALUES ('ins-dep-1', 'IC-5', 'Ion chromatograph', 'active', ?, ?)
        """,
        (NOW, NOW),
    )
    database.execute("UPDATE methods SET instrument_id = 'ins-dep-1' WHERE id = ?", (METHOD,))
    database.execute(
        """
        INSERT INTO samples (id, code, client_id, matrix, collected_at, status, created_at,
                             updated_at)
        VALUES ('smp-dep-1', 'S-DEP1', ?, 'groundwater', '2026-03-14T07:00:00Z', 'in_testing',
                ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                  price_cents, rush)
        VALUES ('tst-dep-1', 'smp-dep-1', ?, 'ordered', '2026-03-14T08:00:00Z',
                '2026-03-18T08:00:00Z', 3300, 0)
        """,
        (METHOD_ANALYTE,),
    )
    return database


def test_the_methods_and_the_promised_work_are_counted(bench: Database) -> None:
    rows = instrument_dependency(bench, at="2026-03-14")
    assert len(rows) == 1
    row = rows[0]
    assert row["instrument"] == "IC-5"
    assert row["methods"] == 1
    assert row["tests_due"] == 1
    assert row["clients"] == 1


def test_a_test_due_outside_the_horizon_is_not_counted(bench: Database) -> None:
    rows = instrument_dependency(bench, at="2026-03-14", days=2)
    assert rows[0]["tests_due"] == 0


def test_a_released_test_is_no_longer_promised(bench: Database) -> None:
    bench.execute("UPDATE sample_tests SET status = 'released'")
    assert instrument_dependency(bench, at="2026-03-14")[0]["tests_due"] == 0


def test_an_instrument_with_no_method_still_reads(bench: Database) -> None:
    bench.execute(
        """
        INSERT INTO instruments (id, code, name, status, created_at, updated_at)
        VALUES ('ins-dep-2', 'SP-9', 'Spectrophotometer', 'retired', ?, ?)
        """,
        (NOW, NOW),
    )
    rows = instrument_dependency(bench, at="2026-03-14")
    spare = next(row for row in rows if row["instrument"] == "SP-9")
    assert spare["methods"] == 0
    assert spare["tests_due"] == 0
