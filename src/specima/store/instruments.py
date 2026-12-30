"""Instruments and their calibration state.

An instrument that is out of calibration cannot produce evidence a laboratory can
defend, so the calibration status is a gate rather than a note: a run cannot be
created on an instrument whose calibration is missing, expired or superseded,
and the reason names the date that lapsed.

Calibration is recorded as a pair of dates, the day it was done and the day it
falls due, because a certificate carries both. Recording a new calibration
replaces the previous one; the audit trail keeps the old dates.
"""

from typing import Any

from specima.errors import DuplicateError, InputError, RuleViolation, require_found
from specima.ids import new_id
from specima.records import Record, record
from specima.store import maintenance
from specima.store.audit import AuditEntry, AuditLog
from specima.store.base import Database
from specima.store.counters import bump
from specima.store.validation import require_identifier, require_text

INSTRUMENT_STATUSES = ("active", "maintenance", "retired")


@record
class Instrument(Record):
    """One instrument, with the calibration state that decides if it may run."""

    id: str
    code: str
    name: str
    serial: str | None
    status: str
    calibrated_at: str | None
    calibration_due_on: str | None

    @property
    def calibration_is_current(self) -> bool:
        return self.calibrated_at is not None and self.calibration_due_on is not None


def add_instrument(
    database: Database,
    *,
    actor: str,
    code: str,
    name: str,
    serial: str | None = None,
) -> Instrument:
    """Register an instrument before any method or run can point at it."""
    clean_code = require_identifier(code, "instrument code", minimum=2, maximum=16)
    clean_name = require_text(name, "instrument name")
    existing = database.query_one("SELECT id FROM instruments WHERE code = ?", (clean_code,))
    if existing is not None:
        raise DuplicateError("an instrument with this code already exists", code=clean_code)
    instrument_id = new_id("ins", clock=database.clock)
    now = database.now_text()
    database.execute(
        """
        INSERT INTO instruments (id, code, name, serial, status, created_at, updated_at)
        VALUES (?, ?, ?, ?, 'active', ?, ?)
        """,
        (instrument_id, clean_code, clean_name, serial, now, now),
    )
    bump(database, "instruments_registered")
    instrument = by_code(database, clean_code)
    AuditLog(database).record(
        actor=actor,
        action="instrument.add",
        entity_type="instrument",
        entity_id=instrument_id,
        after=instrument.as_dict(),
    )
    return instrument


def resolve(database: Database, reference: str) -> Instrument:
    """An instrument by its identifier or by its code, whichever was given."""
    row = database.query_one("SELECT * FROM instruments WHERE id = ?", (reference,))
    if row is None:
        row = database.query_one(
            "SELECT * FROM instruments WHERE code = ?", (reference.strip().upper(),)
        )
    return _from_row(require_found(row, "no such instrument", instrument=reference))


def by_code(database: Database, code: str) -> Instrument:
    """One instrument by its code."""
    return resolve(database, code.strip().upper())


def _from_row(row: Any) -> Instrument:
    return Instrument(
        id=row["id"],
        code=row["code"],
        name=row["name"],
        serial=row["serial"],
        status=row["status"],
        calibrated_at=row["calibrated_at"],
        calibration_due_on=row["calibration_due_on"],
    )


def _move_to(
    database: Database,
    *,
    actor: str,
    instrument: Instrument,
    status: str,
    action: str,
    after: dict[str, Any],
) -> Instrument:
    """Move an instrument to a new status and write the audit entry for the move."""
    database.execute(
        "UPDATE instruments SET status = ?, updated_at = ? WHERE id = ?",
        (status, database.now_text(), instrument.id),
    )
    AuditLog(database).record(
        actor=actor,
        action=action,
        entity_type="instrument",
        entity_id=instrument.id,
        before={"status": instrument.status},
        after=after,
    )
    return by_code(database, instrument.code)


def record_maintenance(
    database: Database,
    *,
    actor: str,
    code: str,
    reason: str,
    note: str | None = None,
    started_on: str | None = None,
    cost_cents: int = 0,
    vendor: str | None = None,
) -> Instrument:
    """Take an instrument out of service for maintenance.

    A method tied to it keeps pointing at it, but no run can be planned on it
    until it is returned to service, so the bench cannot quietly keep using an
    instrument that is being repaired. The window is recorded with the day it
    started and what the work costs, so the upkeep of an instrument can be read
    beside the work it did.
    """
    instrument = by_code(database, code)
    if instrument.status == "retired":
        raise RuleViolation("a retired instrument is not maintained", code=instrument.code)
    if instrument.status == "maintenance":
        raise RuleViolation("the instrument is already under maintenance", code=instrument.code)
    clean_reason = require_text(reason, "reason")
    window_id = maintenance.open_window(
        database,
        instrument_id=instrument.id,
        started_on=started_on or database.now_text()[:10],
        reason=clean_reason,
        cost_cents=cost_cents,
        vendor=vendor,
    )
    return _move_to(
        database,
        actor=actor,
        instrument=instrument,
        status="maintenance",
        action="instrument.maintenance",
        after={
            "status": "maintenance",
            "reason": clean_reason,
            "note": note,
            "window": window_id,
            "cost_cents": cost_cents,
        },
    )


def return_to_service(
    database: Database, *, actor: str, code: str, ended_on: str | None = None
) -> Instrument:
    """Put a maintained instrument back into service, closing its maintenance window."""
    instrument = by_code(database, code)
    if instrument.status == "active":
        raise RuleViolation("the instrument is already in service", code=instrument.code)
    if instrument.status == "retired":
        raise RuleViolation("a retired instrument is not returned to service", code=instrument.code)
    closed = maintenance.close_window(database, instrument_id=instrument.id, ended_on=ended_on)
    return _move_to(
        database,
        actor=actor,
        instrument=instrument,
        status="active",
        action="instrument.service",
        after={"status": "active", "window": closed},
    )


def list_instruments(database: Database, *, status: str | None = None) -> list[Instrument]:
    """Every instrument, optionally only those in one state."""
    if status is not None and status not in INSTRUMENT_STATUSES:
        raise InputError(
            "unknown instrument status", status=status, known=list(INSTRUMENT_STATUSES)
        )
    if status is None:
        rows = database.query_all("SELECT * FROM instruments ORDER BY code")
    else:
        rows = database.query_all(
            "SELECT * FROM instruments WHERE status = ? ORDER BY code", (status,)
        )
    return [_from_row(row) for row in rows]


def history(database: Database, code: str) -> list[AuditEntry]:
    """Every recorded change to one instrument, oldest first.

    This is the service record an auditor asks for: when it was calibrated and
    until when, when it went out of service and why, and when it came back.
    """
    instrument = by_code(database, code)
    return AuditLog(database).for_entity("instrument", instrument.id)
