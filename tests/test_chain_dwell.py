"""Where a sample's days go between the bench and the desk."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, METHOD_ANALYTE
from specima.store.chain_dwell import chain_dwell
from specima.store.db import Database


@pytest.fixture
def bench(database: Database) -> Database:
    database.execute(
        """
        INSERT INTO samples (id, code, client_id, matrix, collected_at, received_at, status,
                             created_at, updated_at)
        VALUES ('smp-cd-1', 'S-CD1', ?, 'soil', '2026-03-01T07:00:00Z', '2026-03-02T09:00:00Z',
                'released', '2026-03-02T09:00:00Z', '2026-03-09T09:00:00Z')
        """,
        (CLIENT,),
    )
    database.execute(
        """
        INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                  price_cents, rush)
        VALUES ('tst-cd-1', 'smp-cd-1', ?, 'released', '2026-03-02T09:00:00Z',
                '2026-03-07T09:00:00Z', 3300, 0)
        """,
        (METHOD_ANALYTE,),
    )
    database.execute(
        """
        INSERT INTO results (id, sample_test_id, value, qualifier, dilution_factor, entered_at,
                             entered_by, status, verified_at, verified_by)
        VALUES ('res-cd-1', 'tst-cd-1', '1.0', 'none', 1, '2026-03-05T10:00:00Z', 'hala',
                'released', '2026-03-07T10:00:00Z', 'omar')
        """
    )
    return database


def test_the_two_stretches_are_reported_apart(bench: Database) -> None:
    rows = chain_dwell(bench, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    row = rows[0]
    assert row["client"] == "NW-1"
    assert row["samples"] == 1
    assert row["bench_days"] == 3.0
    assert row["check_days"] == 2.0
    assert row["worst_days"] == 5


def test_a_sample_waiting_for_a_check_is_counted(bench: Database) -> None:
    bench.execute(
        """
        INSERT INTO samples (id, code, client_id, matrix, collected_at, received_at, status,
                             created_at, updated_at)
        VALUES ('smp-cd-2', 'S-CD2', ?, 'soil', '2026-03-10T07:00:00Z', '2026-03-11T09:00:00Z',
                'resulted', '2026-03-11T09:00:00Z', '2026-03-12T09:00:00Z')
        """,
        (CLIENT,),
    )
    bench.execute(
        """
        INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                  price_cents, rush)
        VALUES ('tst-cd-2', 'smp-cd-2', ?, 'resulted', '2026-03-11T09:00:00Z',
                '2026-03-16T09:00:00Z', 3300, 0)
        """,
        (METHOD_ANALYTE,),
    )
    bench.execute(
        """
        INSERT INTO results (id, sample_test_id, value, qualifier, dilution_factor, entered_at,
                             entered_by, status, verified_at, verified_by)
        VALUES ('res-cd-2', 'tst-cd-2', '2.0', 'none', 1, '2026-03-13T10:00:00Z', 'hala',
                'draft', NULL, NULL)
        """
    )
    row = chain_dwell(bench, since="2026-03-01", until="2026-03-31")[0]
    assert row["samples"] == 2
    assert row["unchecked"] == 1
    assert row["bench_days"] == 2.5


def test_a_sample_never_booked_in_is_left_out(bench: Database) -> None:
    bench.execute(
        """
        INSERT INTO samples (id, code, client_id, matrix, collected_at, status, created_at,
                             updated_at)
        VALUES ('smp-cd-3', 'S-CD3', ?, 'soil', '2026-03-20T07:00:00Z', 'registered',
                '2026-03-20T07:00:00Z', '2026-03-20T07:00:00Z')
        """,
        (CLIENT,),
    )
    rows = chain_dwell(bench, since="2026-03-01", until="2026-03-31")
    assert rows[0]["samples"] == 1
