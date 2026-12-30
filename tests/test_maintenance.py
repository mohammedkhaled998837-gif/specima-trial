"""Maintenance windows: what went out of service, when it came back, and what it cost.

The instrument's status answers whether it can run today. These tests are about the
record behind that status: a window that cannot start in the future, cannot end before it
began, and cannot be open twice on one instrument.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest

from specima.clock import FixedClock
from specima.errors import InputError, RuleViolation
from specima.store.db import Database
from specima.store.instruments import add_instrument, record_maintenance, return_to_service
from specima.store.maintenance import maintenance_costs, open_window_of, windows_for
from specima.store.migrations import apply_migrations

START = datetime(2026, 4, 30, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    handle = Database(tmp_path / "lab.db", CLOCK).open()
    apply_migrations(handle)
    add_instrument(handle, actor="nour", code="IC-1", name="Ion chromatograph")
    yield handle
    handle.close()


def test_a_maintenance_window_records_its_day_and_its_cost(database: Database) -> None:
    record_maintenance(
        database,
        actor="nour",
        code="IC-1",
        reason="lamp replaced",
        started_on="2026-04-20",
        cost_cents=25000,
        vendor="Metrohm",
    )
    rows = windows_for(database, code="IC-1")
    assert len(rows) == 1
    assert rows[0]["started_on"] == "2026-04-20"
    assert rows[0]["ended_on"] is None
    assert rows[0]["cost_cents"] == 25000
    assert rows[0]["vendor"] == "Metrohm"
    assert open_window_of(database, instrument_id=_instrument_id(database)) is not None


def test_coming_back_to_service_closes_the_window(database: Database) -> None:
    record_maintenance(
        database, actor="nour", code="IC-1", reason="service", started_on="2026-04-20"
    )
    return_to_service(database, actor="nour", code="IC-1", ended_on="2026-04-24")
    rows = windows_for(database, code="IC-1")
    assert rows[0]["ended_on"] == "2026-04-24"
    assert open_window_of(database, instrument_id=_instrument_id(database)) is None


def test_maintenance_cannot_start_in_the_future(database: Database) -> None:
    with pytest.raises(InputError, match="cannot start in the future"):
        record_maintenance(
            database, actor="nour", code="IC-1", reason="service", started_on="2026-05-02"
        )


def test_maintenance_cannot_end_before_it_started(database: Database) -> None:
    record_maintenance(
        database, actor="nour", code="IC-1", reason="service", started_on="2026-04-20"
    )
    with pytest.raises(InputError, match="cannot end before it started"):
        return_to_service(database, actor="nour", code="IC-1", ended_on="2026-04-19")


def test_an_instrument_cannot_have_two_open_windows(database: Database) -> None:
    record_maintenance(
        database, actor="nour", code="IC-1", reason="service", started_on="2026-04-20"
    )
    with pytest.raises(RuleViolation, match="already under maintenance"):
        record_maintenance(
            database, actor="nour", code="IC-1", reason="again", started_on="2026-04-21"
        )


def test_a_negative_cost_is_refused(database: Database) -> None:
    with pytest.raises(InputError, match="cannot be negative"):
        record_maintenance(database, actor="nour", code="IC-1", reason="service", cost_cents=-1)


def test_the_window_is_audited_with_its_cost(database: Database) -> None:
    record_maintenance(
        database,
        actor="nour",
        code="IC-1",
        reason="lamp",
        started_on="2026-04-20",
        cost_cents=12000,
    )
    entry = database.query_one(
        "SELECT actor, after_json FROM audit_entries WHERE action = 'instrument.maintenance'"
    )
    assert entry is not None
    assert "12000" in str(entry["after_json"])


def _instrument_id(database: Database) -> str:
    row = database.query_one("SELECT id FROM instruments WHERE code = 'IC-1'")
    assert row is not None
    return str(row["id"])


def test_the_cost_report_totals_each_instrument(database: Database) -> None:
    """Which instrument is expensive, and how long it was out of service for it."""
    record_maintenance(
        database,
        actor="nour",
        code="IC-1",
        reason="lamp",
        started_on="2026-04-10",
        cost_cents=25000,
    )
    return_to_service(database, actor="nour", code="IC-1", ended_on="2026-04-14")
    record_maintenance(
        database,
        actor="nour",
        code="IC-1",
        reason="valve",
        started_on="2026-04-20",
        cost_cents=5000,
    )
    rows = maintenance_costs(database, since="2026-04-01", until="2026-04-30")
    assert len(rows) == 1
    assert rows[0]["instrument"] == "IC-1"
    assert rows[0]["windows"] == 2
    assert rows[0]["open_windows"] == 1
    assert rows[0]["cost_cents"] == 30000
    assert rows[0]["days_out_of_service"] == 4 + 10, "the open window counts to today"


def test_a_window_outside_the_period_is_not_in_the_report(database: Database) -> None:
    record_maintenance(database, actor="nour", code="IC-1", reason="lamp", started_on="2026-03-10")
    return_to_service(database, actor="nour", code="IC-1", ended_on="2026-03-12")
    assert maintenance_costs(database, since="2026-04-01", until="2026-04-30") == []


def test_a_reversed_cost_window_is_refused(database: Database) -> None:
    with pytest.raises(InputError, match="must end on or after"):
        maintenance_costs(database, since="2026-04-30", until="2026-04-01")
