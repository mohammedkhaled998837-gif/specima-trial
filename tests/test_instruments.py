"""Instruments, their calibration, and the gate that stops an uncalibrated run."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest

from specima.clock import FixedClock, format_instant
from specima.errors import DuplicateError, InputError, NotFoundError, RuleViolation
from specima.ids import new_id
from specima.store.calibration import (
    calibration_due,
    record_calibration,
    require_calibrated,
)
from specima.store.catalog import CatalogRepository
from specima.store.db import Database
from specima.store.instruments import (
    add_instrument,
    by_code,
    history,
    list_instruments,
    record_maintenance,
    return_to_service,
)
from specima.store.migrations import apply_migrations
from specima.store.reports import instrument_usage
from specima.store.runs import RunRepository

START = datetime(2026, 3, 14, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    handle = Database(tmp_path / "lab.db", CLOCK).open()
    apply_migrations(handle)
    yield handle
    handle.close()


def test_an_instrument_is_registered_with_its_serial(database: Database) -> None:
    created = add_instrument(
        database, actor="nour", code="ic-1", name="Ion chromatograph", serial="A19"
    )
    assert created.code == "IC-1"
    assert created.status == "active"
    assert created.calibrated_at is None
    assert by_code(database, "IC-1").id == created.id


def test_an_instrument_code_is_unique(database: Database) -> None:
    add_instrument(database, actor="nour", code="IC-1", name="Ion chromatograph")
    with pytest.raises(DuplicateError):
        add_instrument(database, actor="nour", code="IC-1", name="Second one")


def test_an_unknown_instrument_is_not_found(database: Database) -> None:
    with pytest.raises(NotFoundError):
        by_code(database, "IC-9")


def test_a_calibration_records_both_dates(database: Database) -> None:
    add_instrument(database, actor="nour", code="IC-1", name="Ion chromatograph")
    updated = record_calibration(
        database, actor="nour", code="IC-1", calibrated_on="2026-03-01", due_on="2026-09-01"
    )
    assert updated.calibrated_at == "2026-03-01"
    assert updated.calibration_due_on == "2026-09-01"
    assert updated.calibration_is_current


def test_a_calibration_cannot_fall_due_before_it_was_done(database: Database) -> None:
    add_instrument(database, actor="nour", code="IC-1", name="Ion chromatograph")
    with pytest.raises(RuleViolation):
        record_calibration(
            database, actor="nour", code="IC-1", calibrated_on="2026-03-01", due_on="2026-02-01"
        )


def test_a_retired_instrument_cannot_be_calibrated(database: Database) -> None:
    created = add_instrument(database, actor="nour", code="IC-1", name="Ion chromatograph")
    database.execute("UPDATE instruments SET status = 'retired' WHERE id = ?", (created.id,))
    with pytest.raises(RuleViolation):
        record_calibration(
            database, actor="nour", code="IC-1", calibrated_on="2026-03-01", due_on="2026-09-01"
        )


def test_an_uncalibrated_instrument_may_not_run(database: Database) -> None:
    created = add_instrument(database, actor="nour", code="IC-1", name="Ion chromatograph")
    with pytest.raises(RuleViolation) as raised:
        require_calibrated(database, created.id, on=format_instant(START))
    assert "no calibration" in str(raised.value)


def test_an_expired_calibration_names_the_day_it_lapsed(database: Database) -> None:
    created = add_instrument(database, actor="nour", code="IC-1", name="Ion chromatograph")
    record_calibration(
        database, actor="nour", code="IC-1", calibrated_on="2025-01-01", due_on="2026-01-01"
    )
    with pytest.raises(RuleViolation) as raised:
        require_calibrated(database, created.id, on=format_instant(START))
    assert raised.value.context["due_on"] == "2026-01-01"


def test_a_current_calibration_lets_the_instrument_run(database: Database) -> None:
    created = add_instrument(database, actor="nour", code="IC-1", name="Ion chromatograph")
    record_calibration(
        database, actor="nour", code="IC-1", calibrated_on="2026-03-01", due_on="2026-09-01"
    )
    require_calibrated(database, created.id, on=format_instant(START))


def test_the_calibration_is_audited(database: Database) -> None:
    add_instrument(database, actor="nour", code="IC-1", name="Ion chromatograph")
    record_calibration(
        database, actor="nour", code="IC-1", calibrated_on="2026-03-01", due_on="2026-09-01"
    )
    actions = [
        row["action"] for row in database.query_all("SELECT action FROM audit_entries ORDER BY at")
    ]
    assert "instrument.add" in actions
    assert "instrument.calibrate" in actions


def test_a_run_cannot_be_planned_on_an_uncalibrated_instrument(database: Database) -> None:
    instrument = add_instrument(database, actor="nour", code="IC-1", name="Ion chromatograph")
    now = format_instant(START)
    database.execute(
        """
        INSERT INTO clients (id, code, name, created_at, updated_at)
        VALUES (?, 'NW-1', 'Northline', ?, ?)
        """,
        (new_id("clt", clock=CLOCK), now, now),
    )
    method_id = new_id("mth", clock=CLOCK)
    database.execute(
        """
        INSERT INTO methods (id, code, name, technique, created_at)
        VALUES (?, 'IC-NO3', 'IC nitrate', 'IC', ?)
        """,
        (method_id, now),
    )
    with pytest.raises(RuleViolation):
        RunRepository(database).create_run(
            actor="nour", method_id=method_id, analyst="hala", instrument_id=instrument.id
        )
    record_calibration(
        database, actor="nour", code="IC-1", calibrated_on="2026-03-01", due_on="2026-09-01"
    )
    run = RunRepository(database).create_run(
        actor="nour", method_id=method_id, analyst="hala", instrument_id=instrument.id
    )
    assert run.instrument_id == instrument.id


def test_a_run_uses_the_instrument_the_method_names(database: Database) -> None:
    instrument = add_instrument(database, actor="nour", code="IC-1", name="Ion chromatograph")
    record_calibration(
        database, actor="nour", code="IC-1", calibrated_on="2026-03-01", due_on="2026-09-01"
    )
    now = format_instant(START)
    method_id = new_id("mth", clock=CLOCK)
    database.execute(
        """
        INSERT INTO methods (id, code, name, technique, instrument_id, created_at)
        VALUES (?, 'IC-NO3', 'IC nitrate', 'IC', ?, ?)
        """,
        (method_id, instrument.id, now),
    )
    run = RunRepository(database).create_run(actor="nour", method_id=method_id, analyst="hala")
    assert run.instrument_id == instrument.id


def test_a_methods_instrument_is_gated_like_a_named_one(database: Database) -> None:
    instrument = add_instrument(database, actor="nour", code="IC-1", name="Ion chromatograph")
    now = format_instant(START)
    method_id = new_id("mth", clock=CLOCK)
    database.execute(
        """
        INSERT INTO methods (id, code, name, technique, instrument_id, created_at)
        VALUES (?, 'IC-NO3', 'IC nitrate', 'IC', ?, ?)
        """,
        (method_id, instrument.id, now),
    )
    with pytest.raises(RuleViolation):
        RunRepository(database).create_run(actor="nour", method_id=method_id, analyst="hala")


def test_a_method_cannot_point_at_an_instrument_that_is_not_active(database: Database) -> None:
    instrument = add_instrument(database, actor="nour", code="IC-1", name="Ion chromatograph")
    database.execute("UPDATE instruments SET status = 'maintenance' WHERE id = ?", (instrument.id,))
    with pytest.raises(RuleViolation):
        CatalogRepository(database).add_method(
            actor="nour",
            code="IC-NO3",
            name="IC nitrate",
            technique="IC",
            instrument_id=instrument.id,
        )


def test_a_method_takes_the_instrument_code_and_stores_its_identifier(database: Database) -> None:
    instrument = add_instrument(database, actor="nour", code="IC-1", name="Ion chromatograph")
    method = CatalogRepository(database).add_method(
        actor="nour",
        code="IC-NO3",
        name="IC nitrate",
        technique="IC",
        instrument_id="ic-1",
    )
    assert method.instrument_id == instrument.id


def test_a_method_cannot_point_at_an_unknown_instrument(database: Database) -> None:
    with pytest.raises(NotFoundError):
        CatalogRepository(database).add_method(
            actor="nour",
            code="IC-NO3",
            name="IC nitrate",
            technique="IC",
            instrument_id="IC-9",
        )


def test_an_instrument_under_maintenance_cannot_run(database: Database) -> None:
    add_instrument(database, actor="nour", code="IC-1", name="Ion chromatograph")
    record_calibration(
        database, actor="nour", code="IC-1", calibrated_on="2026-03-01", due_on="2026-09-01"
    )
    updated = record_maintenance(
        database, actor="nour", code="IC-1", reason="lamp replaced", note="service visit"
    )
    assert updated.status == "maintenance"
    with pytest.raises(RuleViolation):
        require_calibrated(database, updated.id, on=format_instant(START))


def test_maintenance_twice_is_refused(database: Database) -> None:
    add_instrument(database, actor="nour", code="IC-1", name="Ion chromatograph")
    record_maintenance(database, actor="nour", code="IC-1", reason="lamp replaced")
    with pytest.raises(RuleViolation):
        record_maintenance(database, actor="nour", code="IC-1", reason="again")


def test_an_instrument_returns_to_service(database: Database) -> None:
    add_instrument(database, actor="nour", code="IC-1", name="Ion chromatograph")
    record_calibration(
        database, actor="nour", code="IC-1", calibrated_on="2026-03-01", due_on="2026-09-01"
    )
    record_maintenance(database, actor="nour", code="IC-1", reason="lamp replaced")
    back = return_to_service(database, actor="nour", code="IC-1")
    assert back.status == "active"
    require_calibrated(database, back.id, on=format_instant(START))


def test_an_active_instrument_is_not_returned_to_service(database: Database) -> None:
    add_instrument(database, actor="nour", code="IC-1", name="Ion chromatograph")
    with pytest.raises(RuleViolation):
        return_to_service(database, actor="nour", code="IC-1")


def test_a_retired_instrument_is_not_maintained(database: Database) -> None:
    created = add_instrument(database, actor="nour", code="IC-1", name="Ion chromatograph")
    database.execute("UPDATE instruments SET status = 'retired' WHERE id = ?", (created.id,))
    with pytest.raises(RuleViolation):
        record_maintenance(database, actor="nour", code="IC-1", reason="lamp replaced")
    with pytest.raises(RuleViolation):
        return_to_service(database, actor="nour", code="IC-1")


def test_maintenance_is_audited_with_its_reason(database: Database) -> None:
    add_instrument(database, actor="nour", code="IC-1", name="Ion chromatograph")
    record_maintenance(database, actor="nour", code="IC-1", reason="lamp replaced")
    entries = database.query_all(
        "SELECT action, after_json FROM audit_entries WHERE action = 'instrument.maintenance'"
    )
    assert entries
    assert "lamp replaced" in str(entries[0]["after_json"])


def test_the_history_reads_back_every_change(database: Database) -> None:
    add_instrument(database, actor="nour", code="IC-1", name="Ion chromatograph")
    record_calibration(
        database, actor="nour", code="IC-1", calibrated_on="2026-03-01", due_on="2026-09-01"
    )
    record_maintenance(database, actor="nour", code="IC-1", reason="lamp replaced")
    entries = history(database, "IC-1")
    assert [entry.action for entry in entries] == [
        "instrument.add",
        "instrument.calibrate",
        "instrument.maintenance",
    ]
    assert entries[1].after == {"calibrated_at": "2026-03-01", "calibration_due_on": "2026-09-01"}


def test_the_history_of_an_unknown_instrument_is_not_found(database: Database) -> None:
    with pytest.raises(NotFoundError):
        history(database, "IC-9")


def test_instruments_are_listed_with_their_calibration(database: Database) -> None:
    add_instrument(database, actor="nour", code="IC-1", name="Ion chromatograph")
    add_instrument(database, actor="nour", code="IC-2", name="Second chromatograph")
    record_calibration(
        database, actor="nour", code="IC-2", calibrated_on="2026-03-01", due_on="2026-09-01"
    )
    listed = list_instruments(database)
    assert [item.code for item in listed] == ["IC-1", "IC-2"]
    assert listed[0].calibration_due_on is None
    assert listed[1].calibration_due_on == "2026-09-01"


def test_the_list_can_be_narrowed_to_one_state(database: Database) -> None:
    add_instrument(database, actor="nour", code="IC-1", name="Ion chromatograph")
    add_instrument(database, actor="nour", code="IC-2", name="Second chromatograph")
    record_maintenance(database, actor="nour", code="IC-2", reason="lamp replaced")
    assert [item.code for item in list_instruments(database, status="maintenance")] == ["IC-2"]
    with pytest.raises(InputError):
        list_instruments(database, status="broken")


def test_usage_counts_the_work_each_instrument_carried(database: Database) -> None:
    instrument = add_instrument(database, actor="nour", code="IC-1", name="Ion chromatograph")
    record_calibration(
        database, actor="nour", code="IC-1", calibrated_on="2026-03-01", due_on="2026-09-01"
    )
    now = format_instant(START)
    method_id = new_id("mth", clock=CLOCK)
    database.execute(
        """
        INSERT INTO methods (id, code, name, technique, instrument_id, created_at)
        VALUES (?, 'IC-NO3', 'IC nitrate', 'IC', ?, ?)
        """,
        (method_id, instrument.id, now),
    )
    RunRepository(database).create_run(
        actor="nour", method_id=method_id, analyst="hala", instrument_id=instrument.id
    )
    rows = instrument_usage(database, since="2026-03-01T00:00:00Z", until="2026-04-01T00:00:00Z")
    assert len(rows) == 1
    assert rows[0]["instrument"] == "IC-1"
    assert rows[0]["runs"] == 1
    assert rows[0]["calibration_due_on"] == "2026-09-01"


def test_the_due_list_names_what_is_about_to_stop_working(database: Database) -> None:
    """Lapsed first, then what lapses inside the window, then nothing."""
    lapsed = add_instrument(database, actor="nour", code="ic-1", name="Ion chromatograph")
    record_calibration(
        database, actor="nour", code=lapsed.code, calibrated_on="2026-01-01", due_on="2026-03-01"
    )
    soon = add_instrument(database, actor="nour", code="uv-1", name="Spectrophotometer")
    record_calibration(
        database, actor="nour", code=soon.code, calibrated_on="2026-01-01", due_on="2026-04-10"
    )
    far = add_instrument(database, actor="nour", code="gc-1", name="Gas chromatograph")
    record_calibration(
        database, actor="nour", code=far.code, calibrated_on="2026-01-01", due_on="2026-12-01"
    )
    never = add_instrument(database, actor="nour", code="ph-1", name="pH meter")

    due = calibration_due(database, on="2026-03-14", within_days=30)

    assert [item["code"] for item in due] == [never.code, lapsed.code, soon.code]
    assert due[0]["state"] == "never calibrated"
    assert due[1]["state"] == "lapsed"
    assert due[1]["days_left"] == -13
    assert due[2]["state"] == "due soon"
    assert due[2]["days_left"] == 27


def test_a_retired_instrument_is_not_due_for_anything(database: Database) -> None:
    instrument = add_instrument(database, actor="nour", code="ic-1", name="Ion chromatograph")
    record_calibration(
        database,
        actor="nour",
        code=instrument.code,
        calibrated_on="2026-01-01",
        due_on="2026-02-01",
    )
    record_maintenance(database, actor="nour", code=instrument.code, reason="beyond repair")
    database.execute("UPDATE instruments SET status = 'retired' WHERE id = ?", (instrument.id,))
    assert calibration_due(database, on="2026-03-14") == []


def test_an_instrument_calibrated_today_is_not_due_today(database: Database) -> None:
    instrument = add_instrument(database, actor="nour", code="ic-1", name="Ion chromatograph")
    record_calibration(
        database,
        actor="nour",
        code=instrument.code,
        calibrated_on="2026-02-01",
        due_on="2026-03-14",
    )
    due = calibration_due(database, on="2026-03-14")
    assert len(due) == 1
    assert due[0]["state"] == "due today"
    assert due[0]["days_left"] == 0


def test_a_calibration_cannot_be_performed_in_the_future(database: Database) -> None:
    """A certificate dated tomorrow would keep the instrument "current" for its whole life.

    The clock is the database's own fixed clock (2026-03-14), so the day after it is
    a future day without touching any fixture date.
    """
    add_instrument(database, actor="nour", code="IC-1", name="Ion chromatograph")
    with pytest.raises(InputError, match="cannot be performed in the future"):
        record_calibration(
            database, actor="nour", code="IC-1", calibrated_on="2026-03-15", due_on="2026-09-15"
        )


def test_a_calibration_may_be_performed_today(database: Database) -> None:
    add_instrument(database, actor="nour", code="IC-1", name="Ion chromatograph")
    updated = record_calibration(
        database, actor="nour", code="IC-1", calibrated_on="2026-03-14", due_on="2026-09-14"
    )
    assert updated.calibrated_at == "2026-03-14"
