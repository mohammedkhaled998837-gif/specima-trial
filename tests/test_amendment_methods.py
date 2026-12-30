"""Amendment by method: which method keeps needing the correction.

The rules worth testing are that a method with no amendments stays on the list at zero, that the
share is the method's own rate rather than the window's, and that a window with no results is empty.
"""

from __future__ import annotations

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.amendments import amendment_methods
from specima.store.db import Database

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _result(database: Database, *, suffix: str, status: str) -> None:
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
        INSERT INTO results (id, sample_test_id, value, qualifier, entered_at, entered_by, status)
        VALUES (?, ?, '1.2', 'none', '2026-10-02T09:00:00Z', 'nour', ?)
        """,
        (
            new_id("res", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            test,
            status,
        ),
    )


def test_the_method_carries_its_own_rate(database: Database) -> None:
    _result(database, suffix="a", status="released")
    _result(database, suffix="b", status="amended")
    rows = amendment_methods(database, since="2026-10-01", until="2026-10-31")
    assert [(row["results"], row["amended"], row["amendment_bp"]) for row in rows] == [
        (2, 1, 5_000)
    ]


def test_a_method_with_no_amendment_stays_at_zero(database: Database) -> None:
    _result(database, suffix="c", status="released")
    rows = amendment_methods(database, since="2026-10-01", until="2026-10-31")
    assert [(row["amended"], row["amendment_bp"]) for row in rows] == [(0, 0)]


def test_a_window_with_no_results_is_empty(database: Database) -> None:
    assert amendment_methods(database, since="2026-11-01", until="2026-11-30") == []
