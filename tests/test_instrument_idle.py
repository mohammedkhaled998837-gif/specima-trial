"""How much of the window each instrument spent with nothing on it."""

from __future__ import annotations

import pytest

from lab_setup import METHOD, START
from specima.clock import format_instant
from specima.store.db import Database
from specima.store.instrument_idle import instrument_idle

NOW = format_instant(START)


@pytest.fixture
def bench(database: Database) -> Database:
    for suffix, code in (("1", "IC-1"), ("2", "IC-2")):
        database.execute(
            """
            INSERT INTO instruments (id, code, name, status, created_at, updated_at)
            VALUES (?, ?, 'Ion chromatograph', 'active', ?, ?)
            """,
            (f"ins-idl-{suffix}", code, NOW, NOW),
        )
    database.execute("UPDATE methods SET instrument_id = 'ins-idl-1' WHERE id = ?", (METHOD,))
    for suffix, created in (("a", "2026-03-02T08:00:00Z"), ("b", "2026-03-03T08:00:00Z")):
        database.execute(
            """
            INSERT INTO runs (id, code, method_id, instrument_id, analyst, status, created_at,
                              updated_at)
            VALUES (?, ?, ?, 'ins-idl-1', 'hala', 'completed', ?, ?)
            """,
            (f"run-idl-{suffix}", f"R-IDL-{suffix.upper()}", METHOD, created, created),
        )
    return database


def test_the_days_are_split_between_worked_down_and_idle(bench: Database) -> None:
    rows = instrument_idle(bench, since="2026-03-01", until="2026-03-10")
    by_code = {row["instrument"]: row for row in rows}
    busy = by_code["IC-1"]
    assert busy["runs"] == 2
    assert busy["busy_days"] == 2
    assert busy["window_days"] == 10
    assert busy["idle_days"] == 8
    assert busy["worked_bp"] == 2000
    assert by_code["IC-2"]["idle_days"] == 10
    assert by_code["IC-2"]["worked_bp"] == 0


def test_a_day_down_is_not_an_idle_day(bench: Database) -> None:
    bench.execute(
        """
        INSERT INTO instrument_maintenance (id, instrument_id, started_on, ended_on, reason,
                                           cost_cents, vendor, created_at)
        VALUES ('mnt-idl-1', 'ins-idl-2', '2026-03-02', '2026-03-04', 'repair', 0, 'In-house', ?)
        """,
        (NOW,),
    )
    rows = instrument_idle(bench, since="2026-03-01", until="2026-03-10")
    second = next(row for row in rows if row["instrument"] == "IC-2")
    assert second["down_days"] == 3
    assert second["idle_days"] == 7


def test_the_most_idle_instrument_comes_first(bench: Database) -> None:
    rows = instrument_idle(bench, since="2026-03-01", until="2026-03-10")
    assert [row["instrument"] for row in rows] == ["IC-2", "IC-1"]


def test_a_run_outside_the_window_does_not_count(bench: Database) -> None:
    rows = instrument_idle(bench, since="2026-03-05", until="2026-03-10")
    assert all(row["busy_days"] == 0 for row in rows)
