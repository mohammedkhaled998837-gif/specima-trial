"""Whether keeping the instruments working costs more than it did a year ago."""

from __future__ import annotations

import pytest

from lab_setup import START
from specima.clock import format_instant
from specima.store.db import Database
from specima.store.instrument_cost_pace import instrument_cost_pace

NOW = format_instant(START)


def _instrument(database: Database) -> None:
    database.execute(
        """
        INSERT INTO instruments (id, code, name, status, created_at, updated_at)
        VALUES ('ins-icp-1', 'IC-1', 'Ion chromatograph', 'active', ?, ?)
        """,
        (NOW, NOW),
    )


def _service(database: Database, *, suffix: str, started: str, cents: int) -> None:
    database.execute(
        """
        INSERT INTO instrument_maintenance (id, instrument_id, started_on, reason, cost_cents,
                                           vendor, created_at)
        VALUES (?, 'ins-icp-1', ?, 'service', ?, 'Agilent', ?)
        """,
        (f"mnt-icp-{suffix}", started, cents, NOW),
    )


@pytest.fixture
def bench(database: Database) -> Database:
    _instrument(database)
    _service(database, suffix="a", started="2025-03-05", cents=2000)
    _service(database, suffix="b", started="2026-03-05", cents=3000)
    return database


def test_the_month_is_read_against_the_same_month_last_year(bench: Database) -> None:
    rows = instrument_cost_pace(bench, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    assert rows[0]["month"] == "2026-03"
    assert rows[0]["windows"] == 1
    assert rows[0]["cost_cents"] == 3000
    assert rows[0]["prior_cents"] == 2000
    assert rows[0]["change_cents"] == 1000
    assert rows[0]["change_bp"] == 5000


def test_a_window_spanning_months_reads_each_month(bench: Database) -> None:
    rows = instrument_cost_pace(bench, since="2026-02-15", until="2026-03-10")
    assert [row["month"] for row in rows] == ["2026-02", "2026-03"]
    assert rows[0]["cost_cents"] == 0
    assert rows[1]["cost_cents"] == 3000


def test_a_month_that_cost_nothing_last_year_has_no_change(bench: Database) -> None:
    _service(bench, suffix="c", started="2026-06-05", cents=800)
    rows = instrument_cost_pace(bench, since="2026-06-01", until="2026-06-30")
    assert rows[0]["prior_cents"] == 0
    assert "change_bp" not in rows[0]
