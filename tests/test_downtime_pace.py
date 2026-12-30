"""Whether the bench spent more of this month down than the same month a year earlier."""

from __future__ import annotations

import pytest

from lab_setup import START
from specima.clock import format_instant
from specima.errors import InputError
from specima.store.db import Database
from specima.store.downtime_pace import downtime_pace

NOW = format_instant(START)


def _instrument(database: Database, *, suffix: str, code: str) -> None:
    database.execute(
        """
        INSERT INTO instruments (id, code, name, status, created_at, updated_at)
        VALUES (?, ?, 'Spectrometer', 'active', ?, ?)
        """,
        (f"ins-dtp-{suffix}", code, NOW, NOW),
    )


def _outage(
    database: Database, *, suffix: str, instrument: str, began: str, ended: str, cents: int
) -> None:
    database.execute(
        """
        INSERT INTO instrument_maintenance (id, instrument_id, started_on, ended_on, reason,
                                           cost_cents, vendor, created_at)
        VALUES (?, ?, ?, ?, 'repair', ?, 'In-house', ?)
        """,
        (f"mnt-dtp-{suffix}", instrument, began, ended, cents, NOW),
    )


@pytest.fixture
def bench(database: Database) -> Database:
    _instrument(database, suffix="1", code="SP-1")
    _instrument(database, suffix="2", code="SP-2")
    _outage(
        database,
        suffix="a",
        instrument="ins-dtp-1",
        began="2025-03-03",
        ended="2025-03-05",
        cents=1000,
    )
    _outage(
        database,
        suffix="b",
        instrument="ins-dtp-1",
        began="2026-03-03",
        ended="2026-03-06",
        cents=2500,
    )
    _outage(
        database,
        suffix="c",
        instrument="ins-dtp-2",
        began="2026-03-10",
        ended="2026-03-10",
        cents=500,
    )
    return database


def test_the_month_is_read_against_the_same_month_last_year(bench: Database) -> None:
    rows = downtime_pace(bench, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    row = rows[0]
    assert row["month"] == "2026-03"
    assert row["instruments"] == 2
    assert row["jobs"] == 2
    assert row["days_down"] == 5
    assert row["longest_days"] == 4
    assert row["cost_cents"] == 3000
    assert row["prior_days_down"] == 3
    assert row["change_days"] == 2
    assert row["change_bp"] == 6666


def test_each_month_in_the_window_gets_a_row(bench: Database) -> None:
    rows = downtime_pace(bench, since="2026-02-20", until="2026-03-05")
    assert [row["month"] for row in rows] == ["2026-02", "2026-03"]
    assert rows[0]["days_down"] == 0
    # A window that opens or closes mid-month still reads the whole month: the month is the unit.
    assert rows[1]["days_down"] == 5


def test_a_month_with_no_outage_last_year_has_no_change(bench: Database) -> None:
    _outage(
        bench,
        suffix="d",
        instrument="ins-dtp-2",
        began="2026-07-02",
        ended="2026-07-02",
        cents=200,
    )
    rows = downtime_pace(bench, since="2026-07-01", until="2026-07-31")
    assert rows[0]["prior_days_down"] == 0
    assert "change_bp" not in rows[0]


def test_a_window_that_runs_backwards_is_refused(bench: Database) -> None:
    with pytest.raises(InputError):
        downtime_pace(bench, since="2026-05-01", until="2026-04-01")
