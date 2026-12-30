"""What the hold queue has been worth, month by month."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import format_instant
from specima.errors import InputError
from specima.store.db import Database
from specima.store.hold_trend import hold_trend

NOW = format_instant(START)


def _held_test(database: Database, *, suffix: str, cents: int, requested: str) -> None:
    sample = f"smp-ht-{suffix}"
    test = f"tst-ht-{suffix}"
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, ?, ?, 'groundwater', '2026-01-05T08:00:00Z', 'in_testing', ?, ?)
        """,
        (sample, f"S-HT{suffix}", CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, 'ordered', '2026-01-05T08:00:00Z', '2026-01-08T08:00:00Z', ?, 0)
        """,
        (test, sample, METHOD_ANALYTE, cents),
    )
    database.execute(
        """
        INSERT INTO hold_extensions (
            id, sample_test_id, requested_hours, reason, requested_at, requested_by, status
        ) VALUES (?, ?, 24, 'instrument down', ?, 'nour', 'requested')
        """,
        (f"hex-ht-{suffix}", test, requested),
    )


@pytest.fixture
def bench(database: Database) -> Database:
    _held_test(database, suffix="1", cents=2000, requested="2026-02-10T09:00:00Z")
    _held_test(database, suffix="2", cents=3000, requested="2026-03-10T09:00:00Z")
    return database


def test_the_queue_is_read_month_by_month(bench: Database) -> None:
    rows = hold_trend(bench, at="2026-03-31", months=3)
    assert [row["month"] for row in rows] == ["2026-01", "2026-02", "2026-03"]
    assert rows[0]["value_cents"] == 0
    assert rows[1]["value_cents"] == 2000
    assert rows[2]["value_cents"] == 3000
    assert rows[2]["undecided"] == 1
    assert rows[2]["change_cents"] == 1000
    assert rows[2]["change_bp"] == 5000


def test_a_month_without_holds_reads_as_a_zero_row(bench: Database) -> None:
    rows = hold_trend(bench, at="2026-03-31", months=3)
    assert rows[0]["tests"] == 0
    assert rows[0]["undecided"] == 0


def test_the_trend_can_be_read_for_one_client(bench: Database) -> None:
    rows = hold_trend(bench, at="2026-03-31", months=1, client_code="NW-1")
    assert rows[0]["clients"] == 1


def test_a_window_of_no_months_is_refused(bench: Database) -> None:
    with pytest.raises(InputError):
        hold_trend(bench, at="2026-03-31", months=0)
