"""The disposal list: what has been on the shelf past its retention period.

The rules worth testing are that the clock starts at receipt, that a disposed or rejected
sample is not on the list, and that the day a sample became due is the arrival plus the period
the laboratory keeps it for.
"""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.errors import InputError
from specima.ids import new_id
from specima.store.db import Database
from specima.store.retention import retention_by_matrix, retention_due, store_load

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _sample(
    database: Database,
    *,
    suffix: str,
    received: str | None,
    status: str = "released",
    matrix: str = "drinking_water",
) -> str:
    ident = new_id("smp", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, received_at, sealed, status,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
        """,
        (ident, f"S-{suffix}", CLIENT, matrix, received or NOW, received, status, NOW, NOW),
    )
    return ident


def test_a_sample_received_before_the_period_is_on_the_list(database: Database) -> None:
    _sample(database, suffix="a", received="2026-02-01")
    rows = retention_due(database, at="2026-03-14", days=30)
    assert [(row["sample"], row["days_held"], row["due_on"]) for row in rows] == [
        ("S-a", 41, "2026-03-03")
    ]


def test_a_sample_inside_the_period_is_not_on_the_list(database: Database) -> None:
    _sample(database, suffix="b", received="2026-03-05")
    assert retention_due(database, at="2026-03-14", days=30) == []


def test_a_disposed_or_rejected_sample_is_not_waiting_to_be_disposed(
    database: Database,
) -> None:
    _sample(database, suffix="c", received="2026-01-01", status="disposed")
    _sample(database, suffix="d", received="2026-01-01", status="rejected")
    assert retention_due(database, at="2026-03-14", days=30) == []


def test_a_sample_that_never_arrived_is_not_held(database: Database) -> None:
    _sample(database, suffix="e", received=None)
    assert retention_due(database, at="2026-03-14", days=30) == []


def test_the_list_narrows_to_one_client(database: Database) -> None:
    _sample(database, suffix="f", received="2026-01-01")
    rows = retention_due(database, at="2026-03-14", days=30, client_code="NW-1")
    assert [row["sample"] for row in rows] == ["S-f"]


def test_the_period_is_the_one_asked_for(database: Database) -> None:
    _sample(database, suffix="g", received="2026-03-01")
    assert retention_due(database, at="2026-03-14", days=30) == []
    assert [row["sample"] for row in retention_due(database, at="2026-03-14", days=7)] == ["S-g"]


def test_the_summary_counts_each_matrix_and_names_the_oldest(database: Database) -> None:
    _sample(database, suffix="h", received="2026-01-01", matrix="soil")
    _sample(database, suffix="i", received="2026-02-01", matrix="soil")
    _sample(database, suffix="j", received="2026-02-10", matrix="wastewater")
    rows = retention_by_matrix(database, at="2026-03-14", days=30)
    assert [(row["matrix"], row["samples"], row["oldest_days"], row["oldest"]) for row in rows] == [
        ("soil", 2, 72, "S-h"),
        ("wastewater", 1, 32, "S-j"),
    ]


def test_a_negative_period_is_refused(database: Database) -> None:
    with pytest.raises(InputError, match="cannot be negative"):
        retention_due(database, at="2026-03-14", days=-1)


def test_the_store_load_counts_each_shelf_and_what_falls_due(database: Database) -> None:
    _sample(database, suffix="k", received="2026-01-01", matrix="soil")
    _sample(database, suffix="l", received="2026-03-10", matrix="soil")
    _sample(database, suffix="m", received="2026-02-18", matrix="air")
    _sample(database, suffix="n", received="2026-03-12", matrix="air")
    rows = store_load(database, at="2026-03-14", days=30, horizon_days=7)
    assert [(row["matrix"], row["held"], row["due"], row["due_soon"]) for row in rows] == [
        ("air", 2, 0, 1),
        ("soil", 2, 1, 0),
    ]


def test_the_store_load_leaves_out_what_has_gone(database: Database) -> None:
    _sample(database, suffix="o", received="2026-01-01", status="disposed")
    _sample(database, suffix="p", received="2026-01-02", status="rejected")
    assert store_load(database, at="2026-03-14", days=30) == []


def test_a_negative_horizon_is_refused(database: Database) -> None:
    with pytest.raises(InputError, match="horizon cannot be negative"):
        store_load(database, at="2026-03-14", days=30, horizon_days=-1)
