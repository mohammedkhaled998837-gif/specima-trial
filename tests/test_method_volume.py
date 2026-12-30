"""Method volume: how much work each method was, month by month.

The rules worth testing are that a cancelled test is not work, that a month is the month of the
order, and that the list price is what the test was priced at when it was ordered.
"""

from __future__ import annotations

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.method_volume import method_volume

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _test(database: Database, *, suffix: str, ordered_at: str, status: str = "ordered") -> None:
    sample = new_id("smp", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, received_at, sealed, status,
            created_at, updated_at
        ) VALUES (?, ?, ?, 'soil', '2026-09-01', '2026-09-01', 1, 'in_testing', ?, ?)
        """,
        (sample, f"S-{suffix}", CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, ?, ?, '2026-10-01', 1200, 0)
        """,
        (
            new_id("tst", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            sample,
            METHOD_ANALYTE,
            status,
            ordered_at,
        ),
    )


def test_a_month_counts_the_tests_and_their_list_price(database: Database) -> None:
    _test(database, suffix="a", ordered_at="2026-09-02T09:00:00Z")
    _test(database, suffix="b", ordered_at="2026-09-03T09:00:00Z")
    rows = method_volume(database, since="2026-09-01", until="2026-09-30")
    assert [(row["month"], row["tests"], row["list_cents"]) for row in rows] == [
        ("2026-09", 2, 2_400)
    ]


def test_a_cancelled_test_is_not_work(database: Database) -> None:
    _test(database, suffix="c", ordered_at="2026-09-02T09:00:00Z", status="cancelled")
    assert method_volume(database, since="2026-09-01", until="2026-09-30") == []


def test_a_month_without_tests_is_not_listed(database: Database) -> None:
    _test(database, suffix="d", ordered_at="2026-09-02T09:00:00Z")
    assert method_volume(database, since="2026-10-01", until="2026-10-31") == []
