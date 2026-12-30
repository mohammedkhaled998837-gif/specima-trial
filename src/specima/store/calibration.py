"""Calibration: the certificate that lets an instrument run.

An instrument that is out of calibration cannot produce evidence a laboratory can
defend, so calibration is a gate rather than a note: a run cannot be created on an
instrument whose certificate is missing, lapsed or superseded, and the refusal
names the date that lapsed.

Calibration is recorded as a pair of dates - the day it was done and the day it
falls due - because a certificate carries both.
"""

from typing import Any

from specima.clock import parse_date
from specima.errors import InputError, RuleViolation, require_found
from specima.store.audit import AuditLog
from specima.store.base import Database
from specima.store.instruments import Instrument, _from_row, by_code
from specima.store.validation import require_date_not_after


def record_calibration(
    database: Database, *, actor: str, code: str, calibrated_on: str, due_on: str
) -> Instrument:
    """Record a calibration certificate: the day it was done and the day it lapses."""
    instrument = require_found(
        database.query_one("SELECT * FROM instruments WHERE code = ?", (code.strip().upper(),)),
        "no such instrument",
        code=code,
    )
    if instrument["status"] == "retired":
        raise RuleViolation("a retired instrument cannot be calibrated", code=code)
    calibrated = require_date_not_after(
        parse_date(calibrated_on[:10]),
        parse_date(database.now_text()[:10]),
        message="a calibration cannot be performed in the future",
        field="calibrated_on",
        code=code,
    )
    due = parse_date(due_on[:10])
    if due <= calibrated:
        raise RuleViolation(
            "a calibration must fall due after it was performed",
            calibrated_on=calibrated_on,
            due_on=due_on,
        )
    database.execute(
        """
        UPDATE instruments
        SET calibrated_at = ?, calibration_due_on = ?, updated_at = ?
        WHERE id = ?
        """,
        (calibrated.isoformat(), due.isoformat(), database.now_text(), instrument["id"]),
    )
    updated = by_code(database, instrument["code"])
    AuditLog(database).record(
        actor=actor,
        action="instrument.calibrate",
        entity_type="instrument",
        entity_id=instrument["id"],
        before={
            "calibrated_at": instrument["calibrated_at"],
            "calibration_due_on": instrument["calibration_due_on"],
        },
        after={
            "calibrated_at": updated.calibrated_at,
            "calibration_due_on": updated.calibration_due_on,
        },
    )
    return updated


def require_calibrated(database: Database, instrument_id: str, *, on: str) -> None:
    """Refuse an instrument whose calibration is not current on the given day.

    A run created on an instrument whose certificate lapsed is not evidence, so
    the check happens when the run is planned rather than when someone notices.
    """
    row = require_found(
        database.query_one("SELECT * FROM instruments WHERE id = ?", (instrument_id,)),
        "no such instrument",
        instrument_id=instrument_id,
    )
    instrument = _from_row(row)
    if instrument.status != "active":
        raise RuleViolation(
            "the instrument is not active",
            code=instrument.code,
            status=instrument.status,
        )
    if not instrument.calibration_is_current:
        raise RuleViolation(
            "the instrument has no calibration on record",
            code=instrument.code,
        )
    due = str(instrument.calibration_due_on)
    if due < on[:10]:
        raise RuleViolation(
            "the instrument's calibration expired",
            code=instrument.code,
            due_on=due,
            used_on=on[:10],
        )


def calibration_due(database: Database, *, on: str, within_days: int = 30) -> list[dict[str, Any]]:
    """Instruments whose calibration has lapsed or lapses inside the window.

    The question a laboratory asks every Monday: what is about to stop working? An
    instrument whose certificate lapsed yesterday is already blocking runs, so it
    is listed first, with the number of days it has left (negative once lapsed).
    A retired instrument is not listed: nothing runs on it, so its certificate no
    longer gates any work.
    """
    if isinstance(within_days, bool) or not isinstance(within_days, int) or within_days < 0:
        raise InputError("the window must be a whole number of days", days=repr(within_days))
    today = parse_date(on)
    rows = database.query_all(
        """
        SELECT code, name, status, calibrated_at, calibration_due_on
        FROM instruments WHERE status <> 'retired' ORDER BY code
        """
    )
    due: list[dict[str, Any]] = []
    for row in rows:
        if row["calibration_due_on"] is None:
            due.append(
                {
                    "code": row["code"],
                    "name": row["name"],
                    "status": row["status"],
                    "calibrated_at": row["calibrated_at"] or "",
                    "due_on": "",
                    "days_left": None,
                    "state": "never calibrated",
                }
            )
            continue
        due_on = parse_date(str(row["calibration_due_on"]))
        left = due_on.toordinal() - today.toordinal()
        if left > within_days:
            continue
        due.append(
            {
                "code": row["code"],
                "name": row["name"],
                "status": row["status"],
                "calibrated_at": row["calibrated_at"] or "",
                "due_on": due_on.isoformat(),
                "days_left": left,
                "state": "lapsed" if left < 0 else ("due today" if left == 0 else "due soon"),
            }
        )
    return sorted(
        due,
        key=lambda item: (
            item["days_left"] is not None,
            item["days_left"] if item["days_left"] is not None else 0,
            str(item["code"]),
        ),
    )
