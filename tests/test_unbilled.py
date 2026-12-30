"""Unbilled work: finished tests that no invoice has claimed.

The rules worth testing are that a test on an invoice line is not listed, that work due after the
report day is not listed, and that the value is the sum of the released tests' own prices.
"""

from __future__ import annotations

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.unbilled import unbilled_work

NOW = format_instant(START)
CLOCK = FixedClock(START)
AT = "2026-10-31"


def _test(
    database: Database, *, suffix: str, due: str, price: int, status: str = "released"
) -> str:
    sample = new_id("smp", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, received_at, sealed, status,
            created_at, updated_at
        ) VALUES (?, ?, ?, 'groundwater', '2026-10-01', '2026-10-01', 1, 'released', ?, ?)
        """,
        (sample, f"S-{suffix}", CLIENT, NOW, NOW),
    )
    test = new_id("tst", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, ?, '2026-10-01T09:00:00Z', ?, ?, 0)
        """,
        (test, sample, METHOD_ANALYTE, status, due, price),
    )
    return test


def test_a_released_test_on_no_invoice_is_listed(database: Database) -> None:
    _test(database, suffix="a", due="2026-10-05", price=4_000)
    rows = unbilled_work(database, at=AT)
    assert [(row["tests"], row["value_cents"], row["oldest_due"]) for row in rows] == [
        (1, 4_000, "2026-10-05")
    ]
    assert rows[0]["oldest_days"] == 26


def test_a_test_that_is_not_released_is_not_listed(database: Database) -> None:
    _test(database, suffix="b", due="2026-10-05", price=4_000, status="verified")
    assert unbilled_work(database, at=AT) == []


def test_work_due_after_the_report_day_is_not_listed(database: Database) -> None:
    _test(database, suffix="c", due="2026-11-15", price=4_000)
    assert unbilled_work(database, at=AT) == []
