"""Turnaround, workload and overdue reports."""

from __future__ import annotations

import itertools
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest

from specima.clock import FixedClock, format_instant
from specima.errors import InputError
from specima.ids import new_id
from specima.store.db import Database
from specima.store.migrations import apply_migrations
from specima.store.reports import (
    coming_due,
    overdue,
    releases_by_day,
    turnaround,
    turnaround_by_method,
    workload,
)

START = datetime(2026, 3, 14, 7, 0, tzinfo=timezone.utc)
_COUNTER = itertools.count(1)
CLOCK = FixedClock(START)
CLIENT = new_id("clt", clock=CLOCK, random_source=lambda n: b"\x01" * n)
SAMPLE = new_id("smp", clock=CLOCK, random_source=lambda n: b"\x02" * n)
METHOD = new_id("mth", clock=CLOCK, random_source=lambda n: b"\x03" * n)
ANALYTE = new_id("ana", clock=CLOCK, random_source=lambda n: b"\x04" * n)
METHOD_ANALYTE = new_id("mta", clock=CLOCK, random_source=lambda n: b"\x05" * n)
TEST_FAST = new_id("tst", clock=CLOCK, random_source=lambda n: b"\x06" * n)
TEST_SLOW = new_id("tst", clock=CLOCK, random_source=lambda n: b"\x07" * n)


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    handle = Database(tmp_path / "lab.db", CLOCK).open()
    apply_migrations(handle)
    _seed(handle)
    yield handle
    handle.close()


def _id(prefix: str) -> str:
    """A fresh identifier per call: the fixed clock makes the random part matter."""
    counter = next(_COUNTER)
    return new_id(prefix, clock=CLOCK, random_source=lambda n: bytes([counter % 256]) * n)


def _seed(database: Database) -> None:
    now = format_instant(START)
    client_id = _id("clt")
    database.execute(
        """
        INSERT INTO clients (id, code, name, created_at, updated_at)
        VALUES (?, 'NW-1', 'Northline', ?, ?)
        """,
        (client_id, now, now),
    )
    analyte_id = _id("ana")
    database.execute(
        """
        INSERT INTO analytes (id, code, name, default_unit, created_at)
        VALUES (?, 'NO3', 'Nitrate', 'mg/L', ?)
        """,
        (analyte_id, now),
    )
    method_id = _id("mth")
    database.execute(
        """
        INSERT INTO methods (id, code, name, technique, created_at)
        VALUES (?, 'IC-NO3', 'IC nitrate', 'IC', ?)
        """,
        (method_id, now),
    )
    method_analyte_id = _id("mta")
    database.execute(
        """
        INSERT INTO method_analytes (
            id, method_id, analyte_id, unit, detection_limit, reporting_limit,
            hold_hours, price_cents, created_at
        ) VALUES (?, ?, ?, 'mg/L', '0.5', '0.5', 48, 2500, ?)
        """,
        (method_analyte_id, method_id, analyte_id, now),
    )
    cases = (
        ("released", "2026-03-14T07:00:00Z", "2026-03-15T07:00:00Z", "2026-03-14T19:00:00Z"),
        ("released", "2026-03-14T07:00:00Z", "2026-03-16T07:00:00Z", "2026-03-18T07:00:00Z"),
        ("running", "2026-03-10T07:00:00Z", "2026-03-11T07:00:00Z", None),
    )
    for index, (status, ordered, due, verified) in enumerate(cases):
        sample_id = _id("smp")
        database.execute(
            """
            INSERT INTO samples (
                id, code, client_id, matrix, collected_at, status, created_at, updated_at
            ) VALUES (?, ?, ?, 'groundwater', '2026-03-14T07:00:00Z', 'released', ?, ?)
            """,
            (sample_id, f"NW-000{index + 1}", client_id, now, now),
        )
        test_id = _id("tst")
        database.execute(
            """
            INSERT INTO sample_tests (
                id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
            ) VALUES (?, ?, ?, ?, ?, ?, 2500, 0)
            """,
            (test_id, sample_id, method_analyte_id, status, ordered, due),
        )
        if verified is not None:
            database.execute(
                """
                INSERT INTO results (
                    id, sample_test_id, value, qualifier, dilution_factor, entered_at,
                    entered_by, status, verified_at, verified_by
                ) VALUES (?, ?, '7.4', 'none', 1, ?, 'hala', 'released', ?, 'nour')
                """,
                (_id("res"), test_id, verified, verified),
            )


def test_turnaround_counts_released_work_and_who_met_the_target(database: Database) -> None:
    summary = turnaround(
        database, since="2026-03-01T00:00:00Z", until="2026-04-01T00:00:00Z", target_minutes=2880
    )
    assert summary.released == 2
    assert summary.mean_minutes == 3240
    assert summary.worst_minutes == 5760
    assert summary.within_target == 1
    assert summary.within_target_percent == 50.0


def test_an_empty_window_reports_zeroes(database: Database) -> None:
    summary = turnaround(database, since="2026-05-01T00:00:00Z", until="2026-06-01T00:00:00Z")
    assert summary.released == 0
    assert summary.within_target_percent == 0.0


def test_a_bad_target_is_refused(database: Database) -> None:
    with pytest.raises(InputError):
        turnaround(
            database, since="2026-03-01T00:00:00Z", until="2026-04-01T00:00:00Z", target_minutes=0
        )


def test_workload_counts_each_stage(database: Database) -> None:
    rows = workload(database)
    assert {"status": "released", "count": 2} in rows
    assert {"status": "running", "count": 1} in rows


def test_overdue_lists_only_unreleased_late_work(database: Database) -> None:
    rows = overdue(database, at="2026-03-20T00:00:00Z")
    assert [row["status"] for row in rows] == ["running"]


def test_releases_by_day_groups_the_window(database: Database) -> None:
    rows = releases_by_day(database, since="2026-03-01T00:00:00Z", until="2026-04-01T00:00:00Z")
    assert rows == [{"day": "2026-03-14", "count": 1}, {"day": "2026-03-18", "count": 1}]


def test_turnaround_by_method_groups_the_bench(database: Database) -> None:
    rows = turnaround_by_method(
        database, since="2026-03-01T00:00:00Z", until="2026-04-01T00:00:00Z", target_minutes=2880
    )
    assert len(rows) == 1
    row = rows[0]
    assert (row["method"], row["analyte"]) == ("IC-NO3", "NO3")
    assert row["released"] == 2
    assert row["mean_minutes"] == 3240
    assert row["worst_minutes"] == 5760
    assert row["within_target"] == 1
    assert row["met_target_percent"] == 50.0


def test_turnaround_by_method_is_empty_outside_the_window(database: Database) -> None:
    rows = turnaround_by_method(
        database, since="2026-05-01T00:00:00Z", until="2026-06-01T00:00:00Z"
    )
    assert rows == []


def test_turnaround_by_method_refuses_a_bad_target(database: Database) -> None:
    with pytest.raises(InputError):
        turnaround_by_method(
            database, since="2026-03-01T00:00:00Z", until="2026-04-01T00:00:00Z", target_minutes=0
        )
    with pytest.raises(InputError):
        turnaround_by_method(database, since="2026-04-01T00:00:00Z", until="2026-03-01T00:00:00Z")


def test_coming_due_lists_open_work_inside_the_horizon(database: Database) -> None:
    """The bench's day: what closes soon, soonest first, and what is left out."""
    rows = coming_due(database, at="2026-03-10T00:00:00Z", within_hours=48)
    assert [(row["sample"], row["hours_left"]) for row in rows] == [("NW-0003", 31.0)]
    assert rows[0]["status"] == "running"
    assert rows[0]["rush"] is False


def test_coming_due_leaves_out_what_is_already_late(database: Database) -> None:
    """Work whose window has closed belongs to `overdue`, not here."""
    rows = coming_due(database, at="2026-03-17T00:00:00Z", within_hours=48)
    assert rows == []


def test_coming_due_refuses_a_bad_horizon(database: Database) -> None:
    with pytest.raises(InputError):
        coming_due(database, at="2026-03-15T00:00:00Z", within_hours=0)


def test_the_days_work_can_be_asked_for_one_client(database: Database) -> None:
    """A clerk taking a client's call asks for that client's share of the day.

    The filter is the same question with one more condition, so the case that matters
    is that it narrows rather than replaces: the whole day still answers with both
    clients' work, and the filtered answer is a subset of it.
    """
    everything = coming_due(database, at="2026-03-10T00:00:00Z", within_hours=48)
    assert len(everything) == 1
    owner = database.query_one(
        "SELECT client_id FROM samples WHERE code = ?", (everything[0]["sample"],)
    )
    assert owner is not None
    mine = coming_due(
        database, at="2026-03-10T00:00:00Z", within_hours=48, client_id=str(owner["client_id"])
    )
    assert mine == everything
    other = new_id("clt", clock=CLOCK, random_source=lambda n: b"\x31" * n)
    assert coming_due(database, at="2026-03-10T00:00:00Z", within_hours=48, client_id=other) == []


def test_lateness_can_be_asked_for_one_client(database: Database) -> None:
    """`overdue` narrows the same way the day's work does, and stays a subset of it."""
    everything = overdue(database, at="2026-03-20T00:00:00Z")
    assert len(everything) == 1
    owner = database.query_one(
        "SELECT client_id FROM samples WHERE code = ?", (everything[0]["sample"],)
    )
    assert owner is not None
    mine = overdue(database, at="2026-03-20T00:00:00Z", client_id=str(owner["client_id"]))
    assert mine == everything
    other = new_id("clt", clock=CLOCK, random_source=lambda n: b"\x41" * n)
    assert overdue(database, at="2026-03-20T00:00:00Z", client_id=other) == []


def test_the_bench_load_can_be_counted_for_one_client(database: Database) -> None:
    """One client's share of the bench is a subset of the bench, and adds up with it."""
    whole = workload(database)
    total = sum(row["count"] for row in whole)
    assert total == 3
    owner = database.query_one("SELECT client_id FROM samples WHERE code = 'NW-0002'")
    assert owner is not None
    mine = workload(database, client_id=str(owner["client_id"]))
    # every seeded test belongs to this client, so their share is the whole bench
    assert mine == whole
    other = new_id("clt", clock=CLOCK, random_source=lambda n: b"\x51" * n)
    assert workload(database, client_id=other) == []


def test_the_turnaround_refuses_a_window_that_ends_where_it_starts(database: Database) -> None:
    """An empty window is a mistake in the request, not a laboratory with nothing out."""
    with pytest.raises(InputError, match="must end after it starts"):
        turnaround(database, since=format_instant(START), until=format_instant(START))


def test_the_daily_release_count_refuses_a_reversed_window(database: Database) -> None:
    with pytest.raises(InputError, match="must end after it starts"):
        releases_by_day(database, since="2026-03-20T00:00:00Z", until="2026-03-10T00:00:00Z")


def test_the_days_work_can_be_asked_for_one_matrix(database: Database) -> None:
    """A station asks for the matrix it handles, and an unknown matrix is a refusal."""
    everything = coming_due(database, at="2026-03-10T00:00:00Z", within_hours=48)
    assert len(everything) == 1
    matrix = database.query_one(
        "SELECT matrix FROM samples WHERE code = ?", (everything[0]["sample"],)
    )
    assert matrix is not None
    mine = coming_due(
        database, at="2026-03-10T00:00:00Z", within_hours=48, matrix=str(matrix["matrix"])
    )
    assert mine == everything
    assert (
        coming_due(database, at="2026-03-10T00:00:00Z", within_hours=48, matrix="wastewater") == []
    )
    with pytest.raises(InputError, match="unknown matrix"):
        coming_due(database, at="2026-03-10T00:00:00Z", within_hours=48, matrix="lava")


def test_lateness_can_be_asked_for_one_matrix(database: Database) -> None:
    rows = overdue(database, at="2026-03-20T00:00:00Z", matrix="soil")
    assert rows == []
    with pytest.raises(InputError, match="unknown matrix"):
        overdue(database, at="2026-03-20T00:00:00Z", matrix="lava")


def test_the_turnaround_can_be_measured_for_one_client(database: Database) -> None:
    """A contract review measures one client against the same promise as the lab."""
    whole = turnaround(database, since="2026-03-01T00:00:00Z", until="2026-04-01T00:00:00Z")
    assert whole.released >= 1
    owner = database.query_one(
        "SELECT s.client_id AS client_id FROM results r "
        "JOIN sample_tests st ON st.id = r.sample_test_id "
        "JOIN samples s ON s.id = st.sample_id WHERE r.status = 'released' LIMIT 1"
    )
    assert owner is not None
    mine = turnaround(
        database,
        since="2026-03-01T00:00:00Z",
        until="2026-04-01T00:00:00Z",
        client_id=str(owner["client_id"]),
    )
    assert mine.released == whole.released
    assert mine.target_minutes == whole.target_minutes
    other = new_id("clt", clock=CLOCK, random_source=lambda n: b"\x61" * n)
    nothing = turnaround(
        database, since="2026-03-01T00:00:00Z", until="2026-04-01T00:00:00Z", client_id=other
    )
    assert (nothing.released, nothing.mean_minutes, nothing.worst_minutes) == (0, 0, 0)


def test_the_daily_release_count_follows_the_same_client(database: Database) -> None:
    """The chart under a client's turnaround counts that client's releases only."""
    days = releases_by_day(database, since="2026-03-01T00:00:00Z", until="2026-04-01T00:00:00Z")
    assert sum(row["count"] for row in days) >= 1
    other = new_id("clt", clock=CLOCK, random_source=lambda n: b"\x62" * n)
    assert (
        releases_by_day(
            database, since="2026-03-01T00:00:00Z", until="2026-04-01T00:00:00Z", client_id=other
        )
        == []
    )


def test_the_method_table_can_be_asked_for_one_client(database: Database) -> None:
    """The methods a client's review lists are the same rows, narrowed to their samples."""
    everything = turnaround_by_method(
        database, since="2026-03-01T00:00:00Z", until="2026-04-01T00:00:00Z"
    )
    assert everything, "the seeded laboratory released work in the window"
    owner = database.query_one(
        "SELECT s.client_id AS client_id FROM results r "
        "JOIN sample_tests st ON st.id = r.sample_test_id "
        "JOIN samples s ON s.id = st.sample_id WHERE r.status = 'released' LIMIT 1"
    )
    assert owner is not None
    mine = turnaround_by_method(
        database,
        since="2026-03-01T00:00:00Z",
        until="2026-04-01T00:00:00Z",
        client_id=str(owner["client_id"]),
    )
    assert mine == everything
    other = new_id("clt", clock=CLOCK, random_source=lambda n: b"\x71" * n)
    assert (
        turnaround_by_method(
            database,
            since="2026-03-01T00:00:00Z",
            until="2026-04-01T00:00:00Z",
            client_id=other,
        )
        == []
    )


def test_the_days_work_names_the_matrix_of_each_sample(database: Database) -> None:
    """The shift handover is read at the bench, so it says which bench the work is for."""
    rows = coming_due(database, at="2026-03-10T00:00:00Z", within_hours=48)
    assert rows
    assert all(row["matrix"] for row in rows)
    matrix = database.query_one("SELECT matrix FROM samples WHERE code = ?", (rows[0]["sample"],))
    assert matrix is not None
    assert rows[0]["matrix"] == matrix["matrix"]
