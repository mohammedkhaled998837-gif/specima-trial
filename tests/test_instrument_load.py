"""Instrument load: which machine carried the month.

The rules worth testing are that a cancelled test is not load, that a method with no instrument is
kept as its own row, and that the shares of a month add to ten thousand basis points.
"""

from __future__ import annotations

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.capacity import instrument_load
from specima.store.db import Database

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _test(database: Database, *, suffix: str, ordered: str, status: str = "ordered") -> None:
    sample = new_id("smp", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, received_at, sealed, status,
            created_at, updated_at
        ) VALUES (?, ?, ?, 'soil', '2026-10-01', '2026-10-01', 1, 'received', ?, ?)
        """,
        (sample, f"S-{suffix}", CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, ?, ?, '2026-10-08', 1000, 0)
        """,
        (
            new_id("tst", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            sample,
            METHOD_ANALYTE,
            status,
            ordered,
        ),
    )


def test_the_month_is_split_over_the_instruments(database: Database) -> None:
    _test(database, suffix="a", ordered="2026-10-02T09:00:00Z")
    _test(database, suffix="b", ordered="2026-10-03T09:00:00Z")
    _test(database, suffix="c", ordered="2026-10-04T09:00:00Z", status="cancelled")
    rows = instrument_load(database, since="2026-10-01", until="2026-10-31")
    assert sum(row["tests"] for row in rows) == 2
    assert sum(row["share_bp"] for row in rows) == 10_000
    assert {row["month"] for row in rows} == {"2026-10"}


def test_a_method_with_no_instrument_keeps_its_own_row(database: Database) -> None:
    _test(database, suffix="d", ordered="2026-10-02T09:00:00Z")
    rows = instrument_load(database, since="2026-10-01", until="2026-10-31")
    assert [(row["instrument"], row["name"]) for row in rows] == [("none", "unassigned")]


def test_a_window_with_no_work_is_empty(database: Database) -> None:
    assert instrument_load(database, since="2026-11-01", until="2026-11-30") == []
