"""The results whose dilution pushed the reporting limit above the permit limit."""

from __future__ import annotations

import pytest

from lab_setup import ANALYTE, CLIENT, METHOD_ANALYTE, START
from specima.clock import format_instant
from specima.store.db import Database
from specima.store.dilution_limit import dilution_limit

NOW = format_instant(START)


@pytest.fixture
def bench(database: Database) -> Database:
    database.execute(
        """
        INSERT INTO sites (id, code, client_id, name, matrix, created_at)
        VALUES ('sit-dl-1', 'SITE-DL', ?, 'Borehole 4', 'groundwater', ?)
        """,
        (CLIENT, NOW),
    )
    database.execute(
        """
        INSERT INTO permit_limits (id, site_id, analyte_id, comparison, upper_value, unit,
                                   effective_from, created_at)
        VALUES ('pl-dl-1', 'sit-dl-1', ?, 'max', '1.0', 'mg/l', '2026-01-01', ?)
        """,
        (ANALYTE, NOW),
    )
    database.execute(
        """
        INSERT INTO samples (id, code, client_id, site_id, matrix, collected_at, status, created_at,
                             updated_at)
        VALUES ('smp-dl-1', 'S-DL1', ?, 'sit-dl-1', 'groundwater', '2026-03-14T07:00:00Z',
                'released', ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                  price_cents, rush)
        VALUES ('tst-dl-1', 'smp-dl-1', ?, 'released', '2026-03-14T08:00:00Z',
                '2026-03-17T08:00:00Z', 3300, 0)
        """,
        (METHOD_ANALYTE,),
    )
    database.execute(
        """
        INSERT INTO results (id, sample_test_id, value, qualifier, dilution_factor, entered_at,
                             entered_by, status)
        VALUES ('res-dl-1', 'tst-dl-1', '0.4', 'none', 10, '2026-03-15T09:00:00Z', 'hala',
                'released')
        """
    )
    database.execute(
        "UPDATE method_analytes SET reporting_limit = '0.2', unit = 'mg/l' WHERE id = ?",
        (METHOD_ANALYTE,),
    )
    return database


def test_a_dilution_past_the_permit_limit_is_reported(bench: Database) -> None:
    rows = dilution_limit(bench, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    row = rows[0]
    assert row["sample"] == "S-DL1"
    assert row["dilution"] == 10
    assert row["diluted_limit"] == "2"
    assert row["permit_limit"] == "1.0"
    assert row["gap"] == "1"
    assert row["unit_matches"] is True


def test_a_dilution_that_stays_under_the_limit_is_not_reported(bench: Database) -> None:
    bench.execute("UPDATE results SET dilution_factor = 2")
    assert dilution_limit(bench, since="2026-03-01", until="2026-03-31") == []


def test_an_unreleased_result_is_not_the_laboratory_s_answer(bench: Database) -> None:
    bench.execute("UPDATE results SET status = 'verified'")
    assert dilution_limit(bench, since="2026-03-01", until="2026-03-31") == []


def test_a_sample_with_no_site_has_no_limit_to_clash_with(bench: Database) -> None:
    bench.execute("UPDATE samples SET site_id = NULL")
    assert dilution_limit(bench, since="2026-03-01", until="2026-03-31") == []
