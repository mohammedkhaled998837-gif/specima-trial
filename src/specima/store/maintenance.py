"""Instrument maintenance: the windows an instrument was out of service, and what they cost.

The instrument's status says whether it can run today; this says why it could not last
month and what the repair came to. A laboratory budgets instrument upkeep from these rows,
and an auditor reads them beside the runs to see whether a gap in the work was the bench's
fault or the instrument's.

Two rules keep the record usable: a window cannot start in the future, because it records
something that happened, and one instrument has at most one open window, because an
instrument cannot be out of service twice over.
"""

from __future__ import annotations

from typing import Any

from specima.clock import parse_date
from specima.errors import InputError, RuleViolation, require_found
from specima.ids import new_id
from specima.store.base import Database
from specima.store.reports import day_window
from specima.store.validation import require_date_not_after, require_text

__all__ = [
    "close_window",
    "maintenance_costs",
    "open_window",
    "open_window_of",
    "windows_for",
]


def _today(database: Database) -> str:
    return database.now_text()[:10]


def open_window(
    database: Database,
    *,
    instrument_id: str,
    started_on: str,
    reason: str,
    cost_cents: int = 0,
    vendor: str | None = None,
) -> str:
    """Record a maintenance window that is still open, and return its identifier."""
    if isinstance(cost_cents, bool) or not isinstance(cost_cents, int):
        raise InputError("a maintenance cost must be whole cents", cost_cents=cost_cents)
    if cost_cents < 0:
        raise InputError("a maintenance cost cannot be negative", cost_cents=cost_cents)
    start = require_date_not_after(
        parse_date(started_on),
        parse_date(_today(database)),
        message="maintenance cannot start in the future",
        field="started_on",
    )
    if open_window_of(database, instrument_id=instrument_id) is not None:
        raise RuleViolation("this instrument already has an open maintenance window")
    window_id = new_id("mnt", clock=database.clock)
    database.execute(
        """
        INSERT INTO instrument_maintenance (
            id, instrument_id, started_on, ended_on, reason, cost_cents, vendor, created_at
        ) VALUES (?, ?, ?, NULL, ?, ?, ?, ?)
        """,
        (
            window_id,
            instrument_id,
            start.isoformat(),
            require_text(reason, "reason"),
            cost_cents,
            None if vendor is None else require_text(vendor, "vendor"),
            database.now_text(),
        ),
    )
    return window_id


def open_window_of(database: Database, *, instrument_id: str) -> dict[str, Any] | None:
    """The window that has not been closed yet, if there is one."""
    row = database.query_one(
        """
        SELECT id, started_on, reason, cost_cents, vendor
        FROM instrument_maintenance
        WHERE instrument_id = ? AND ended_on IS NULL
        ORDER BY started_on DESC
        LIMIT 1
        """,
        (instrument_id,),
    )
    if row is None:
        return None
    return {
        "id": row["id"],
        "started_on": row["started_on"],
        "reason": row["reason"],
        "cost_cents": int(str(row["cost_cents"])),
        "vendor": row["vendor"],
    }


def close_window(database: Database, *, instrument_id: str, ended_on: str | None = None) -> str:
    """Close the open window on the day the instrument came back, and return its id."""
    open_window_record = require_found(
        open_window_of(database, instrument_id=instrument_id),
        "this instrument has no open maintenance window",
        instrument_id=instrument_id,
    )
    day = require_date_not_after(
        parse_date(ended_on or _today(database)),
        parse_date(_today(database)),
        message="maintenance cannot end in the future",
        field="ended_on",
    )
    if day < parse_date(str(open_window_record["started_on"])):
        raise InputError(
            "maintenance cannot end before it started",
            ended_on=day.isoformat(),
            started_on=open_window_record["started_on"],
        )
    database.execute(
        "UPDATE instrument_maintenance SET ended_on = ? WHERE id = ?",
        (day.isoformat(), open_window_record["id"]),
    )
    return str(open_window_record["id"])


def windows_for(database: Database, *, code: str) -> list[dict[str, Any]]:
    """Every maintenance window recorded for one instrument, oldest first."""
    rows = database.query_all(
        """
        SELECT m.started_on AS started_on, m.ended_on AS ended_on, m.reason AS reason,
               m.cost_cents AS cost_cents, m.vendor AS vendor
        FROM instrument_maintenance m
        JOIN instruments i ON i.id = m.instrument_id
        WHERE i.code = ?
        ORDER BY m.started_on
        """,
        (code.strip().upper(),),
    )
    return [
        {
            "started_on": row["started_on"],
            "ended_on": row["ended_on"],
            "reason": row["reason"],
            "cost_cents": int(str(row["cost_cents"])),
            "vendor": row["vendor"],
        }
        for row in rows
    ]


def maintenance_costs(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """What each instrument cost to keep working in a window, and how long it was down.

    A window belongs to the period it started in, which is how an invoice from a service
    company arrives: one visit, one charge. A window still open counts its days to today,
    because the instrument is out of service now and the figure a manager reads should say
    so rather than zero.

    The rows are per instrument and ordered by cost, because the question is which
    instrument is expensive, not which is alphabetical.
    """
    start, end = day_window(since, until)
    today = parse_date(_today(database))
    rows = database.query_all(
        """
        SELECT i.code AS instrument, i.name AS name,
               count(*) AS windows,
               coalesce(sum(m.cost_cents), 0) AS cost_cents,
               sum(CASE WHEN m.ended_on IS NULL THEN 1 ELSE 0 END) AS open_windows
        FROM instrument_maintenance m
        JOIN instruments i ON i.id = m.instrument_id
        WHERE m.started_on >= ? AND m.started_on <= ?
        GROUP BY i.id
        ORDER BY cost_cents DESC, i.code
        """,
        (start, end),
    )
    days = database.query_all(
        """
        SELECT i.code AS instrument, m.started_on AS started_on, m.ended_on AS ended_on
        FROM instrument_maintenance m
        JOIN instruments i ON i.id = m.instrument_id
        WHERE m.started_on >= ? AND m.started_on <= ?
        """,
        (start, end),
    )
    out_of_service: dict[str, int] = {}
    for row in days:
        ended = parse_date(str(row["ended_on"])) if row["ended_on"] else today
        span = (ended - parse_date(str(row["started_on"]))).days
        code = str(row["instrument"])
        out_of_service[code] = out_of_service.get(code, 0) + max(0, span)
    return [
        {
            "instrument": row["instrument"],
            "name": row["name"],
            "windows": int(str(row["windows"])),
            "open_windows": int(str(row["open_windows"])),
            "days_out_of_service": out_of_service.get(str(row["instrument"]), 0),
            "cost_cents": int(str(row["cost_cents"])),
        }
        for row in rows
    ]
