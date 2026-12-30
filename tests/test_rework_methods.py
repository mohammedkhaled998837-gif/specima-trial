"""Rework by method: which method's tests went back on the worklist.

The rules worth testing are that a method with no requeues stays on the list at zero, that the share
is the method's own, and that a cancelled test is not counted as work that could be reworked.
"""

from __future__ import annotations

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.rework import rework_by_method

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _test(database: Database, *, suffix: str, status: str = "scheduled") -> str:
    sample = new_id("smp", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, received_at, sealed, status,
            created_at, updated_at
        ) VALUES (?, ?, ?, 'groundwater', '2026-10-01', '2026-10-01', 1, 'received', ?, ?)
        """,
        (sample, f"S-{suffix}", CLIENT, NOW, NOW),
    )
    test = new_id("tst", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, ?, '2026-10-02T09:00:00Z', '2026-10-09', 1000, 0)
        """,
        (test, sample, METHOD_ANALYTE, status),
    )
    return test


def _requeue(database: Database, test: str, at: str = "2026-10-05T09:00:00Z") -> None:
    database.execute(
        """
        INSERT INTO audit_entries (id, at, actor, action, entity_type, entity_id, before_json,
                                   after_json)
        VALUES (?, ?, 'nour', 'test.requeue', 'sample_test', ?, NULL,
                '{"reason": "instrument down"}')
        """,
        (new_id("aud", clock=CLOCK), at, test),
    )


def test_the_share_is_the_methods_own(database: Database) -> None:
    first = _test(database, suffix="a")
    _test(database, suffix="b")
    _requeue(database, first)
    rows = rework_by_method(database, since="2026-10-01", until="2026-10-31")
    assert [(row["tests"], row["reworked"], row["requeues"], row["rework_bp"]) for row in rows] == [
        (2, 1, 1, 5_000)
    ]


def test_a_method_with_no_requeue_stays_at_zero(database: Database) -> None:
    _test(database, suffix="c")
    rows = rework_by_method(database, since="2026-10-01", until="2026-10-31")
    assert [(row["reworked"], row["rework_bp"]) for row in rows] == [(0, 0)]


def test_a_cancelled_test_is_not_counted(database: Database) -> None:
    _test(database, suffix="d", status="cancelled")
    assert rework_by_method(database, since="2026-10-01", until="2026-10-31") == []
