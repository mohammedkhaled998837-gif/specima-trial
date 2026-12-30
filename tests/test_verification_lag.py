"""Who enters results, and how long they wait for a second pair of eyes."""

from __future__ import annotations

import pytest

from lab_setup import METHOD_ANALYTE
from specima.store.db import Database
from specima.store.verification_lag import verification_lag


@pytest.fixture
def bench(database: Database) -> Database:
    for suffix in ("1", "2", "3", "4"):
        database.execute(
            """
            INSERT INTO samples (id, code, client_id, matrix, collected_at, status, created_at,
                                 updated_at)
            SELECT ?, ?, id, 'groundwater', '2026-03-14T07:00:00Z', 'in_testing',
                   '2026-03-14T07:00:00Z', '2026-03-14T07:00:00Z'
            FROM clients LIMIT 1
            """,
            (f"smp-vl-{suffix}", f"S-VL{suffix}"),
        )
        database.execute(
            """
            INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                      price_cents, rush)
            VALUES (?, ?, ?, 'resulted', '2026-03-14T08:00:00Z', '2026-03-17T08:00:00Z', 3300, 0)
            """,
            (f"tst-vl-{suffix}", f"smp-vl-{suffix}", METHOD_ANALYTE),
        )
    database.execute(
        """
        INSERT INTO results (id, sample_test_id, value, qualifier, dilution_factor, entered_at,
                             entered_by, status, verified_at, verified_by)
        VALUES ('res-vl-1', 'tst-vl-1', '1.0', 'none', 1, '2026-03-15T08:00:00Z', 'hala',
                'verified', '2026-03-15T14:00:00Z', 'omar')
        """
    )
    database.execute(
        """
        INSERT INTO results (id, sample_test_id, value, qualifier, dilution_factor, entered_at,
                             entered_by, status)
        VALUES ('res-vl-2', 'tst-vl-2', '2.0', 'none', 1, '2026-03-16T08:00:00Z', 'hala',
                'draft')
        """
    )
    database.execute(
        """
        INSERT INTO results (id, sample_test_id, value, qualifier, dilution_factor, entered_at,
                             entered_by, status)
        VALUES ('res-vl-3', 'tst-vl-3', '3.0', 'none', 1, '2026-03-16T09:00:00Z', 'omar',
                'draft')
        """
    )
    return database


def test_the_queue_is_named_and_counted(bench: Database) -> None:
    rows = verification_lag(bench, since="2026-03-01", until="2026-03-31")
    by_analyst = {row["analyst"]: row for row in rows}
    assert by_analyst["hala"]["entered"] == 2
    assert by_analyst["hala"]["verified"] == 1
    assert by_analyst["hala"]["waiting"] == 1
    assert by_analyst["omar"]["waiting"] == 1


def test_the_hours_a_check_took_are_averaged_over_the_checked_ones(bench: Database) -> None:
    rows = verification_lag(bench, since="2026-03-01", until="2026-03-31")
    hala = next(row for row in rows if row["analyst"] == "hala")
    assert hala["average_hours"] == 6.0


def test_the_oldest_waiting_result_carries_its_age(bench: Database) -> None:
    rows = verification_lag(bench, since="2026-03-01", until="2026-03-31")
    hala = next(row for row in rows if row["analyst"] == "hala")
    assert hala["oldest_pending_days"] == 15


def test_the_person_with_the_longest_queue_comes_first(bench: Database) -> None:
    bench.execute(
        """
        INSERT INTO results (id, sample_test_id, value, qualifier, dilution_factor, entered_at,
                             entered_by, status)
        VALUES ('res-vl-4', 'tst-vl-4', '4.0', 'none', 1, '2026-03-17T09:00:00Z', 'omar',
                'draft')
        """
    )
    rows = verification_lag(bench, since="2026-03-01", until="2026-03-31")
    assert rows[0]["analyst"] == "omar"
