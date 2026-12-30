"""What each person did in a window."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, METHOD, METHOD_ANALYTE, START
from specima.clock import format_instant
from specima.store.analyst_mix import analyst_mix
from specima.store.db import Database

NOW = format_instant(START)


@pytest.fixture
def bench(database: Database) -> Database:
    database.execute(
        """
        INSERT INTO samples (id, code, client_id, matrix, collected_at, status, created_at,
                             updated_at)
        VALUES ('smp-am-1', 'S-AM1', ?, 'groundwater', '2026-03-14T07:00:00Z', 'in_testing',
                ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                  price_cents, rush)
        VALUES ('tst-am-1', 'smp-am-1', ?, 'resulted', '2026-03-14T08:00:00Z',
                '2026-03-17T08:00:00Z', 3300, 0)
        """,
        (METHOD_ANALYTE,),
    )
    database.execute(
        """
        INSERT INTO custody_events (id, sample_id, at, actor, action, counterparty, note)
        VALUES ('cst-am-1', 'smp-am-1', '2026-03-14T08:30:00Z', 'nour', 'received', 'driver', NULL)
        """
    )
    database.execute(
        """
        INSERT INTO results (id, sample_test_id, value, qualifier, dilution_factor, entered_at,
                             entered_by, status, verified_at, verified_by)
        VALUES ('res-am-1', 'tst-am-1', '1.0', 'none', 1, '2026-03-15T08:00:00Z', 'hala',
                'verified', '2026-03-15T10:00:00Z', 'omar')
        """
    )
    database.execute(
        """
        INSERT INTO runs (id, code, method_id, analyst, status, created_at, updated_at)
        VALUES ('run-am-1', 'R-AM1', ?, 'hala', 'completed', ?, ?)
        """,
        (METHOD, NOW, NOW),
    )
    return database


def test_the_work_is_split_by_kind(bench: Database) -> None:
    rows = analyst_mix(bench, since="2026-03-01", until="2026-03-31")
    by_person = {row["analyst"]: row for row in rows}
    assert by_person["nour"]["custody"] == 1
    assert by_person["nour"]["total"] == 1
    assert by_person["hala"]["entered"] == 1
    assert by_person["hala"]["runs"] == 1
    assert by_person["hala"]["total"] == 2
    assert by_person["omar"]["verified"] == 1


def test_the_busiest_person_comes_first(bench: Database) -> None:
    rows = analyst_mix(bench, since="2026-03-01", until="2026-03-31")
    assert rows[0]["analyst"] == "hala"


def test_a_window_with_no_work_is_empty(bench: Database) -> None:
    assert analyst_mix(bench, since="2026-05-01", until="2026-05-31") == []
