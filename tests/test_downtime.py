"""Instrument downtime: how many days each instrument was out of service.

The rules worth testing are that a job is clipped to the window, that a job still open counts to
the end of the window, and that a job outside the window contributes nothing.
"""

from __future__ import annotations

from lab_setup import START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.downtime import instrument_downtime

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _instrument(database: Database, *, code: str) -> str:
    ident = new_id("ins", clock=CLOCK, random_source=lambda _: (code.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO instruments (id, code, name, serial, status, created_at, updated_at)
        VALUES (?, ?, ?, 'SN-1', 'active', ?, ?)
        """,
        (ident, code, f"Instrument {code}", NOW, NOW),
    )
    return ident


def _job(
    database: Database,
    *,
    instrument_id: str,
    started: str,
    ended: str | None,
    cost: int = 0,
    suffix: str = "a",
) -> None:
    database.execute(
        """
        INSERT INTO instrument_maintenance (
            id, instrument_id, started_on, ended_on, reason, cost_cents, vendor, created_at
        ) VALUES (?, ?, ?, ?, 'service', ?, 'Vendor', ?)
        """,
        (
            new_id("mnt", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            instrument_id,
            started,
            ended,
            cost,
            NOW,
        ),
    )


def test_the_days_out_of_service_are_counted(database: Database) -> None:
    instrument = _instrument(database, code="IC-1")
    _job(database, instrument_id=instrument, started="2026-05-04", ended="2026-05-08", cost=500)
    rows = instrument_downtime(database, since="2026-05-01", until="2026-05-31")
    assert [
        (row["jobs"], row["days_down"], row["longest_days"], row["cost_cents"]) for row in rows
    ] == [(1, 5, 5, 500)]


def test_a_job_is_clipped_to_the_window(database: Database) -> None:
    instrument = _instrument(database, code="IC-2")
    _job(database, instrument_id=instrument, started="2026-04-25", ended="2026-05-03")
    rows = instrument_downtime(database, since="2026-05-01", until="2026-05-31")
    assert [row["days_down"] for row in rows] == [3]


def test_a_job_still_open_counts_to_the_end_of_the_window(database: Database) -> None:
    instrument = _instrument(database, code="IC-3")
    _job(database, instrument_id=instrument, started="2026-05-20", ended=None)
    rows = instrument_downtime(database, since="2026-05-01", until="2026-05-31")
    assert [row["days_down"] for row in rows] == [12]


def test_a_job_outside_the_window_contributes_nothing(database: Database) -> None:
    instrument = _instrument(database, code="IC-4")
    _job(database, instrument_id=instrument, started="2026-03-01", ended="2026-03-05")
    assert instrument_downtime(database, since="2026-05-01", until="2026-05-31") == []


def test_the_worst_instrument_is_first(database: Database) -> None:
    short = _instrument(database, code="IC-5")
    long = _instrument(database, code="IC-6")
    _job(database, instrument_id=short, started="2026-05-02", ended="2026-05-03", suffix="b")
    _job(database, instrument_id=long, started="2026-05-02", ended="2026-05-20", suffix="c")
    rows = instrument_downtime(database, since="2026-05-01", until="2026-05-31")
    assert [(row["instrument"], row["days_down"]) for row in rows] == [("IC-6", 19), ("IC-5", 2)]
