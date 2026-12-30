"""Bench capacity: tests ordered per working day.

The rules worth testing are that Saturdays are not working days, that a cancelled test is not
work, and that a test is counted on the day it was ordered.
"""

from __future__ import annotations

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.capacity import bench_capacity
from specima.store.db import Database

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _test(database: Database, *, suffix: str, ordered_at: str, status: str = "ordered") -> None:
    sample = new_id("smp", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, received_at, sealed, status,
            created_at, updated_at
        ) VALUES (?, ?, ?, 'soil', '2026-07-01', '2026-07-01', 1, 'in_testing', ?, ?)
        """,
        (sample, f"S-{suffix}", CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, ?, ?, '2026-08-01', 1000, 0)
        """,
        (
            new_id("tst", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            sample,
            METHOD_ANALYTE,
            status,
            ordered_at,
        ),
    )


def test_the_working_days_of_a_month_leave_out_saturdays(database: Database) -> None:
    rows = bench_capacity(database, since="2026-07-01", until="2026-07-07")
    assert rows == []
    _test(database, suffix="a", ordered_at="2026-07-01T09:00:00Z")
    rows = bench_capacity(database, since="2026-07-01", until="2026-07-07")
    assert [(row["month"], row["working_days"]) for row in rows] == [("2026-07", 6)]


def test_a_test_is_counted_on_the_day_it_was_ordered(database: Database) -> None:
    _test(database, suffix="b", ordered_at="2026-07-01T09:00:00Z")
    _test(database, suffix="c", ordered_at="2026-07-02T09:00:00Z")
    rows = bench_capacity(database, since="2026-07-01", until="2026-07-31")
    assert [(row["tests"], row["busy_days"]) for row in rows] == [(2, 2)]


def test_a_cancelled_test_is_not_work(database: Database) -> None:
    _test(database, suffix="d", ordered_at="2026-07-01T09:00:00Z", status="cancelled")
    assert bench_capacity(database, since="2026-07-01", until="2026-07-31") == []


def test_the_rate_is_tests_per_working_day(database: Database) -> None:
    for index in range(4):
        _test(database, suffix=f"e{index}", ordered_at="2026-07-01T09:00:00Z")
    rows = bench_capacity(database, since="2026-07-01", until="2026-07-07")
    assert [(row["tests"], row["working_days"], row["tests_per_day"]) for row in rows] == [
        (4, 6, 0)
    ]
