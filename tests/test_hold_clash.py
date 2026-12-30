"""The tests whose hold time runs out before the day they are promised for."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, METHOD_ANALYTE
from specima.store.db import Database
from specima.store.hold_clash import hold_clash


@pytest.fixture
def bench(database: Database) -> Database:
    for suffix, code, due in (("1", "S-HC1", "2026-03-18T07:00:00Z"),):
        database.execute(
            """
            INSERT INTO samples (id, code, client_id, matrix, collected_at, status, created_at,
                                 updated_at)
            VALUES (?, ?, ?, 'groundwater', '2026-03-14T07:00:00Z', 'in_testing',
                    '2026-03-14T07:00:00Z', '2026-03-14T07:00:00Z')
            """,
            (f"smp-hc-{suffix}", code, CLIENT),
        )
        database.execute(
            """
            INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                      price_cents, rush)
            VALUES (?, ?, ?, 'ordered', '2026-03-14T08:00:00Z', ?, 3300, 0)
            """,
            (f"tst-hc-{suffix}", f"smp-hc-{suffix}", METHOD_ANALYTE, due),
        )
    return database


def test_a_due_date_past_the_hold_time_is_reported(bench: Database) -> None:
    rows = hold_clash(bench, at="2026-03-14")
    assert len(rows) == 1
    row = rows[0]
    assert row["sample"] == "S-HC1"
    assert row["hold_deadline"].startswith("2026-03-16")
    assert row["gap_hours"] == 48


def test_a_due_date_inside_the_hold_time_is_not_reported(bench: Database) -> None:
    bench.execute("UPDATE sample_tests SET due_at = '2026-03-16T06:00:00Z'")
    assert hold_clash(bench, at="2026-03-14") == []


def test_a_released_test_is_no_longer_a_clash(bench: Database) -> None:
    bench.execute("UPDATE sample_tests SET status = 'released'")
    assert hold_clash(bench, at="2026-03-14") == []


def test_a_test_ordered_after_the_moment_is_not_yet_open(bench: Database) -> None:
    assert hold_clash(bench, at="2026-03-13") == []


def test_the_widest_gap_comes_first(bench: Database) -> None:
    bench.execute(
        """
        INSERT INTO samples (id, code, client_id, matrix, collected_at, status, created_at,
                             updated_at)
        VALUES ('smp-hc-2', 'S-HC2', ?, 'soil', '2026-03-14T07:00:00Z', 'in_testing',
                '2026-03-14T07:00:00Z', '2026-03-14T07:00:00Z')
        """,
        (CLIENT,),
    )
    bench.execute(
        """
        INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                  price_cents, rush)
        VALUES ('tst-hc-2', 'smp-hc-2', ?, 'ordered', '2026-03-14T08:00:00Z',
                '2026-03-20T07:00:00Z', 3300, 1)
        """,
        (METHOD_ANALYTE,),
    )
    rows = hold_clash(bench, at="2026-03-14")
    assert [row["sample"] for row in rows] == ["S-HC2", "S-HC1"]
