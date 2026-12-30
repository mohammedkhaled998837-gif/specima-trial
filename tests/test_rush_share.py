"""Rush share: how much of a client's work jumps the queue.

The rules worth testing are that a cancelled test is not counted, that the count share and the
value share are different numbers when the rush line is the expensive one, and that a client with
no rush work still appears with a zero rather than disappearing.
"""

from __future__ import annotations

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.rush import rush_share

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _test(
    database: Database, *, suffix: str, price: int, rush: bool, status: str = "ordered"
) -> None:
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
        ) VALUES (?, ?, ?, ?, '2026-10-02T09:00:00Z', '2026-10-09', ?, ?)
        """,
        (
            new_id("tst", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            sample,
            METHOD_ANALYTE,
            status,
            price,
            1 if rush else 0,
        ),
    )


def test_the_count_and_the_value_shares_differ(database: Database) -> None:
    _test(database, suffix="a", price=1000, rush=False)
    _test(database, suffix="b", price=3000, rush=True)
    rows = rush_share(database, since="2026-10-01", until="2026-10-31")
    assert len(rows) == 1
    assert (rows[0]["tests"], rows[0]["rush_tests"]) == (2, 1)
    assert (rows[0]["rush_bp"], rows[0]["rush_value_bp"]) == (5_000, 7_500)


def test_a_cancelled_test_is_not_counted(database: Database) -> None:
    _test(database, suffix="c", price=1000, rush=True, status="cancelled")
    assert rush_share(database, since="2026-10-01", until="2026-10-31") == []


def test_a_client_with_no_rush_work_still_appears(database: Database) -> None:
    _test(database, suffix="d", price=2000, rush=False)
    rows = rush_share(database, since="2026-10-01", until="2026-10-31")
    assert [(row["rush_tests"], row["rush_bp"], row["rush_value_bp"]) for row in rows] == [
        (0, 0, 0)
    ]
