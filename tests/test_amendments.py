"""Result amendments: how much of a month's work had to be corrected.

The rules worth testing are that a result is counted in the month it was entered, that an amended
result is counted once, and that a month with no amendments says zero rather than disappearing.
"""

from __future__ import annotations

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.amendments import result_amendments
from specima.store.db import Database

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _result(database: Database, *, suffix: str, entered: str, status: str = "released") -> None:
    sample = new_id("smp", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, received_at, sealed, status,
            created_at, updated_at
        ) VALUES (?, ?, ?, 'soil', '2026-10-01', '2026-10-01', 1, 'released', ?, ?)
        """,
        (sample, f"S-{suffix}", CLIENT, NOW, NOW),
    )
    test = new_id("tst", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, 'released', '2026-10-01', '2026-10-08', 1000, 0)
        """,
        (test, sample, METHOD_ANALYTE),
    )
    database.execute(
        """
        INSERT INTO results (
            id, sample_test_id, value, qualifier, entered_at, entered_by, status
        ) VALUES (?, ?, '1.2', 'none', ?, 'nour', ?)
        """,
        (
            new_id("res", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            test,
            entered,
            status,
        ),
    )


def test_a_month_counts_results_and_amendments(database: Database) -> None:
    _result(database, suffix="a", entered="2026-10-02T09:00:00Z")
    _result(database, suffix="b", entered="2026-10-03T09:00:00Z", status="amended")
    _result(database, suffix="c", entered="2026-10-04T09:00:00Z")
    _result(database, suffix="d", entered="2026-10-05T09:00:00Z")
    rows = result_amendments(database, since="2026-10-01", until="2026-10-31")
    assert [
        (row["month"], row["results"], row["amended"], row["amendment_bp"]) for row in rows
    ] == [("2026-10", 4, 1, 2_500)]


def test_a_month_with_no_amendments_says_zero(database: Database) -> None:
    _result(database, suffix="e", entered="2026-10-02T09:00:00Z")
    rows = result_amendments(database, since="2026-10-01", until="2026-10-31")
    assert [(row["amended"], row["amendment_bp"]) for row in rows] == [(0, 0)]


def test_a_result_outside_the_window_is_not_counted(database: Database) -> None:
    _result(database, suffix="f", entered="2026-09-30T09:00:00Z")
    assert result_amendments(database, since="2026-10-01", until="2026-10-31") == []
